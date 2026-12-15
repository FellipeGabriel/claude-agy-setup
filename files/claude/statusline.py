#!/usr/bin/env python3
"""Claude Code status line.

Claude context and per-session agy/Codex activity above shared provider quotas.
Codex quotas come exclusively from local rollout events. On wide terminals an
animated monochromatic ASCII black hole tracks Claude's five-hour usage.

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
REFRESH_EVERY = 300        # s: baseline `agy usage` poll (catches use from other machines / the agy app)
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


def hidden_startupinfo():
    if os.name != "nt":
        return None
    import subprocess
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si


def run_agy(*args):
    import subprocess
    r = subprocess.run(["agy", *args], capture_output=True, text=True, encoding="utf-8",
                       timeout=60, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                       startupinfo=hidden_startupinfo())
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
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.is_file():
            args[0] = str(pythonw)
        kw["startupinfo"] = hidden_startupinfo()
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
TERM_BG = (26, 27, 38)       # Tokyo Night background (#1a1b26)
_WHITE = (243, 247, 255)     # crisp silver-white monochrome core
CELL_ASPECT = 2.2            # JetBrains Mono height / width
FRAMES = 60


def _sextant(mask):
    """Unicode sextant glyph for a 2x3 bitmask (bits 0..5)."""
    if mask == 0:
        return " "
    if mask == 63:
        return "█"
    if mask == 21:
        return "▌"
    if mask == 42:
        return "▐"
    return chr(0x1FB00 + mask - 1 - (mask > 21) - (mask > 42))


def _bh_color(light):
    if light < 0:
        return tuple(round(c * max(0.0, 1.0 + 1.25 * light)) for c in TERM_BG)
    # Soft filmic tone-map so bright plasma waves never clip flat to white
    lum = 1.0 - math.exp(-1.55 * light)
    return tuple(round(c + (w - c) * lum) for c, w in zip(TERM_BG, _WHITE))


def _bh_sample(x, y, u):
    """Return (shadow_base, disk_light, ring_light, flow_phase, angle) at physical (x, y)."""
    r = math.hypot(x, y)
    angle = math.atan2(y, x)
    shadow = min(1.0, max(0.0, (2.76 - r) * 3.0))
    rim = r - 2.86 - 0.27 * max(0.0, math.sin(angle))
    ring = 1.12 * math.exp(-5.1 * rim * rim) + 0.19 * math.exp(-0.85 * rim * rim)
    ring *= 0.68 - 0.32 * math.sin(angle) - 0.13 * math.cos(angle)
    d = y - 0.092 * u - 0.89 * math.exp(-0.068 * x * x)
    extent = max(0.0, 1.0 - (u / 14.0) ** 2)
    disk = extent ** 0.72 * (1.0 - 0.012 * u) * (
        1.28 * math.exp(-6.7 * d * d) + 0.19 * math.exp(-1.1 * d * d)
        + 0.12 * math.exp(-9.0 * (d + 1.32 * extent) ** 2) * (1.0 - shadow))
    return -shadow * (1.0 - min(1.0, 2.8 * disk)), disk, ring, u * 0.59 + d * 0.8, angle


def _bh_groups(samples):
    """Fit two tones to the resting cell; keep the sextant boundary fixed during animation."""
    levels = [base * 0.14 + disk + ring for base, disk, ring, _, _ in samples]
    order = sorted(range(6), key=levels.__getitem__)
    if levels[order[-1]] - levels[order[0]] < 0.035:
        return " ", (), samples

    def err(indices):
        mean = sum(levels[i] for i in indices) / len(indices)
        return sum((levels[i] - mean) ** 2 for i in indices)

    k = min(range(1, 6), key=lambda i: err(order[:i]) + err(order[i:]))
    bright = order[k:]
    return (_sextant(sum(1 << i for i in bright)),
            tuple(samples[i] for i in bright), tuple(samples[i] for i in order[:k]))


_BH_LAYOUT_CACHE = {}


def _bh_layout(cols, rows):
    key = (cols, rows)
    cached = _BH_LAYOUT_CACHE.get(key)
    if cached is not None:
        return cached
    scale = min(rows / 4.0, cols / 24.0)

    def cell(col, row):
        samples = []
        for j in range(3):
            y = (row + (j + 0.5) / 3.0 - rows / 2.0) * CELL_ASPECT / scale - 0.19
            for i in range(2):
                x = col + (i + 0.5) / 2.0 - cols / 2.0
                samples.append(_bh_sample(x / scale, y, x * 28.0 / cols))
        return _bh_groups(tuple(samples))

    layout = tuple(tuple(cell(x, y) for x in range(cols)) for y in range(rows))
    _BH_LAYOUT_CACHE[key] = layout
    return layout


def black_hole(cols, rows, heat=0.0, frame=0):
    """Monochrome silver sextant Gargantua black hole (2*cols x 3*rows subpixels)."""
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    heat = 0.0 if heat != heat else min(1.0, max(0.0, float(heat)))
    t = math.tau * (int(frame) % FRAMES) / FRAMES
    gain = 0.88 + 0.24 * heat

    def near_bg(c):
        return abs(c[0] - TERM_BG[0]) + abs(c[1] - TERM_BG[1]) + abs(c[2] - TERM_BG[2]) <= 4

    def tone(group):
        total = 0.0
        for base, disk, ring, phase, angle in group:
            # Traveling plasma waves + bright knots racing smoothly across the accretion disk
            wave1 = 0.5 + 0.5 * math.cos(phase * 1.15 - 6.0 * t)
            wave2 = 0.5 + 0.5 * math.cos(phase * 2.10 - 10.0 * t + 1.2)
            knots = wave1 ** 3 * 0.95 + wave2 ** 4 * 0.65
            flow = 0.34 + 0.34 * wave1 + knots
            # Orbiting caustic glint gliding cleanly around the photon ring
            glint = (0.5 + 0.5 * math.cos(angle - 4.0 * t)) ** 3
            glint2 = (0.5 + 0.5 * math.cos(2.0 * angle + 3.0 * t)) ** 2
            lens = 0.42 + 0.78 * glint + 0.32 * glint2
            total += base + gain * (disk * flow + ring * lens)
        return _bh_color(total / len(group))

    # Subtle twinkling micro-stars in empty outer corners (single sextant subpixels)
    stars = {}
    if cols >= 20 and rows >= 4:
        star_specs = (
            (1, 0, 1, 0.0, 3), (cols - 2, 0, 2, 1.7, 2),
            (2, rows - 1, 16, 3.1, 2), (cols - 3, rows - 1, 32, 4.6, 3),
            (cols - 5, 0, 8, 2.3, 4), (4, rows - 1, 4, 5.2, 3),
        )
        for sx, sy, mask, off, spd in star_specs:
            tw = (0.5 + 0.5 * math.sin(spd * t + off)) ** 2
            if tw > 0.28:
                stars[(sx, sy)] = (_sextant(mask), _bh_color(0.18 + 0.55 * tw))

    lines = []
    for r_i, row in enumerate(_bh_layout(cols, rows)):
        parts = []
        for c_i, (glyph, bright, dark) in enumerate(row):
            dc = tone(dark)
            if not bright:
                if near_bg(dc) and (c_i, r_i) in stars:
                    sg, sc = stars[(c_i, r_i)]
                    parts.append(f"\033[38;2;{sc[0]};{sc[1]};{sc[2]}m{sg}{R}")
                else:
                    parts.append(" " if near_bg(dc) else f"\033[48;2;{dc[0]};{dc[1]};{dc[2]}m {R}")
                continue
            bc = tone(bright)
            if near_bg(dc) and near_bg(bc):
                parts.append(" ")
            elif near_bg(dc):
                parts.append(f"\033[38;2;{bc[0]};{bc[1]};{bc[2]}m{glyph}{R}")
            else:
                parts.append(f"\033[38;2;{bc[0]};{bc[1]};{bc[2]};48;2;{dc[0]};{dc[1]};{dc[2]}m{glyph}{R}")
        lines.append("".join(parts))
    return lines


def black_hole_cached(cols, rows, heat=0.0):
    """Current animation frame; each (size, heat, frame) is rendered once and reused."""
    frame = int(time.time()) % FRAMES
    heat = round(heat, 1)
    prefix = f"v12|{cols}x{rows}|{heat}|"
    key = prefix + str(frame)
    store = read_json(BH_CACHE) or {}
    if key in store:
        return store[key]
    lines = black_hole(cols, rows, heat, frame)
    store = {k: v for k, v in store.items() if k.startswith(prefix)}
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
CODEX = (C_CODEX, chr(0xF062F), "Codex")  # md-webhook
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
