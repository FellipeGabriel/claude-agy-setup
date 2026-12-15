# Claude Code + Antigravity (agy) + Codex + pstack: configuração completa

Este repositório recria numa máquina Windows o ambiente de engenharia com 3 famílias de modelos (Anthropic + Google + OpenAI):

- o **Claude Code (Opus medium)** faz o trabalho direto: planeja, codifica, testa e integra (o Opus resolve em menos tokens do que um delegado que começa do zero);
- subagentes **Sonnet medium nativos** só entram em trabalho em massa ou paralelo que inundaria o contexto;
- o **Codex GPT-6.3 Astra medium** atua em sandbox `read-only` como **agente investigativo determinístico** (`--investigate`) para rastreamento de causa raiz, forense e impacto de migrações, e como **contraprova determinística** (`--review`) em lógica complexa, migrações ou fallback cross-vendor do `agy`;
- o **agy Gemini 4 Neon medium** é o portão de qualidade padrão (`--review`), dá segunda opinião em bifurcações de design e atua como juiz; em mudanças grandes ou sensíveis, um hook `Stop` garante o portão de revisão (`agy --review` ou `codex --review`);
- o **pstack** (o `poteto-mode`) entra em tarefas de engenharia substanciais nos harnesses;
- uma **barra de status** mostra o contexto da sessão, os limites de 5h e da semana do Claude e do agy, e um buraco negro animado.

Tudo é reproduzido com **um comando**. Os planos e modelos são os mesmos; só a máquina muda.

---

## 1. Pré-requisitos

| item | por quê | como verificar |
|---|---|---|
| Windows 10/11 | caminhos e APIs do Windows usados pela barra | — |
| **Python 3.11+** no PATH (testado no 3.13) | barra, wrapper do agy e instalador | `python --version` |
| **Claude Code**, plano Pro, Max ou Ultra | os campos `rate_limits` só existem em planos de assinatura | `claude --version` |
| **Git for Windows** (inclui Git Bash) | o Claude Code roda os comandos da barra pelo Git Bash | `git --version` |
| **Antigravity CLI (`agy`)**, com login feito | subagentes, cota e revisão | `agy usage` mostra as cotas |
| **OpenAI Codex CLI (`codex`)**, com login feito | investigação determinística e contraprova (`gpt-6.3-astra`, effort `medium`) | `codex --version` e `codex doctor` |
| **WezTerm** com **JetBrainsMono Nerd Font** e tema **Tokyo Night** | os donuts usam glifos Nerd Font; o buraco negro foi calibrado para essa fonte (célula 1:2,2) e esse fundo (`#1a1b26`) | `.wezterm.lua`: `config.font = wezterm.font_with_fallback({"JetBrainsMono Nerd Font"})`, `config.color_scheme = "Tokyo Night"` |

O login no agy é feito uma vez, no modo interativo: rode `agy` e entre com a sua conta Google. No Codex, rode `codex login` uma vez (o modo headless `codex exec` reaproveita o login).

## 2. Instalação

```powershell
git clone https://github.com/FellipeGabriel/claude-agy-setup
cd claude-agy-setup
python install.py              # instala tudo
# python install.py --dry-run  # só mostra o plano
```

Depois:
1. Feche e reabra todas as sessões do Claude Code. O `CLAUDE.md` e as regras só são lidos quando a sessão começa.
2. Se o instalador avisar que o agy não tem login, rode `agy` uma vez.

O instalador pode ser rodado de novo sem risco. Se nada mudou, ele relata tudo como `unchanged`. Antes de mudar um arquivo existente, ele salva uma cópia `.bak-<data>`.

### O que o instalador faz

