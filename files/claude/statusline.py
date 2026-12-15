#!/usr/bin/env python3
"""Claude Code status line.

Claude context and per-session agy/Codex activity above shared provider quotas.
Codex quotas come exclusively from local rollout events. On wide terminals an
animated sextant black hole tracks Claude's five-hour usage.

- Claude data: JSON Claude Code passes on stdin (context_window, rate_limits).
- agy quotas: official `agy usage --json` (+ `agy models` for names), cached and
  refreshed by a detached background process so rendering never blocks.
- agy session activity: written by skills/agy/scripts/agy_task.py under
  ~/.claude/cache/agy-sessions/<claude session id>/.
"""
import json
import math
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

CACHE_DIR = Path.home() / ".claude" / "cache"
CACHE = CACHE_DIR / "agy-usage.json"
LOCK = CACHE_DIR / "agy-usage.lock"
SESSIONS = CACHE_DIR / "agy-sessions"
CODEX_SESSIONS = CACHE_DIR / "codex-sessions"
CODEX_RL = CACHE_DIR / "codex-rate-limits.json"
ROLLOUTS = Path.home() / ".codex" / "sessions"
BH_CACHE = CACHE_DIR / "blackhole-frames.json"
CLAUDE_RL = CACHE_DIR / "claude-rate-limits.json"   # shared by every open Claude Code session
REFRESH_LOG = CACHE_DIR / "agy-usage-refresh.log"
AGY_CONV = Path.home() / ".gemini" / "antigravity-cli" / "conversations"
REFRESH_EVERY = 90         # s: baseline `agy usage` poll (catches use from other machines / the agy app)
REFRESH_MIN_GAP = 12       # s: never poll faster than this, even while agy is busy
MODELS_EVERY = 24 * 3600   # s between `agy models` checks
LOCK_STALE = 90
NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # subprocess.CREATE_NO_WINDOW: agy.exe gets no console

# ------------------------------------------------------------------ palette (truecolor)
R, BOLD = "\033[0m", "\033[1m"
def rgb(r, g, b): return f"\033[38;2;{r};{g};{b}m"
C_TEXT = rgb(200, 204, 212)
C_MUTED = rgb(128, 134, 146)
C_FAINT = rgb(72, 77, 88)
C_CLAUDE = rgb(217, 119, 87)
C_AGY = rgb(89, 161, 255)
C_CODEX = rgb(65, 222, 168)
C_OK, C_WARN, C_BAD = rgb(127, 191, 142), rgb(229, 181, 103), rgb(224, 108, 117)

ANSI = re.compile(r"\033\[[0-9;]*m")
def vlen(s): return len(ANSI.sub("", s))
def pad(s, n): return s + " " * max(0, n - vlen(s))
def rpad(s, n): return " " * max(0, n - vlen(s)) + s

# Nerd Font Material "circle slice" glyphs (bundled with WezTerm): 1/8 … 8/8
DONUT = [chr(c) for c in range(0xF0A9E, 0xF0AA6)]
DONUT_EMPTY = chr(0xF0766)   # md-circle_outline


# ------------------------------------------------------------------ agy cache
def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def run_agy(*args):
    import subprocess
    r = subprocess.run(["agy", *args], capture_output=True, text=True, encoding="utf-8",
                       timeout=60, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return r.stdout


def refresh_agy():
    old = read_json(CACHE) or {}
    payload = dict(old)
    try:
        data = json.loads(run_agy("usage", "--json"))
        payload["groups"] = data["command"]["data"]["groups"]
        payload.pop("error", None)
    except Exception as e:
        payload["error"] = str(e)[:200]
    if time.time() - old.get("models_ts", 0) > MODELS_EVERY:
        try:
            models = {}
            for line in run_agy("models").splitlines():
                if "\t" in line:
                    slug, name = line.split("\t", 1)
                    models[slug.strip()] = name.strip()
            if models:
                payload["models"], payload["models_ts"] = models, time.time()
        except Exception:
            pass
    payload["ts"] = time.time()
    payload["conv_mtime"] = agy_activity()   # taken AFTER our own call, so it doesn't trigger itself
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, CACHE)
    try:
        LOCK.unlink()
    except OSError:
        pass


