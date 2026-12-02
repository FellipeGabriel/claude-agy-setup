# Claude Code + Antigravity (agy) + pstack: configuração completa

Este repositório recria numa máquina Windows o ambiente montado em 02/12/2026:

- o **Claude Code** orquestra o trabalho;
- o **agy Claude Opus 5.5** faz o trabalho pesado, usando a cota do Antigravity;
- o **agy Gemini 4 Neon** revisa e julga, com rigor;
- o **pstack** (o `poteto-mode`) é o modo padrão de engenharia nos dois harnesses;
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
| **WezTerm** com **JetBrainsMono Nerd Font** e tema **Tokyo Night** | os donuts usam glifos Nerd Font; o buraco negro foi calibrado para essa fonte (célula 1:2,2) e esse fundo (`#1a1b26`) | `.wezterm.lua`: `config.font = wezterm.font_with_fallback({"JetBrainsMono Nerd Font"})`, `config.color_scheme = "Tokyo Night"` |

O login no agy é feito uma vez, no modo interativo: rode `agy` e entre com a sua conta Google. O modo headless reaproveita esse login.

## 2. Instalação

```powershell
git clone <seu-repo-privado> claude-agy-setup     # ou copie a pasta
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
| `files/gemini/config/rules/pstack.md` | `~/.gemini/config/rules/pstack.md` | regra global do agy: pstack em tarefas de engenharia |
| `files/pstack-agy/antigravity.md` | `~/.gemini/config/plugins/pstack/docs/harness/antigravity.md` | tradução dos nomes do Cursor para as ferramentas do agy |
| (merge) | `~/.claude/settings.json` | `statusLine`, marketplace `cursor-plugins`, plugin `pstack` habilitado |
| (comandos) | Claude Code | `claude plugin marketplace add cursor/plugins` e `claude plugin install pstack@cursor-plugins` |
| (comandos) | agy | instala uma cópia ajustada do pstack (`agy plugin install`) |

O marcador `__HOME__` nos arquivos vira a pasta do usuário da máquina nova. Por isso o nome de usuário pode ser diferente.

---

## 3. O time: quem faz o quê

| quem | papel | onde está configurado |
|---|---|---|
| **Claude nativo** (a sessão do Claude Code) | **orquestrador**: planeja, escreve os briefs, integra, escreve a documentação e decide no fim | `CLAUDE.md` |
| **agy Claude Opus 5.5 medium** | **o trabalho pesado**: código, bugs, refactors, perf e tarefas em massa. Sempre Opus, nunca Sonnet. Usa o pool "Claude and GPT" do Antigravity **até 98%** | `pstack-models.md` |
| **agy Gemini 4 Neon high** | **o revisor rigoroso** (`--review`): desconfia das afirmações, exige prova e dá `VERDICT: PASS/FAIL`. Também é o juiz do arena e um dos revisores do interrogate. **Nunca faz trabalho braçal.** Usa o pool Gemini **até 90%** | `pstack-models.md`, `review_gate.md` |
| **Opus nativo medium** | assume o trabalho pesado quando o pool Claude do agy acaba | `pstack-models.md` (`native:`) |
| **Sonnet nativo medium** | último recurso | `pstack-models.md` |
| Fable | não está no plano; nunca é usado | `pstack-models.md`, `CLAUDE.md` |

### Ciclo de uma tarefa

```
você ──> Claude nativo (orquestrador, poteto-mode)
            │  brief: contexto -> restrições -> tarefa (instrução no fim)
            ▼
        agy Claude Opus 5.5 medium ──(edita, roda testes)──> relatório
            │                                   │ cota esgotou?
            │                                   ├─ antes de começar: exit 3 -> Opus nativo
            │                                   └─ no meio:          exit 4 HANDOFF -> Opus nativo continua
            ▼
        Claude nativo coleta evidência real (diff + saída dos testes, rodados por ele)
            ▼
        agy Gemini Neon high --review ──> VERDICT: PASS | FAIL (achados + provas exigidas)
            │ FAIL -> volta ao implementador (--resume) -> nova revisão (até 3 rodadas)
            ▼
        Claude nativo integra e responde