| origem (repo) | destino | papel |
|---|---|---|
| `files/claude/statusline.py` | `~/.claude/statusline.py` | barra de status |
| `files/claude/CLAUDE.md` | `~/.claude/CLAUDE.md` | regra global: pstack sempre ativo e os papéis do time |
| `files/claude/rules/pstack-models.md` | `~/.claude/rules/pstack-models.md` | modelo de cada papel do pstack, carregado em toda sessão |
| `files/claude/skills/agy/**` | `~/.claude/skills/agy/**` | skill `/agy`, com o wrapper, a checagem e o texto do revisor |
| `files/claude/skills/codex/**` | `~/.claude/skills/codex/**` | skill `/codex`, com o wrapper (`gpt-6.3-astra` medium), prompts de investigação/revisão e checagem |
| `files/claude/hooks/agy_review_gate.py` | `~/.claude/hooks/agy_review_gate.py` | hook `Stop`: não deixa encerrar um turno com mudança grande/sensível sem portão de revisão (`agy --review` ou `codex --review`) |
| `files/gemini/config/rules/pstack.md` | `~/.gemini/config/rules/pstack.md` | regra global do agy: pstack em tarefas de engenharia |
| `files/pstack-agy/antigravity.md` | `~/.gemini/config/plugins/pstack/docs/harness/antigravity.md` | tradução dos nomes do Cursor para as ferramentas do agy |
| (merge) | `~/.claude/settings.json` | `statusLine`, hook `Stop`, `modelSettings` (`effortLevel: medium`, `autoCompactWindow: 200k` em Opus e Sonnet), marketplace `cursor-plugins`, plugin `pstack` habilitado |
| (comandos) | Claude Code | `claude plugin marketplace add cursor/plugins` e `claude plugin install pstack@cursor-plugins` |
| (comandos) | agy | instala uma cópia ajustada do pstack (`agy plugin install`) |

O marcador `__HOME__` nos arquivos vira a pasta do usuário da máquina nova. Por isso o nome de usuário pode ser diferente.

---

## 3. O time: quem faz o quê

| quem | papel | onde está configurado |
|---|---|---|
| **Claude nativo Opus medium** (a sessão do Claude Code) | **faz o trabalho**: planeja, codifica, depura, testa, integra, escreve a documentação e decide no fim | `CLAUDE.md`, `settings.json` |
| **Sonnet nativo medium** (subagentes `pstack:poteto-agent`) | **só trabalho em massa ou paralelo** (refactor mecânico grande, suíte de testes em muitos arquivos), com brief fechado, stop rule e `model`/`effort` explícitos | `CLAUDE.md`, `pstack-models.md` |
| **`Explore` (Haiku low)** | varreduras só de leitura em muitos arquivos; poucos arquivos o Opus lê direto | `CLAUDE.md` |
| **Codex GPT-6.3 Astra medium** (`codex_task.py`) | **investigador determinístico (`--investigate`) e contraprova (`--review`)** em sandbox `read-only`: rastreia causa raiz multi-arquivo, forense de runtime/trace, impacto de migrações e valida lógica complexa/máquinas de estado. Também serve de fallback cross-vendor quando a cota Gemini acaba, e entra nos painéis `arena` / `interrogate`. **Nunca faz trabalho braçal.** Roda só modelos GPT/Codex e esforço `low`/`medium`/`high` | `CLAUDE.md`, `pstack-models.md`, `skills/codex/` |
| **agy Gemini 4 Neon medium** | **o portão de qualidade padrão** (`--review`): desconfia das afirmações, exige prova e dá `VERDICT: PASS/FAIL`. Também dá a segunda opinião em bifurcações de design, é juiz do arena e um dos revisores do interrogate. **Nunca faz trabalho braçal.** Escalada para `gemini-4-neon-high` só em revisões críticas (segurança/migração/concorrência). O agy roda **só modelos Gemini**: o script recusa `claude-*` e `gpt-*` | `pstack-models.md`, `review_gate.md` |
| **Opus nativo high** (escalada) | só em casos raros e difíceis, dizendo o porquê | `pstack-models.md` |
| Fable / `xhigh` | fora do plano / proibidos; nunca são usados | `pstack-models.md`, `CLAUDE.md` |

### Ciclo de uma tarefa

```
você ──> Claude nativo Opus medium (poteto-mode só em tarefa substancial)
            │  (se bug complexo / demanda multi-arquivo / forense)
            ├──> Codex GPT-6.3 Astra medium --investigate (read-only) ──> causa raiz + plano mínimo
            │  edita, roda os testes e coleta a evidência ele mesmo
            │  (subagente Sonnet medium só para trabalho em massa ou paralelo)
            ▼
        mudança >= 50 linhas, >= 3 arquivos ou caminho sensível?
            │ não -> responde direto, sem revisão
            ▼ sim
        portão de revisão: agy Gemini Neon medium --review (padrão)
                           OU Codex GPT-6.3 Astra medium --review (lógica complexa / migração / fallback)
                           (ambos em mudanças críticas de segurança/migração/concorrência)
            │ VERDICT: FAIL -> corrige e re-review (--resume, máx 2 rodadas)
            ▼
        Claude nativo integra e responde
```