def agy_activity():
    """Newest mtime among agy's local conversation files: changes whenever any agy
    (this machine, any terminal or the wrapper) talks to a model. One scandir, <1 ms."""
    m = 0.0
    try:
        for e in os.scandir(AGY_CONV):
            try:
                m = max(m, e.stat().st_mtime)
            except OSError:
                pass
    except OSError:
        pass
    return m


def log_refresh(reason):
    try:
        if REFRESH_LOG.exists() and REFRESH_LOG.stat().st_size > 64_000:
            REFRESH_LOG.write_text("", encoding="utf-8")
        with open(REFRESH_LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {reason}\n")
    except OSError:
        pass


def maybe_spawn_refresh(cache):
    """Adaptive: poll `agy usage` when local agy activity is seen (>= REFRESH_MIN_GAP apart),
    otherwise every REFRESH_EVERY s. One shared lock across all terminals = one poll at a time."""
    now = time.time()
    if cache:
        age = now - cache.get("ts", 0)
        if age < REFRESH_MIN_GAP:
            return
        if age >= REFRESH_EVERY:
            reason = f"timer ({age:.0f}s)"
        elif agy_activity() > cache.get("conv_mtime", 0) + 0.5:
            reason = f"agy activity ({age:.0f}s since last)"
        else:
            return
    else:
        reason = "cold start"
    try:
        if LOCK.exists() and time.time() - LOCK.stat().st_mtime < LOCK_STALE:
            return
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        LOCK.write_text(str(os.getpid()))
    except OSError:
        return
    log_refresh(reason)
    import subprocess
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    args = [sys.executable, os.path.abspath(__file__), "--refresh-agy"]
    if os.name == "nt":
        base = subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW
        for flags in (base | 0x01000000, base):  # CREATE_BREAKAWAY_FROM_JOB if allowed
            try:
                subprocess.Popen(args, creationflags=flags, **kw)
                return
            except OSError:
                continue
    else:
        subprocess.Popen(args, start_new_session=True, **kw)


# ------------------------------------------------------------------ Claude limits, shared
def merge_claude_limits(rl):
    """Claude Code only refreshes `rate_limits` after an API response of *that* session,
    so an idle terminal shows stale numbers. Limits are account-wide, so every session
    publishes what it sees and all of them display the freshest view:
      same window (same resets_at)  -> usage only grows -> keep the max
      later resets_at               -> a new window started -> take it
      resets_at in the past         -> window is over -> drop it
    No API calls, no credentials: only what Claude Code already hands the status line."""
    now = time.time()
    store = read_json(CLAUDE_RL) or {}
    changed = False
    # Two readings belong to the same window when their resets_at are close: Claude rounds
    # resets_at (e.g. to :00/:30), so allow a wide tolerance relative to the window length.
    TOL = {"five_hour": 3600, "seven_day": 12 * 3600}
    for w in ("five_hour", "seven_day"):
        old = store.get(w)
        if old and (old.get("resets_at") or 0) <= now:
            store.pop(w)
            old, changed = None, True
        new = (rl or {}).get(w) or {}
        nu, nr = new.get("used_percentage"), new.get("resets_at") or 0
        if nu is None or nr <= now:
            continue
        if old is None:
            take = True
        else:
            orr, ou = old.get("resets_at") or 0, old.get("used_percentage", 0)
            if nr > orr + TOL[w]:
                take = True                     # a newer window started
            elif nr < orr - TOL[w]:
                take = False                    # reading from an older window: ignore
            else:                               # same window: usage only grows
                take = nu > ou or (nu == ou and nr != orr)
        if take:
            store[w] = {"used_percentage": nu, "resets_at": nr,
                        "seen": now if (old is None or nu != old.get("used_percentage")) else old.get("seen", now)}
            changed = True
    if changed:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CLAUDE_RL.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(store), encoding="utf-8")
            os.replace(tmp, CLAUDE_RL)
        except OSError:
            pass
    return store


