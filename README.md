<div align="center">
  <img src="data/alicia-icon.png" alt="Alicia" width="96" />
  <h1>Alicia</h1>
  <p>
    <strong>Assistente de IA local para Wayland/Hyprland com rede neural própria, memória em grafo e integração nativa ao desktop.</strong>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/GTK-3.0%20%2B%20Layer--Shell-4A86CF?style=flat-square&logo=gtk&logoColor=white" alt="GTK 3" />
    <img src="https://img.shields.io/badge/Wayland-Hyprland-00ADD8?style=flat-square&logo=linux&logoColor=white" alt="Hyprland" />
    <img src="https://img.shields.io/badge/Neural%20Net-156%20Neur%C3%B4nios%20(NumPy)-013243?style=flat-square&logo=numpy&logoColor=white" alt="NumPy" />
  </p>
</div>

---

**Alicia** é uma assistente pessoal construída em Python + GTK 3 (`wlr-layer-shell`) para **Arch Linux / Hyprland** (integrada ao ecossistema **Noctalia**). Ela vive como uma pílula discreta no canto superior esquerdo da tela e se expande em um painel horizontal completo com personagem animada em Cairo, cérebro neural próprio treinado por reforço e ferramentas reais de controle do sistema.

---

## Principais Recursos

### 1. Cérebro Neural Artificial (156 neurônios em NumPy)
Diferente de wrappers simples de chat, a Alicia possui uma **MLP própria** (`48 entradas → 64 ocultos → 32 ocultos → 12 saídas`) em [`alicia/brain.py`](alicia/brain.py) que lê o contexto da mensagem (tema, tom, urgência, horário, profundidade da conversa e estado interno) e escolhe **como** responder em 4 cabeças independentes:
- **Estilo:** empática, direta, criativa ou técnica
- **Tamanho:** curta, média ou detalhada
- **Tom:** sério, leve ou bem-humorado
- **Iniciativa:** apenas responde ou sugere o próximo passo

A rede ajusta seus pesos sinápticos em tempo real via **Policy Gradient (REINFORCE)** com modulação por dopamina a partir dos seus estímulos: **cuddle (`+1.0`)** ou **bonk (`-1.0`)**.

### 2. Memória Episódica & Grafo de Conhecimento
- **Grafo de Conhecimento Pessoal** ([`alicia/graph.py`](alicia/graph.py)): extrai e armazena fatos, pessoas, lugares, projetos e preferências no formato `(Origem) --[relação]--> (Destino)`, com busca por vizinhança (1-hop / 2-hop) e visualização interativa em forças 2D renderizada em Cairo.
- **Memória Episódica** ([`alicia/services/episodic.py`](alicia/services/episodic.py)): guarda resumos de conversas passadas e recupera episódios relevantes por similaridade lexical e recência.

### 3. Interface Layer-Shell & Personagem Animada
- **3 estados na mesma janela** ([`alicia/ui/overlay_bar.py`](alicia/ui/overlay_bar.py)):
  1. **Pílula recolhida** (`78×26px`) sempre acessível no topo esquerdo.
  2. **Pop-up compacto** (`285×98px`) para confirmação de ações e alertas rápidos.
  3. **Painel expandido** (`1354×520px`) com barra lateral retrátil e barra de chat fixa.
- **Personagem em Cairo** ([`alicia/ui/character.py`](alicia/ui/character.py)): avatar "marshmallow" com física de molas, respiração, piscar, expressões dinâmicas, partículas e barra de dopamina.
- **Personalização** ([`alicia/ui/customization.py`](alicia/ui/customization.py)): troca de fantasias/moletons, cores do corpo, selo de status e acessórios (óculos, blush, brilhos).
- **11 páginas integradas:** *Início, Conversa, Agenda, Música, Notas, Memória, Mente, Clima, Meu PC, Personalizar* e *Ajustes*.

### 4. Controle Real do Desktop & Ferramentas
- **Sistema e Hyprland** ([`alicia/tools.py`](alicia/tools.py)): abre aplicativos (`zen-browser`, `firefox`, `kitty`, `dolphin`, `code`, `spotify`, etc.), gerencia janelas/workspaces, lê/copia clipboard e ajusta volume, brilho, wallpaper, luz noturna e DND via Noctalia.
- **Arquivos e Shell** ([`alicia/files.py`](alicia/files.py)): lista, busca, lê arquivos (incluindo extração de texto de PDF/DOCX) e executa comandos — comandos de leitura rodam direto, enquanto ações que modificam o sistema pedem confirmação em pop-up.
- **Visão de Tela** ([`alicia/services/vision.py`](alicia/services/vision.py)): captura a tela no Wayland com `grim` e analisa erros, código ou conteúdo visual via Gemini.
- **Música (MPRIS)** ([`alicia/services/media.py`](alicia/services/media.py)): exibe capa, faixa atual e controles de reprodução via `playerctl` (com mini player na sidebar).
- **Agenda & Tarefas** ([`alicia/services/agenda.py`](alicia/services/agenda.py)): sincroniza eventos do Google Calendar (via credencial somente leitura do Noctalia) com tarefas e lembretes locais.
- **Notas Markdown** ([`alicia/services/notes.py`](alicia/services/notes.py)): "Second Brain" em `~/Documentos/AliciaNotas/` com suporte a `#tags` e `[[links]]`.
- **Clima** ([`alicia/weather.py`](alicia/weather.py)): previsão do tempo autônoma via Open-Meteo (sem necessidade de token) com geolocalização por IP e cache local.