### Quando o agy e o Codex entram sem você pedir

| situação | o que acontece |
|---|---|
| bug complexo, demanda multi-arquivo desconhecida, forense de trace/runtime ou análise de impacto de migração | **investigação read-only** antes de editar: `codex_task.py --investigate` (`gpt-6.3-astra`, effort `medium`) |
| o turno mudou **>= 50 linhas**, **>= 3 arquivos** ou um **caminho sensível** (hooks, settings, rules, skills, `CLAUDE.md`, CI, migrations) | **portão de revisão** antes de encerrar. O hook `Stop` (`agy_review_gate.py`) soma as linhas de cada `Edit`/`Write` (escrita via shell conta 25), ignora temp/scratchpad/memória (inclusive via variáveis como `$S/brief.md`) e só bloqueia acima do limite até rodar `agy_task.py --review` ou `codex_task.py --review`. Mudanças menores passam sem revisão |
| bifurcação de design ou causa raiz não provada | segunda opinião: `agy --model gemini-4-neon-medium --mode plan` (ou `codex --investigate` se rastreamento determinístico de código resolver) |
| arena / interrogate do pstack | painel cross-vendor com Gemini 4 Neon medium + GPT-6.3 Astra medium (+ Opus medium no interrogate) |

O hook não gasta nada quando não há edição. Ele ignora arquivos temporários, o scratchpad e as memórias, e qualquer erro dele libera o turno, nunca trava.

---

## 4. Skill `agy` (Claude Code -> Antigravity)

Arquivo: `~/.claude/skills/agy/scripts/agy_task.py`. Ele chama **o binário oficial `agy` sem modificação**, em modo headless (`agy -p --output-format stream-json`).

```bash
python "~/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --model gemini-4-neon-medium --mode plan --prompt-file pergunta.md
python "~/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --review --prompt-file review.md
```

| flag | efeito |
|---|---|
| `--model` | um modelo Gemini (`gemini-4-neon-medium` padrão; `gemini-4-neon-high` só em escalada crítica). Uma lista separada por vírgula usa o primeiro com cota abaixo de 90% (5h e semanal). Modelos `claude-*` e `gpt-*` são recusados (exit 2) |
| `--pool-limit N` | muda o limite de 90% |
| `--review` | revisor rigoroso: põe `review_gate.md` no início do prompt; padrão `gemini-4-neon-medium` em modo `plan` |
| `--mode plan / accept-edits` | só leitura / pode editar arquivos (padrão `accept-edits`; `plan` com `--review`) |
| `--allow-cmd "pytest"` | libera um comando (o prefixo e qualquer argumento depois dele). Peça ao agy comandos simples, sem `;` nem pipes |
| `--resume ID` | continua a mesma conversa do agy, mantendo o contexto e o cache |
| `--compact` | compacta uma conversa grande antes do próximo pedido (junto com `--resume`) |
| `--no-pstack` | não põe as regras do pstack (`worker.md`) no início do brief |
| `--full` | não corta a resposta (o padrão corta em 8k caracteres) |
| `--yolo` | aprova tudo. Só use quando quiser isso de propósito |

**Códigos de saída:** `0` ok · `1` falha · `2` modelo não permitido · `3` cota Gemini esgotada antes de começar (a revisão vai para um Opus medium nativo; outras tarefas para Sonnet medium) · `4` **HANDOFF**: a cota acabou no meio (mesmo fallback; o relatório traz a conversa, os arquivos, a mudança no git e a última resposta).

**Prompts longos:** acima de 8k caracteres, o prompt vai pela entrada padrão (stream-json), porque o Windows limita a linha de comando a ~32k caracteres. Diffs grandes funcionam.

**Sem janela piscando:** toda chamada de processo (agy, git) usa `CREATE_NO_WINDOW`.

**Recuperação automática:** se uma execução termina sem resposta porque um comando foi negado, o script retoma a mesma conversa uma vez, pede a resposta final e marca isso com `auto-recovered: …`.