# ------------------------------------------------------------------ Codex limits
def rollout_files(folder, depth=3):
    # DirEntry.stat reuses the directory listing on Windows. Old threads can resume.
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if depth:
                        if entry.name.isdigit() and entry.is_dir(follow_symlinks=False):
                            yield from rollout_files(entry.path, depth - 1)
                    elif (entry.name.startswith("rollout-") and entry.name.endswith(".jsonl")
                          and entry.is_file(follow_symlinks=False)):
                        stat = entry.stat()
                        yield stat.st_mtime_ns, stat.st_size, entry.path
                except OSError:
                    continue
    except OSError:
        return


def reverse_lines(stream):
    end = stream.seek(0, 2)
    tail = b""
    while end:
        size = min(end, 65536)
        end -= size
        stream.seek(end)
        lines = (stream.read(size) + tail).split(b"\n")
        tail = lines.pop(0)
        yield from reversed(lines)
    yield tail


def rollout_snapshot(path):
    fallback = None
    with open(path, "rb") as stream:
        for line in reverse_lines(stream):
            if b'"rate_limits"' not in line or b'"token_count"' not in line:
                continue
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(event, dict) or event.get("type") != "event_msg":
                continue
            payload = event.get("payload")
            if not isinstance(payload, dict) or payload.get("type") != "token_count":
                continue
            limits = payload.get("rate_limits")
            if not isinstance(limits, dict):
                continue
            windows = {}
            for key in ("primary", "secondary"):
                window = limits.get(key)
                if not isinstance(window, dict):
                    continue
                minutes = window.get("window_minutes")
                used, reset = window.get("used_percent"), window.get("resets_at")
                if (minutes in (300, 10080) and type(used) in (int, float) and 0 <= used <= 100
                        and type(reset) in (int, float) and 0 < reset < 10**11):
                    windows["5h" if minutes == 300 else "wk"] = [used, reset]
            if windows:
                preferred = limits.get("limit_id") == "codex"
                snapshot = dict(codex=preferred, timestamp=iso_epoch(event.get("timestamp")), windows=windows)
                if preferred:
                    return snapshot
                if fallback is None:
                    fallback = snapshot
    return fallback


def codex_limits():
    previous = read_json(CODEX_RL) or {}
    current = {}
    best = None
    for mtime, size, path in sorted(rollout_files(ROLLOUTS), reverse=True)[:10]:
        entry = previous.get(path) if isinstance(previous, dict) else None
        if not isinstance(entry, dict) or entry.get("key") != [mtime, size]:
            try:
                entry = dict(key=[mtime, size], snapshot=rollout_snapshot(path))
            except OSError:
                continue
        current[path] = entry
        snapshot = entry.get("snapshot")
        if snapshot:
            rank = (snapshot["codex"], snapshot["timestamp"] or mtime / 1e9)
            if best is None or rank > best[0]:
                best = rank, snapshot["windows"]
    if current != previous:
        try:
            CODEX_RL.parent.mkdir(parents=True, exist_ok=True)
            tmp = CODEX_RL.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(current), encoding="utf-8")
            os.replace(tmp, CODEX_RL)
        except OSError:
            pass
    now = time.time()
    if best is None:
        return {}
    return {tag: pair for tag, pair in best[1].items() if pair[1] > now}


# ------------------------------------------------------------------ small pieces
def level(p):
    return C_OK if p < 50 else C_WARN if p < 80 else C_BAD