```

---

## 4. Skill `agy` (Claude Code -> Antigravity)

Arquivo: `~/.claude/skills/agy/scripts/agy_task.py`. Ele chama **o binário oficial `agy` sem modificação**, em modo headless (`agy -p --output-format stream-json`).

```bash
python "~/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --model claude-opus-5-5-medium --prompt-file brief.md
python "~/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --review --prompt-file review.md
```

| flag | efeito |
|---|---|
| `--model A,B` | lista de prioridade: usa o primeiro modelo cujo pool está abaixo do limite (Claude/GPT 98%, Gemini 90%, nas janelas de 5h e semanal) |
| `--pool-limit N` | sobrescreve os dois limites |
| `--review` | revisor rigoroso: põe `review_gate.md` no início do prompt; padrão `gemini-4-neon-high` em modo `plan` |
| `--mode plan / accept-edits` | só leitura / pode editar arquivos (padrão: `accept-edits`) |
| `--allow-cmd "pytest"` | libera um comando (o prefixo e qualquer argumento depois dele). Peça ao agy comandos simples, sem `;` nem pipes |
| `--resume ID` | continua a mesma conversa do agy, mantendo o contexto e o cache |
| `--compact` | compacta uma conversa grande antes do próximo pedido (junto com `--resume`) |
| `--no-pstack` | não põe as regras do pstack (`worker.md`) no início do brief |
| `--full` | não corta a resposta (o padrão corta em 8k caracteres) |
| `--yolo` | aprova tudo. Só use quando quiser isso de propósito |

**Códigos de saída:** `0` ok · `1` falha · `3` todos os pools da lista já estavam esgotados antes de começar (fazer no nativo) · `4` **HANDOFF**: a cota acabou no meio da tarefa (o relatório traz a conversa, os arquivos escritos, a mudança no git e a última resposta, para o Opus nativo continuar).

**Recuperação automática:** se uma execução termina sem resposta porque um comando foi negado, o script retoma a mesma conversa uma vez, pede a resposta final e marca isso com `auto-recovered: …`.

**Economia de tokens:**
- as regras do pstack vão no início do brief, um prefixo fixo que aproveita o cache do Gemini e do Claude;
- respostas são cortadas em 8k caracteres;
- listas longas de ferramentas viram contagem por ferramenta;
- o relatório mostra o percentual de cache;
- quando o contexto do agy passa de 120k tokens, o relatório sugere `--compact`.

**Checagem:** `python ~/.claude/skills/agy/scripts/check_agy_task.py` deve imprimir `ALL CHECKS PASS`. Ela testa a escolha de modelo, a detecção de cota esgotada, a recuperação e a junção das duas execuções.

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

## 5. pstack

[pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT, Lauren Tan / "poteto") é um conjunto de 59 skills: `poteto-mode` com 22 playbooks, 24 princípios, arena, swarm, interrogate, unslop e outras. Ele não tem hooks: nada roda sozinho.

### No Claude Code
- **Instalação** (o instalador faz): `claude plugin marketplace add cursor/plugins` e `claude plugin install pstack@cursor-plugins`.
- **Custo fixo:** cerca de 4,8k tokens por sessão, só a lista de nomes das skills (fica no cache depois da primeira mensagem). O conteúdo de cada skill só é carregado quando ela é usada (`claude plugin details pstack@cursor-plugins`).
- **Sempre ativo:** o `poteto-mode` tem `disable-model-invocation: true`, ou seja, só entra por slash command. O `~/.claude/CLAUDE.md` faz com que toda tarefa de engenharia não trivial siga o poteto-mode. Ele lê `skills/poteto-mode/SKILL.md` e `docs/harness/claude-code.md` da versão mais nova em `~/.claude/plugins/cache/cursor-plugins/pstack/`. Conversa simples não paga esse custo.
- **Modelos por papel:** `~/.claude/rules/pstack-models.md`, que o Claude Code carrega em toda sessão. Ele estende o formato do pstack com duas notações:
  - `agy A > B`: o papel roda pelo wrapper do agy, com B como segunda opção;
  - `(native: …)`: a ordem de fallback no Claude nativo.

  | papel do pstack | modelo |
  |---|---|
  | feature, refactoring, bug-fix, perf-issue, hillclimb, swarm workers | agy claude-opus-5-5-medium (nativo: opus medium > sonnet medium) |
  | judgment and prose | opus medium (nativo) |
  | review (extensão local) | agy gemini-4-neon-high (nativo: opus high) |
  | arena runners | agy claude-opus-5-5-medium ×2 |
  | arena cross-judge pool | agy gemini-4-neon-high |
  | interrogate reviewers | agy gemini-4-neon-high, opus medium |

- **Escalada:** uma decisão realmente difícil, ou uma execução em medium que falhou na checagem, sobe para `claude-opus-5-5-high` no agy. O `opus high` nativo só entra quando o agy acabou. Nada roda acima de high.

### No agy
- **Instalação:** o instalador copia o pstack instalado no Claude Code, ajusta o `poteto-agent` para `model: inherit` (o agy só aceita `inherit|flash|pro`), adiciona `docs/harness/antigravity.md` e roda `agy plugin install`.
- **Regra global** `~/.gemini/config/rules/pstack.md` (`trigger: model_decision`): o agy usa o poteto-mode em tarefas de engenharia. Quando o brief já traz `<operator_rules source="pstack worker.md">`, ele age como delegado.
- **Briefs do wrapper:** toda conversa nova começa com o `worker.md` do pstack, as regras de operador. Por exemplo: não fazer perguntas no meio da tarefa, PR no formato `type(scope): subject` e corpo com `Why / What changed / Scope / Tradeoffs / Blast Radius / Verification`.

---

## 6. Barra de status

```
session │  Claude         Opus 5.5 medium                ctx ◔  17%  168k/1M          ▄▆█▆▄
        │  agy ○          Claude Opus 5.5 (Medium) 3rd-party   ctx  15k   8 runs · 120k tok   ━━(●)━━
 limits │  Claude         5h ◔  38%  3h05m     wk ◕  75%  1d08h                   (buraco negro)
        │  agy Gemini     5h ◔  12%  2h39m     wk ◔   5%  6d00h
        │  agy Claude/GPT 5h ◔  10%  4h58m     wk ◔   5%  6d23h