**Economia de tokens:**
- as regras do pstack vão no início do brief, um prefixo fixo que aproveita o cache do Gemini;
- respostas são cortadas em 8k caracteres;
- listas longas de ferramentas viram contagem por ferramenta;
- o relatório mostra o percentual de cache;
- quando o contexto do agy passa de 120k tokens, o relatório sugere `--compact`.

**Checagem:** `python ~/.claude/skills/agy/scripts/check_agy_task.py` deve imprimir `ALL CHECKS PASS`. Ela testa a escolha de modelo, a recusa de modelos não permitidos, a detecção de cota esgotada, a recuperação e a junção das duas execuções.

### Termos do Antigravity (cláusula 6)

**Permitido:**
- rodar o CLI sem modificação em modo headless;
- chamá-lo como ferramenta ou subagente de outro harness;
- usar ACP, MCP, skills, rules e plugins.

**Proibido:**
- usar os tokens OAuth ou as credenciais do agy fora do runtime oficial (nunca leia `~/.gemini` para isso);
- chamar os endpoints do Antigravity diretamente;
- modificar o runtime;
- usar o agy como "proxy de modelo cru" no loop de outro agente;
- compartilhar ou revender a conta.

Toda esta configuração fica dentro do permitido.

---

## 4.5. Skill `codex` (Claude Code -> OpenAI Codex CLI / GPT-6.3 Astra)

Arquivo: `~/.claude/skills/codex/scripts/codex_task.py`. Ele chama **o binário oficial `codex` sem modificação**, em modo headless (`codex exec -m gpt-6.3-astra -c 'model_reasoning_effort="medium"' -c 'approval_policy="never"' -s read-only --skip-git-repo-check --json -`).

```bash
python "~/.claude/skills/codex/scripts/codex_task.py" --cwd <repo> --investigate --prompt-file pergunta.md
python "~/.claude/skills/codex/scripts/codex_task.py" --cwd <repo> --review --prompt-file review.md
```

### Melhores práticas da OpenAI para `gpt-6.3-astra` (`medium`)
- **Por que `medium` effort:** benchmarks da OpenAI (Terminal-Bench 4.1 e Vals Code Migration) mostram `medium` como o ponto ideal de precisão/custo para depuração multi-arquivo, migração de código e verificação determinística.
- **Prompt subtrativo ("start by trimming"):** não empilhe regras genéricas de estilo nem microgerencie formatação; `gpt-6.3-astra` segue convenções do projeto nativamente e pode brigar com instruções excessivas.
- **Estrutura em 4 partes:** envie o brief com `<goal>`, `<context>` (caminhos, logs, diff e evidências), `<constraints>` e `<done_when>`.
- **Guardrails explícitos:** o System Card da OpenAI nota que o Astra é persistente e tende a avançar sem pausar se não houver limites claros. Por isso o wrapper sempre fixa `-s read-only` (e `sandbox_mode="read-only"` no `--resume`) e `approval_policy="never"` em `--investigate` e `--review`.

| flag | efeito |
|---|---|
| `--investigate` | agente investigativo read-only: põe `investigate_prompt.md` no início do prompt e força `-s read-only` |
| `--review` | contraprova determinística (`VERDICT: PASS/FAIL` validado no final): põe `review_gate.md` no início do prompt, força `-s read-only` e satisfaz o hook `Stop` |
| `--model` | padrão `gpt-6.3-astra` (recusa `claude-*`, `gemini-*` e nomes fora de `gpt-*`/`codex-*`/`o\d*`, exit 2) |
| `--effort` | `low`, `medium` (padrão) ou `high` (escalada crítica; `xhigh`/`max`/`ultra`/`persistent` recusados, exit 2) |
| `--sandbox` | `read-only` (padrão) ou `workspace-write` (apenas sem `--review`/`--investigate`) |
| `--resume ID` | continua a mesma thread (`codex exec resume <thread_id>`), preservando contexto, cache e o sandbox `read-only` |
| `--ephemeral` | não grava sessão em disco (não pode ser retomada) |
| `--no-pstack` | não põe `worker.md` do pstack no início do brief |
| `--full` | não corta a resposta (o padrão corta em 8k caracteres preservando o final para nunca perder o `VERDICT`) |