def donut(p):
    if p is None or p <= 0.5:
        return f"{C_FAINT}{DONUT_EMPTY}{R}"
    i = min(7, max(0, math.ceil(p / 12.5) - 1))
    return f"{level(p)}{DONUT[i]}{R}"


def pct(p, w=3):
    return f"{level(p)}{p:>{w}.0f}%{R}" if p is not None else f"{C_FAINT}{'n/a':>{w + 1}}{R}"


def dur(epoch):
    if not epoch:
        return ""
    s = int(epoch - time.time())
    if s <= 0:
        return ""
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return f"{d}d{h:02d}h" if d else f"{h}h{s // 60:02d}m" if h else f"{s // 60}m"


def tok(n):
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def iso_epoch(s):
    try:
        e = datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
        return e if e > 86400 else None
    except Exception:
        return None


def term_cols():
    try:
        c = int(os.environ.get("COLUMNS", "0"))
        if c > 0:
            return c
    except ValueError:
        pass
    if os.name == "nt":   # ask the console directly
        try:
            import ctypes
            import struct
            k = ctypes.windll.kernel32
            h = k.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)
            buf = ctypes.create_string_buffer(22)
            if k.GetConsoleScreenBufferInfo(h, buf):
                l, _, r, _ = struct.unpack("hhhh", buf.raw[10:18])
                return r - l + 1
        except Exception:
            pass
    return 100


# ------------------------------------------------------------------ black hole
# Rendered like a tiny shader, then encoded with chafa-style "sextant" cells:
# every terminal cell is a 2x3 pixel block drawn with one Unicode sextant glyph
# (U+1FB00…, drawn natively by WezTerm) plus a truecolor foreground AND background,
# chosen per cell to minimise colour error. Pixels that match the terminal
# background stay transparent so the glow melts into it.
TERM_BG = (26, 27, 38)       # Tokyo Night background (#1a1b26)
VOID = (7, 7, 11)            # event-horizon black
CELL_ASPECT = 2.2            # JetBrains Mono: (ascent+descent)/advance = 1320/600


def _hash(x, y, seed=0):
    h = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h ^ (h >> 16)) / 0xFFFFFFFF


def _sextant(mask):
    """mask bits: (0,0)=1 (1,0)=2 (0,1)=4 (1,1)=8 (0,2)=16 (1,2)=32"""
    if mask == 0:
        return " "
    if mask == 63:
        return "█"
    if mask == 21:
        return "▌"
    if mask == 42:
        return "▐"
    i = mask - 1 - (mask > 21) - (mask > 42)
    return chr(0x1FB00 + i)


_STOPS = ((0.00, (1.00, 0.93, 0.78)),   # white-gold inner edge
          (0.18, (1.00, 0.82, 0.50)),   # gold
          (0.45, (0.98, 0.52, 0.20)),   # orange
          (0.75, (0.70, 0.22, 0.14)),   # ember
          (1.00, (0.30, 0.08, 0.12)))   # faint outer rim


def _temp(k):
    k = max(0.0, min(1.0, k))
    for (k0, c0), (k1, c1) in zip(_STOPS, _STOPS[1:]):
        if k <= k1:
            f = (k - k0) / (k1 - k0)
            return [c0[i] + (c1[i] - c0[i]) * f for i in range(3)]
    return list(_STOPS[-1][1])


FRAMES = 30          # animation loop: 30 frames x 2 s refresh = 60 s, then cached