### 5. Multi-Provedor de LLM & Ponte de Agentes
- **Provedores suportados** ([`alicia/llm.py`](alicia/llm.py)):
  - **Modo Gratuito (padrão):** **Groq** (`qwen/qwen3.8-27b` com fallback para `openai/gpt-oss-120b`) + fallback **LLM7**.
  - **Google Gemini:** `gemini-3.5-flash-lite` / `gemini-flash-lite-latest`.
  - **NVIDIA NIM:** `nemotron-3.5-lightning-30b-a3b`, `gemma-4-31b-it` e `nemotron-3.5-super-vl-120b-a12b`.
- **Ponte de Agentes** ([`alicia/agent_bridge.py`](alicia/agent_bridge.py)): monitora sessões do Antigravity e expõe um endpoint local (`http://127.0.0.1:18991/notify`) para que agentes externos (como hooks do Claude Code) enviem notificações e pedidos de confirmação para a Alicia.

---

## Estrutura do Projeto

```text
Alicia/
├── main.py                  # Ponto de entrada (GDK_BACKEND=wayland + GtkLayerShell)
├── .env.example             # Modelo de variáveis de ambiente para chaves de API
├── data/
│   └── alicia-icon.png      # Ícone da aplicação (dados pessoais ficam fora do git)
└── alicia/
    ├── brain.py             # Rede neural (156 neurônios, REINFORCE, dopamina)
    ├── graph.py             # Grafo de conhecimento pessoal + layout 2D
    ├── llm.py               # Conector multi-provedor (Groq, LLM7, Gemini, NVIDIA)
    ├── tools.py             # Ferramentas de controle do PC, Hyprland e shell
    ├── desktop.py           # Leitura de estado do desktop, áudio, sistema e Hyprland
    ├── files.py             # Navegação, busca e leitura de arquivos (texto, PDF, DOCX)
    ├── weather.py           # Serviço de clima via Open-Meteo
    ├── agent_bridge.py      # Monitor de agentes + servidor HTTP local (:18991)
    ├── services/            # Agenda, briefing, memória episódica, mídia, notas, rotina, visão
    └── ui/                  # Overlay Layer-Shell, sidebar, personagem Cairo e páginas
```

---

## Instalação e Uso

### Pré-requisitos (Arch Linux / Wayland)
A interface depende de GTK 3 com suporte a `wlr-layer-shell` e ferramentas de desktop Wayland:

```bash
sudo pacman -S python python-gobject python-cairo python-numpy gtk3 gtk-layer-shell playerctl grim
```

*(Caso utilize ambiente virtual Python com pacotes do sistema, crie o `.venv` com `--system-site-packages` para acessar `gi` / `cairo` nativamente.)*

### 1. Clonar o repositório
```bash
git clone https://github.com/martellileo/Alicia.git
cd Alicia
```

### 2. Configurar as chaves de API
Copie o arquivo de exemplo e preencha ao menos uma chave de API (ex.: `GROQ_API_KEY`, `GEMINI_API_KEY`, `NVIDIA_API_KEY` ou `LLM7_API_KEY`):

```bash
cp .env.example .env
```

```env
GROQ_API_KEY="sua-chave-aqui"
GROQ_MODEL="qwen/qwen3.8-27b"
LLM7_API_KEY=""
LLM7_MODEL="default"
GEMINI_API_KEY=""
GEMINI_MODEL="auto"
NVIDIA_API_KEY=""
NVIDIA_MODEL="auto"
```

### 3. Executar
```bash
python main.py
```

---

## Privacidade e Dados Locais

O `.gitignore` já impede o envio acidental de informações sensíveis para o repositório público:
- `.env` e `data/llm_settings.json` (chaves de API e preferências de modelo)
- `data/*.json`, `data/*.npz`, `data/*.log` (histórico de chat, memórias episódicas, grafo pessoal, pesos treinados da rede neural e tarefas)
- `data/art_cache/` e `data/backup/`