**Prompts longos:** o prompt sempre vai pela entrada padrão (`-`), sem limite de linha de comando do Windows.

**Códigos de saída:** `0` ok · `1` falha (inclui `--review` sem `VERDICT: PASS|FAIL` terminal) · `2` modelo ou effort não permitido · `4` **HANDOFF** (limite de taxa/cota OpenAI: faz fallback para `agy --review` / `agy --mode plan`, ou nativo `opus medium`).

**Checagem:** `python ~/.claude/skills/codex/scripts/check_codex_task.py` deve imprimir `ALL CHECKS PASS`.

---

## 5. pstack

[pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT, Lauren Tan / "poteto") é um conjunto de 59 skills: `poteto-mode` com 22 playbooks, 24 princípios, arena, swarm, interrogate, unslop e outras. O pstack em si não tem hooks; o único hook desta configuração é o portão de revisão (seção 3).

### No Claude Code
- **Instalação** (o instalador faz): `claude plugin marketplace add cursor/plugins` e `claude plugin install pstack@cursor-plugins`.
- **Custo fixo:** cerca de 4,8k tokens por sessão, só a lista de nomes das skills (fica no cache depois da primeira mensagem). O conteúdo de cada skill só é carregado quando ela é usada (`claude plugin details pstack@cursor-plugins`).
- **Sempre ativo:** o `poteto-mode` tem `disable-model-invocation: true`, ou seja, só entra por slash command. O `~/.claude/CLAUDE.md` faz com que toda tarefa de engenharia não trivial siga o poteto-mode. Ele lê `skills/poteto-mode/SKILL.md` e `docs/harness/claude-code.md` da versão mais nova em `~/.claude/plugins/cache/cursor-plugins/pstack/`. Conversa simples não paga esse custo.
- **Modelos por papel:** `~/.claude/rules/pstack-models.md`, que o Claude Code carrega em toda sessão. Ele estende o formato do pstack com notações de harness:
  - `agy <modelo>`: o papel roda pelo wrapper do agy (só Gemini);
  - `codex <modelo> <effort>`: o papel roda pelo wrapper do Codex (só GPT/Codex, padrão `gpt-6.3-astra medium`);
  - `(native: …)`: o fallback no Claude nativo se os harnesses externos ficarem sem cota.

  | papel do pstack | modelo |
  |---|---|
  | feature, refactoring, bug-fix, perf-issue, hillclimb | sonnet medium > opus medium (nativo) |
  | swarm workers | sonnet medium (nativo) |
  | judgment and prose | opus medium (nativo) |
  | investigation (extensão local) | codex gpt-6.3-astra medium (fallback: agy gemini-4-neon-medium, nativo: opus medium) |
  | review (extensão local) | agy gemini-4-neon-medium \| codex gpt-6.3-astra medium (nativo: opus medium) |
  | arena runners | sonnet medium, opus medium (nativo) |
  | arena cross-judge pool | agy gemini-4-neon-medium, codex gpt-6.3-astra medium |
  | interrogate reviewers | agy gemini-4-neon-medium, codex gpt-6.3-astra medium, opus medium |

- **Escalada:** quando um papel delegado ao Sonnet falha o mesmo check, sobe para `opus medium`; `opus high` fica restrito a casos raros. Nada roda em `xhigh`.

### No agy
- **Instalação:** o instalador copia o pstack instalado no Claude Code, ajusta o `poteto-agent` para `model: inherit` (o agy só aceita `inherit|flash|pro`), adiciona `docs/harness/antigravity.md` e roda `agy plugin install`.
- **Regra global** `~/.gemini/config/rules/pstack.md` (`trigger: model_decision`): o agy usa o poteto-mode em tarefas de engenharia. Quando o brief já traz `<operator_rules source="pstack worker.md">`, ele age como delegado.
- **Briefs do wrapper:** toda conversa nova começa com o `worker.md` do pstack, as regras de operador. Por exemplo: não fazer perguntas no meio da tarefa, PR no formato `type(scope): subject` e corpo com `Why / What changed / Scope / Tradeoffs / Blast Radius / Verification`.

---

## 6. Barra de status