```

- **session:** o modelo e o contexto da sessão atual. A linha `agy` só aparece se o agy rodou nesta sessão:
  - `○` parado, `●` rodando (`●2` com dois em paralelo), `✗` a última falhou;
  - o modelo, marcado como `native` (Gemini) ou `3rd-party` (Claude/GPT dentro do agy);
  - o tamanho do contexto da conversa do agy;
  - quantas execuções e quantos tokens nesta sessão.
- **limits:** donuts que enchem em 8 passos (verde abaixo de 50%, amarelo até 80%, vermelho acima), a porcentagem usada e o tempo até a cota renovar.

**De onde vêm os dados, sem chamadas extras de API e sem credenciais:**
- **Claude:** o campo `rate_limits` que o próprio Claude Code passa para a barra. Como cada terminal só se atualiza depois de uma resposta, todos gravam o que veem em `~/.claude/cache/claude-rate-limits.json`, e cada barra mostra a leitura mais recente. Regra de junção:
  - mesma janela (resets a até 1h um do outro na de 5h, 12h na semanal): fica o maior valor;
  - reset mais tarde: começou uma janela nova;
  - reset já passou: descarta.

  `Claude (25m)` indica há quanto tempo veio a última leitura.
- **agy:** o comando oficial `agy usage --json`, em segundo plano e com cache:
  - a cada 90s;
  - ou a cada 12s quando os arquivos de conversa do agy mudam, ou seja, quando há uso real em qualquer terminal.

  Só um processo consulta por vez, e o `agy usage` não gasta cota. Histórico em `~/.claude/cache/agy-usage-refresh.log`.
- **Execuções zumbis:** cada execução grava o número do processo (PID), e a barra confere se ele ainda existe. Uma execução interrompida não aparece mais como "rodando".

**O buraco negro:**
- é renderizado como um shader e codificado em caracteres "sextante" (2x3 pixels por célula, U+1FB00…, desenhados nativamente pelo WezTerm) com duas cores reais por célula, escolhidas pelo menor erro (a técnica do chafa);
- as camadas: estrelas, halo, o arco da parte de trás do disco curvado pela gravidade, o anel de fótons, a sombra mais escura que o fundo e o disco na frente, com o lado que se aproxima mais claro;
- a animação tem 30 quadros em ciclo de 60s, desenhados uma vez e guardados em `~/.claude/cache/blackhole-frames.json`;
- a cor esquenta do dourado para o vermelho conforme a janela de 5h do Claude enche;
- ele só aparece quando sobra espaço à direita; em terminal estreito, some.

**Custo:** ~120ms por atualização, a cada 2s (`refreshInterval: 2`). Quase tudo é o Python iniciando; o desenho custa ~3ms com cache.

**Personalizar** (em `statusline.py`):
- `TERM_BG`: a cor de fundo do terminal, para o brilho se dissolver sem borda;
- `CELL_ASPECT`: altura ÷ largura da célula da fonte (JetBrains Mono = 2,2);
- `art_w = min(room, 28)`: a largura do desenho;
- `REFRESH_EVERY` e `REFRESH_MIN_GAP`: o ritmo de consulta do agy.

No `settings.json`, `refreshInterval`: valores maiores deixam a animação mais lenta e mais leve.

---

## 7. Verificação depois de instalar

O `install.py` já roda estas checagens no final. Para rodar à mão:

```powershell
python -I -m py_compile $HOME/.claude/statusline.py
python -I $HOME/.claude/skills/agy/scripts/check_agy_task.py     # ALL CHECKS PASS
agy usage                                                         # cotas aparecem = login ok
agy plugin list                                                   # pstack (enabled)
claude plugin details pstack@cursor-plugins                       # 59 skills, 2 agents
```

Para testar o time de ponta a ponta, abra uma sessão nova do Claude Code e peça: "manda o agy criar um teste simples e o gemini revisar".

## 8. Solução de problemas

| sintoma | causa / correção |
|---|---|
| a barra não aparece | sessão aberta antes da instalação; `python` fora do PATH do Git Bash; rode `claude --debug` para ver o erro |
| os donuts aparecem como quadrados | o terminal não está com uma Nerd Font |
| o buraco negro fica oval ou com borda | `CELL_ASPECT` ou `TERM_BG` não batem com a fonte ou o tema |
| os números do Claude não aparecem | só existem em planos de assinatura, e só depois da primeira resposta da sessão |
| o agy diz `authentication required` | rode `agy` uma vez no modo interativo; nunca mexa em arquivos de credencial |
| `DENIED` no relatório | falta `--allow-cmd` (o prefixo precisa bater com a linha inteira do comando) |
| exit 3 / exit 4 | pools do agy esgotados: o orquestrador passa o trabalho para o Opus nativo |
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
- `agy-sessions/`, `agy-runs/` (logs brutos de cada execução).

Também ficam fora as memórias do Claude (`~/.claude/projects/...`), que são de cada máquina.