def black_hole(cols, rows, heat=0.0, frame=0):
    phase = 2 * math.pi * frame / FRAMES       # periodic, so frames can be cached
    PW, PH = cols * 2, rows * 3
    Wu, Hu = cols, rows * CELL_ASPECT          # scene units = cell widths (JetBrains Mono cell is 1 x 2.2)
    cx, cy = Wu / 2, Hu / 2
    rs = Hu * 0.20                             # shadow radius
    r_ring = rs * 1.07                         # photon ring
    r_lens = rs * 1.5                          # lensed image of the far disk (an almost full ring)
    inc = 0.13                                 # sin(inclination): how edge-on the disk is
    rin, rout = rs * 1.25, Wu / 2 - 0.3
    hshift = 0.22 * heat                       # Claude 5h usage warms the palette
    exp_, sin_, atan2, hyp = math.exp, math.sin, math.atan2, math.hypot

    def shade(x, y):
        r = hyp(x, y)
        c = [0.0, 0.0, 0.0]
        if r > rs * 0.98:
            # soft warm halo + lensed far side of the disk (thick on top, thin below)
            g = 0.16 * exp_(-((r - r_lens) / (rs * 0.55)) ** 2) + 0.04 * exp_(-(r - rs) / (rs * 0.8))
            up = -y / r
            wl = rs * (0.24 + 0.12 * max(0.0, up))
            amp = 0.62 + 0.38 * max(0.0, up)
            d = (r - r_lens) / wl
            tex = 0.72 + 0.28 * sin_(6 * atan2(y, x) + phase)
            lens = exp_(-d * d) * amp * tex
            tc = _temp(0.22 + 0.35 * (1 - max(0.0, up)) + hshift)
            beam = 1 + 0.12 * (-x / r_lens)
            for i in range(3):
                c[i] += tc[i] * lens * 1.25 * beam + (1.0, 0.55, 0.28)[i] * g
            # photon ring: thin, white-hot
            pr = exp_(-((r - r_ring) / (rs * 0.075)) ** 2) * 1.7
            for i in range(3):
                c[i] += (1.0, 0.95, 0.86)[i] * pr
        # accretion disk (projected annulus); far half hidden behind the shadow
        rho = hyp(x, y / inc)
        rho = hyp(x, y / inc)
        front = rows >= 5 and y > 0 and r < rs * 1.04 and rho < rin * 1.7   # near-side strip over the shadow (needs >= 5 rows)
        if rin * 0.75 < rho < rout * 1.05 and (r > rs * 1.04 or front):
            k = (rho - rin) / (rout - rin)
            edge = min(1.0, max(0.0, (rho - rin * 0.75) / (rin * 0.35))) * \
                   min(1.0, max(0.0, (rout * 1.05 - rho) / (rout * 0.4)))
            phi = atan2(y / inc, x)
            tex = 0.62 + 0.38 * sin_(5 * phi - 2 * phase + 9 * k) * (0.65 + 0.35 * sin_(13 * phi + 5 * k - 3 * phase))
            beam = 1 + 0.22 * (-x / rout)                               # approaching side a bit brighter
            tc = _temp(k + hshift)
            if beam > 1:                                               # and bluer-white
                tc = [v + (1.0 - v) * (beam - 1) * 0.35 for v in tc]
            em = max(edge, 0.35) * (1.35 - 0.95 * k) * (1.0 if front else tex) * beam * (2.2 if front else 1.35)
            vert = exp_(-((y if y >= 0 else -y) / (inc * max(rho, rin) * 1.0 + 0.15)) ** 2 * 0.5)
            for i in range(3):
                c[i] += tc[i] * em * (0.75 + 0.25 * vert)
        elif r < rs:
            return None                       # inside the shadow
        return c

    # ---- pixel buffer (2x2 supersampling per pixel)
    BG = TERM_BG
    sx, sy = Wu / PW, Hu / PH
    offs = ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))
    img = []
    for py in range(PH):
        row = []
        for px in range(PW):
            acc, void = [0.0, 0.0, 0.0], 0
            for ox, oy in offs:
                s = shade((px + ox) * sx - cx, (py + oy) * sy - cy)
                if s is None:
                    void += 1
                    continue
                acc[0] += s[0]; acc[1] += s[1]; acc[2] += s[2]
            # stars: sparse, twinkling, kept away from the disk and halo
            X, Y = (px + 0.5) * sx - cx, (py + 0.5) * sy - cy
            if _hash(px, py, 5) > 0.984 and hyp(X, Y / 0.6) > rout * 0.85 and abs(Y) > 0.6:
                tw = 0.5 + 0.5 * sin_(phase * 3 + _hash(px, py, 9) * 6.28)
                b = (0.2 + 0.4 * _hash(px, py, 7)) * tw * 4
                acc = [acc[0] + 0.75 * b, acc[1] + 0.80 * b, acc[2] + 1.0 * b]
            col = []
            for i in range(3):
                v = 1.0 - exp_(-1.5 * acc[i] / 4)                       # filmic tone map
                base = BG[i] + (VOID[i] - BG[i]) * void / 4      # the shadow is darker than space
                col.append(int(base + v * (255 - base)))
            row.append(tuple(col))
        img.append(row)

    # ---- sextant encoding: best 2-colour split per cell
    def near_bg(c):
        return abs(c[0] - BG[0]) + abs(c[1] - BG[1]) + abs(c[2] - BG[2]) < 22

    lines = []
    for row in range(rows):
        out = []
        for col in range(cols):
            px = [img[row * 3 + j // 2][col * 2 + j % 2] for j in range(6)]
            if all(near_bg(p) for p in px):
                out.append(" ")
                continue
            best = None
            for m in range(32):                      # pixel 5 always in set B (symmetry)
                A = [px[j] for j in range(6) if m >> j & 1]
                B = [px[j] for j in range(6) if not m >> j & 1]
                ca = [sum(p[i] for p in A) / len(A) for i in range(3)] if A else None
                cb = [sum(p[i] for p in B) / len(B) for i in range(3)]
                err = sum((p[i] - cb[i]) ** 2 for p in B for i in range(3))
                if A:
                    err += sum((p[i] - ca[i]) ** 2 for p in A for i in range(3))
                if best is None or err < best[0]:
                    best = (err, m, ca, cb)
            _, m, ca, cb = best
            cb = tuple(int(v) for v in cb)
            ca = tuple(int(v) for v in ca) if ca else None
            if ca is None:                            # single colour cell
                out.append(" " if near_bg(cb) else f"\033[38;2;{cb[0]};{cb[1]};{cb[2]}m█{R}")
                continue
            if near_bg(cb):                           # B is background -> transparent
                out.append(f"\033[38;2;{ca[0]};{ca[1]};{ca[2]}m{_sextant(m)}{R}")
            elif near_bg(ca):
                out.append(f"\033[38;2;{cb[0]};{cb[1]};{cb[2]}m{_sextant(63 ^ m)}{R}")
            else:
                out.append(f"\033[38;2;{ca[0]};{ca[1]};{ca[2]};48;2;{cb[0]};{cb[1]};{cb[2]}m{_sextant(m)}{R}")
        lines.append("".join(out))
    return lines



def black_hole_cached(cols, rows, heat=0.0):
    """Current animation frame; each (size, heat, frame) is rendered once and reused."""
    frame = int(time.time() / 2) % FRAMES
    key = f"v8|{cols}x{rows}|{round(heat, 1)}|{frame}"
    store = read_json(BH_CACHE) or {}
    if key in store:
        return store[key]
    lines = black_hole(cols, rows, round(heat, 1), frame)
    store = {k: v for k, v in store.items() if k.startswith(f"v8|{cols}x{rows}|{round(heat, 1)}|")}
    store[key] = lines
    try:
        tmp = BH_CACHE.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(store), encoding="utf-8")
        os.replace(tmp, BH_CACHE)
    except OSError:
        pass
    return lines


# ------------------------------------------------------------------ agy session
def pid_alive(pid) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.OpenProcess.restype = wintypes.HANDLE
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k.GetExitCodeProcess.restype = wintypes.BOOL
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        k.CloseHandle.restype = wintypes.BOOL
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            code = wintypes.DWORD()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def is_third_party(model):
    m = (model or "").lower()
    return "claude" in m or "gpt" in m


def session_activity(root, session_id, models):
    if not session_id or Path(session_id).name != session_id or session_id == "..":
        return None
    d = root / session_id
    if not d.is_dir():
        return None
    runs = [r for r in (read_json(f) for f in d.glob("*.json")) if r]
    if not runs:
        return None
    now = time.time()
    runs.sort(key=lambda r: r.get("updated", 0))
    running = [r for r in runs if r.get("state") == "running"
               and (pid_alive(r["pid"]) if r.get("pid") is not None else now - (r.get("updated") or 0) < 600)]
    focus = running[-1] if running else runs[-1]
    model = focus.get("model") or "default"
    if running:
        state = f"{C_OK}●{R}" + (f"{C_OK}{len(running)}{R}" if len(running) > 1 else "")
    elif focus.get("status") == "SUCCESS":
        state = f"{C_FAINT}○{R}"
    else:
        state = f"{C_BAD}✗{R}"
    return {
        "state": state,
        "model": models.get(model, model),
        "kind": "3rd-party" if is_third_party(model) else "native",
        "effort": focus.get("effort", ""),
        "role": focus.get("role", ""),
        "ctx": focus.get("ctx", 0),
        "runs": len(runs),
        "tokens": sum(r.get("tokens", 0) for r in runs),
    }


# ------------------------------------------------------------------ layout
CLAUDE = (C_CLAUDE, "✳", "Claude")
AGY = (C_AGY, "✦", "agy Gemini")
CODEX = (C_CODEX, "⬡", "Codex")
DIV = f"{C_FAINT} │ {R}"


def brand(provider, state="", name=None):
    color, icon, title = provider
    label = f"{color}{BOLD}{icon} {name or title}{R}"
    return pad(label + (" " + state if state else ""), 15)


def quota_row(provider, windows, name=None):
    def cell(tag):
        used, reset = windows.get(tag, (None, None))
        return f"{C_MUTED}{tag}{R} {donut(used)} {pct(used)}  {C_TEXT}{rpad(dur(reset) or '—', 6)}{R}"
    return brand(provider, name=name) + cell("5h") + DIV + cell("wk")


def clipped(text, width):
    # Provider-supplied names can include emoji or terminal control characters.
    if not text.isascii() or not text.isprintable():
        text = "".join(c if c.isprintable() and unicodedata.east_asian_width(c) not in ("W", "F")
                       and not unicodedata.category(c).startswith("M") else "?" for c in text)
    return text if len(text) <= width else text[:width - 1] + "…"


def main():
    if "--refresh-agy" in sys.argv:
        refresh_agy()
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        d = json.load(sys.stdin)
    except Exception:
        d = {}

    cache = read_json(CACHE)
    maybe_spawn_refresh(cache)
    models = (cache or {}).get("models", {})
    groups = [g for g in (cache or {}).get("groups") or []      # agy runs Gemini only: hide the Claude/GPT pool
              if not re.search(r"claude|gpt", g.get("name", ""), re.IGNORECASE)]
    cols = term_cols() - 4  # Claude Code margins
    sid = d.get("session_id")
    model = (d.get("model") or {}).get("display_name", "Claude")
    effort = (d.get("effort") or {}).get("level", "")
    cw = d.get("context_window") or {}
    agents = [(AGY, session_activity(SESSIONS, sid, models)),
              (CODEX, session_activity(CODEX_SESSIONS, sid, {}))]

    # Reserve the right columns for activity totals before fitting model names.
    wide = cols >= 92
    def identity(title, detail, width):
        detail = (" " + clipped(detail, width - 3)) if detail else ""
        title = clipped(title, max(2, width - len(detail)))
        return pad(f"{C_TEXT}{title}{R}{C_MUTED}{detail}{R}", width)

    who = 32 if wide else 25
    ctx = f"{C_MUTED}ctx{R} "
    line = brand(CLAUDE) + identity(model, effort, who)
    u = cw.get("used_percentage")
    if u is not None:
        line += DIV + ctx + donut(u) + " " + pct(u)
        size, toks = cw.get("context_window_size"), cw.get("total_input_tokens")
        if toks is not None and size:
            line += f"  {C_TEXT}{tok(toks)}{R}{C_MUTED}/{tok(size)}{R}"
    session = [line]
    for provider, activity in agents:
        if not activity:
            continue
        if provider == CODEX:
            effort, role = activity["effort"], activity["role"]
            if not wide:
                effort = "med" if effort == "medium" else effort
                role = "inv." if role == "investigate" else role
            detail = " ".join(filter(None, (effort, role)))
        else:
            detail = activity["kind"] if wide else ""
        n = activity["runs"]
        totals = f"{n} run{'s' if n != 1 else ''} · {tok(activity['tokens'])}"
        if wide:
            totals += " tok"
        line = brand(provider, activity["state"], "agy" if provider == AGY else None)
        line += identity(activity["model"], detail, who)
        amount = tok(activity["ctx"]) if activity["ctx"] else "—"
        line += DIV + ctx + f"{C_TEXT}{rpad(amount, 5)}{R}"
        if 10 + vlen(line) + 2 + len(totals) > cols:
            totals = f"{n}× · {tok(activity['tokens'])}"
        session.append(line + f"  {C_MUTED}{totals}{R}")

    rl = merge_claude_limits(d.get("rate_limits"))
    fh, sd = rl.get("five_hour") or {}, rl.get("seven_day") or {}
    if fh or sd:
        windows = {tag: (w.get("used_percentage"), w.get("resets_at"))
                   for tag, w in (("5h", fh), ("wk", sd))}
        quiet = time.time() - max(fh.get("seen", 0), sd.get("seen", 0))
        age = f"  {C_MUTED}({dur(time.time() + quiet)}){R}" if quiet > 600 else ""
        limits = [quota_row(CLAUDE, windows) + age]
    else:
        limits = [brand(CLAUDE) + f"{C_MUTED}shows after the first reply{R}"]
    for group in groups:
        name = group.get("name", "?")
        short = "Gemini" if name.lower().startswith("gemini") else clipped(name, 8)
        windows = {b.get("window"): ((1 - float(b.get("remaining_fraction", 1))) * 100,
                                    iso_epoch(b.get("reset_time"))) for b in group.get("buckets", [])}
        if "weekly" in windows:
            windows["wk"] = windows["weekly"]
        limits.append(quota_row(AGY, windows, "agy " + short))
    if not groups:
        limits.append(brand(AGY) + f"{C_MUTED}loading quota…{R}")
    elif cache.get("error"):
        limits[-1] += f"  {C_WARN}agy failed{R}"
    limits.append(quota_row(CODEX, codex_limits()))

    left = []
    for title, rows in (("SESSION", session), ("LIMITS", limits)):
        for i, row in enumerate(rows):
            rule = "─" if len(rows) == 1 else "╭" if i == 0 else "╰" if i == len(rows)-1 else "│"
            gutter = f"{C_MUTED}{title if i == 0 else '':>7}{R} {C_FAINT}{rule}{R} "
            left.append(gutter + row)

    # ---------------- black hole on the right, only when there is room
    room = cols - max(vlen(l) for l in left) - 6
    if room >= 20:
        art_w = min(room, 28)
        heat = ((fh or {}).get("used_percentage") or 0) / 100
        art = black_hole_cached(art_w, len(left), heat=heat)
        start = cols - art_w
        left = [pad(l, start) + a for l, a in zip(left, art)]

    print("\n".join(re.sub(r"(?:\s|\033\[[0-9;]*m)+$", "", l) + R for l in left))


if __name__ == "__main__":
    main()