```
SESSION ╭ ✳ Claude       Opus 5.5 medium                   │ ctx ◔  17%  168k/1M
        │ ✦ agy ○        Gemini 4 Neon (High) native       │ ctx   15k  3 runs · 90k tok
        ╰ 󰘯 Codex ●      gpt-6.3-astra medium review       │ ctx     —  1 run · 0 tok
 LIMITS ╭ ✳ Claude       5h ◔  38%   3h05m │ wk ◕  75%   1d08h
        │ ✦ agy Gemini   5h ◔  12%   2h39m │ wk ◔   5%   6d00h
        ╰ 󰘯 Codex        5h ◔   5%   4h12m │ wk ◔   1%   5d21h
```

No WezTerm com JetBrainsMono Nerd Font e fundo Tokyo Night (`#1a1b26`), o ✳ Claude aparece em terracota, o ✦ agy Gemini em azul elétrico e o 󰘯 Codex em verde-menta. O ícone do Codex usa uma célula da Nerd Font (`nf-md-webhook`, `U+F062F`). Em 80 colunas, a barra abrevia detalhes e oculta o buraco negro.

- **SESSION** mostra o modelo e o contexto do Claude. As linhas de agy e Codex aparecem após a primeira execução de cada um na sessão atual. `●` indica execução em andamento, `●2` indica duas em paralelo, `○` indica sucesso e `✗` indica falha ou interrupção.
- Cada linha de agente soma as execuções e os tokens da sessão. No Codex, a barra mostra também o esforço e a função (`task`, `review` ou `investigate`). Assim que o CLI informa o uso no fim de um turno, `ctx` mostra os tokens de entrada desse turno, incluindo o cache. O total soma entrada e saída sem contar o cache ou o raciocínio duas vezes.
- **LIMITS** mostra a porcentagem usada e o tempo até a renovação em 5 horas (`5h`) e na semana (`wk`). Os círculos enchem em oito passos, em verde abaixo de 50%, amarelo de 50% a menos de 80% e vermelho a partir de 80%.

**De onde vêm os dados, sem chamadas extras de API e sem credenciais:**
- **Claude:** o campo `rate_limits` que o próprio Claude Code passa para a barra. Como cada terminal só se atualiza depois de uma resposta, todos gravam o que veem em `~/.claude/cache/claude-rate-limits.json`, e cada barra mostra a leitura mais recente. Regra de junção:
  - mesma janela (resets a até 1h um do outro na de 5h, 12h na semanal): fica o maior valor;
  - reset mais tarde: começou uma janela nova;
  - reset já passou: descarta.

  `Claude (25m)` indica há quanto tempo veio a última leitura.
- **agy:** o comando oficial `agy usage --json`, em segundo plano e com cache:
  - a cada 5 minutos (300 s) quando o agy está ocioso;
  - quando os arquivos de conversa do agy mudam, com intervalo mínimo de 12 s entre consultas.

  Só um processo consulta por vez, e o `agy usage` não gasta cota. Histórico em `~/.claude/cache/agy-usage-refresh.log`.

  No Windows, a barra prefere o `pythonw.exe` da mesma pasta do interpretador atual. Para evitar que uma janela de console pisque na tela, tanto o processo de atualização quanto o `agy.exe` usam `CREATE_NO_WINDOW` e `STARTF_USESHOWWINDOW` com `SW_HIDE`.
- **Codex** lê os eventos `token_count` dos dez arquivos `rollout-*.jsonl` modificados mais recentemente em `~/.codex/sessions/AAAA/MM/DD/`. A barra prioriza `limit_id=codex` e usa a leitura mais recente pelo horário do evento. Identifica as janelas por duração (300 e 10080 minutos). Uma janela vencida ou ausente mostra `n/a` e `—` até a próxima leitura válida, sem afetar a outra. O cache em `~/.claude/cache/codex-rate-limits.json` usa caminho, data de modificação e tamanho. A barra não consulta a rede nem lê credenciais do Codex.
- O script `codex_task.py` registra a atividade em `~/.claude/cache/codex-sessions/<CLAUDE_CODE_SESSION_ID>/<data-hora>-<pid>.json` quando o Claude informa o ID da sessão.
- **Execuções zumbis:** cada execução grava o número do processo (PID), e a barra confere se ele ainda existe. Uma execução interrompida não aparece mais como "rodando".

**O buraco negro monocromático (sextantes 56×12)** aparece quando sobram pelo menos 20 colunas à direita. Cada célula usa glifos sextante (`U+1FB00..`, 2×3 subpixels desenhados nativamente pelo WezTerm) com dois tons prateados em truecolor e bordas fixas durante a animação — sombra circular compacta mais escura que o fundo, arco superior luminoso, reflexo inferior sutil e disco de acreção longo cruzando a frente com ondas prateadas fluidas. Células próximas ao `#1a1b26` ficam transparentes para se dissolver sem borda.

Com `refreshInterval: 1` no `settings.json`, a barra exibe um quadro por segundo. O ciclo de 60 quadros dura um minuto. A barra reutiliza os quadros salvos em `~/.claude/cache/blackhole-frames.json` para o mesmo tamanho e nível de brilho.

**Personalizar** (em `statusline.py`):
- `TERM_BG`: a cor de fundo do terminal, para o brilho se dissolver sem borda;
- `CELL_ASPECT`: altura ÷ largura da célula da fonte (JetBrains Mono = 2,2);
- `art_w = min(room, 28)`: a largura do desenho;
- `REFRESH_EVERY` e `REFRESH_MIN_GAP`: o ritmo de consulta do agy.

Valores maiores de `refreshInterval` reduzem a frequência de atualização e pulam quadros.

---

## 7. Verificação depois de instalar

O `install.py` já roda estas checagens no final. Para rodar à mão:

```powershell
python -I -m py_compile $HOME/.claude/statusline.py
python -I $HOME/.claude/skills/agy/scripts/check_agy_task.py     # ALL CHECKS PASS
python -I $HOME/.claude/skills/codex/scripts/check_codex_task.py # ALL CHECKS PASS
agy usage                                                         # cotas aparecem = login ok
codex doctor                                                      # auth + websocket ok
agy plugin list                                                   # pstack (enabled)
claude plugin details pstack@cursor-plugins                       # 59 skills, 2 agents
```

Para testar o time de ponta a ponta, abra uma sessão nova do Claude Code e peça uma mudança comum, sem citar o agy (por exemplo: "cria um script que conta linhas de um arquivo, com um teste"). O Claude faz a mudança direto; se ela passar do limite do portão (por exemplo, script + teste com 50+ linhas), antes de encerrar o turno o hook faz o Claude rodar o portão do Gemini sozinho; a revisão aparece na conversa com `VERDICT: PASS` ou `FAIL`.

## 8. Solução de problemas

| sintoma | causa / correção |
|---|---|
| a barra não aparece | sessão aberta antes da instalação; `python` fora do PATH do Git Bash; rode `claude --debug` para ver o erro |
| os donuts aparecem como quadrados | o terminal não está com uma Nerd Font |
| o buraco negro fica oval ou com borda | `CELL_ASPECT` ou `TERM_BG` não batem com a fonte ou o tema |
| os números do Claude não aparecem | só existem em planos de assinatura, e só depois da primeira resposta da sessão |
| o agy diz `authentication required` | rode `agy` uma vez no modo interativo; nunca mexa em arquivos de credencial |
| `DENIED` no relatório | falta `--allow-cmd` (o prefixo precisa bater com a linha inteira do comando) |
| exit 3 / exit 4 | cota Gemini esgotada: a revisão vai para um Opus medium nativo |
| o hook pede revisão numa mudança trivial | o Claude responde em uma linha por que pula o portão; o hook só bloqueia uma vez por turno |
| janela de cmd piscando | rode o instalador de novo: as versões atuais usam `CREATE_NO_WINDOW` |
| uso do Claude feito no claude.ai ou no celular não aparece | a barra só vê o que algum terminal Claude Code desta máquina recebeu |

## 9. Atualizar

```powershell
git pull                                  # se você versionou mudanças
claude plugin update pstack@cursor-plugins
python install.py                         # refaz a cópia do pstack no agy e sincroniza os arquivos
```

## 10. Estado local (fora do repositório)

Ficam em `~/.claude/cache/` e são recriados sozinhos:
- `agy-usage.json`, `agy-usage-refresh.log`;
- `claude-rate-limits.json`;
- `blackhole-frames.json`;
- `agy-sessions/`, `agy-runs/`, `codex-runs/` (logs brutos de cada execução).

Também ficam fora as memórias do Claude (`~/.claude/projects/...`), que são de cada máquina.
