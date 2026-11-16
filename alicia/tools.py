"""
Sistema de Ferramentas (Tools) da Alicia para Controle Real do Computador.

Permite que a Alicia execute ações reais no Arch Linux / Hyprland / Noctalia:
- Abrir aplicativos (zen-browser, firefox, kitty, dolphin, code, etc.), URLs e arquivos.
- Controlar janelas e workspaces no Hyprland, tirar prints, ler/copiar clipboard.
- Controlar volume, microfone, brilho, mídia, wallpaper, luz noturna e DND via Noctalia.
- Listar, buscar, ler, criar pastas/arquivos, mover/copiar e buscar texto em arquivos.
- Executar comandos de inspeção diretamente e pedir confirmação no pop-up para comandos
  que modificam o sistema ou apagam arquivos.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
import urllib.parse

from alicia.desktop import (
    get_audio_status,
    get_calendar_events_summary,
    get_hyprland_status,
    get_system_performance_status,
    get_weather_info,
)
from alicia.files import list_directory_summary, read_file_snippet, search_files_in_home

HOME_DIR = Path.home()

APP_ALIASES: dict[str, str] = {
    "navegador": "zen-browser",
    "browser": "zen-browser",
    "zen": "zen-browser",
    "zen-browser": "zen-browser",
    "firefox": "firefox",
    "terminal": "kitty",
    "kitty": "kitty",
    "alacritty": "alacritty",
    "arquivos": "dolphin",
    "gerenciador de arquivos": "dolphin",
    "file manager": "dolphin",
    "dolphin": "dolphin",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "btop": "kitty -e btop",
    "monitor": "kitty -e btop",
    "spotify": "spotify-launcher",
    "configuracoes": "noctalia msg settings-toggle",
    "configurações": "noctalia msg settings-toggle",
}

# Prefixos de comandos somente-leitura seguros para execução imediata sem pop-up
SAFE_SHELL_PREFIXES = (
    "ls", "pwd", "whoami", "id", "uname", "uptime", "date", "df", "free",
    "ps", "pgrep", "ss", "ip ", "nmcli", "pacman -Q", "pacman -Ss", "yay -Ss",
    "checkupdates", "cat ", "head ", "tail ", "wc ", "which ", "whereis ",
    "find ", "rg ", "grep ", "git status", "git log", "git branch", "git remote", "git config --get",
    "lsblk", "lscpu", "sensors", "hyprctl ", "noctalia msg ", "wpctl get-", "playerctl ",
    "systemctl status", "systemctl --user status", "du ",
    "curl -s https://api.github.com/", "curl -sL https://api.github.com/",
    "gh repo list", "gh repo view", "gh pr list", "gh pr view", "gh issue list",
    "gh issue view", "gh status", "gh auth status", "gh run list",
)

DANGEROUS_SHELL_TOKENS = (
    "&&", "||", ";", "|", ">", ">>", "$(", "`", "rm ", "mv ", "cp ",
    "sudo ", "chmod ", "chown ", "kill", "pkill", "dd ", "mkfs", "reboot", "shutdown",
)


def _expand_path(raw: str) -> Path:
    s = raw.strip().strip("'\"`")
    if s.startswith("~"):
        return Path(os.path.expanduser(s))
    p = Path(s)
    if p.is_absolute():
        return p
    return HOME_DIR / p


def _spawn_detached(cmd: str | list[str], shell: bool = False) -> None:
    subprocess.Popen(
        cmd,
        shell=shell,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _run_capture(args: list[str], timeout: float = 4.0) -> tuple[int, str]:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = (res.stdout or res.stderr or "").strip()
        if len(out) > 6000:
            out = out[:6000] + "\n... (saída truncada)"
        return res.returncode, out
    except Exception as exc:
        return 1, str(exc)


# ==============================================================================
# SCHEMA COMPACTO PARA FUNCTION CALLING (GROQ / OPENAI-COMPATIBLE)
# ==============================================================================

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "desktop_control",
            "description": (
                "Controla o PC (Arch/Hyprland/Noctalia): abrir app/site/arquivo, "
                "mudar workspace, focar/fechar/listar janelas, screenshot, clipboard, "
                "volume, brilho, mídia, wallpaper, luz noturna, DND, clima, agenda, desempenho."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "open_app",
                            "open_url",
                            "open_path",
                            "workspace",
                            "list_windows",
                            "focus_window",
                            "close_window",
                            "screenshot",
                            "clipboard_get",
                            "clipboard_set",
                            "volume_set",
                            "volume_mute",
                            "brightness_set",
                            "media",
                            "play_music",
                            "wallpaper_next",
                            "nightlight_toggle",
                            "dnd_toggle",
                            "get_status",
                        ],
                    },
                    "target": {
                        "type": "string",
                        "description": (
                            "Nome do app, URL, caminho, nº do workspace, título da janela, "
                            "texto p/ clipboard, valor 0-100, play-pause/next/previous, "
                            "nome da música/artista para play_music, "
                            "ou weather/calendar/audio/system/hyprland para get_status."
                        ),
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_manager",
            "description": (
                "Gerencia arquivos e pastas em /home/martelli: listar, ler, buscar por nome, "
                "buscar texto dentro, criar pasta, criar/salvar arquivo, mover/renomear, apagar (com confirmação)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": [
                            "list",
                            "read",
                            "search",
                            "grep",
                            "mkdir",
                            "write",
                            "move",
                            "delete",
                        ],
                    },
                    "path": {"type": "string", "description": "Caminho do arquivo/pasta ou termo de busca."},
                    "dest_or_content": {
                        "type": "string",
                        "description": "Conteúdo do arquivo (write), destino (move) ou padrão de texto (grep).",
                    },
                },
                "required": ["op", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": (
                "Executa comando bash no Arch Linux. Comandos de leitura (df, free, ls, ps, pacman -Qs, "
                "ip, git status, gh repo list, gh pr list, gh issue list, gh status) rodam na hora; "
                "comandos que alteram o sistema pedem confirmação ao usuário."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Comando bash a executar."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "knowledge_graph",
            "description": (
                "Gerencia o Grafo de Conhecimento pessoal da Alicia sobre o usuário e o ambiente. "
                "IMPORTANTE PARA A ONTOLOGIA: Cada entidade deve ser um nó independente e relacionar-se de forma encadeada. "
                "Por exemplo, se a namorada do Léo é Natalia e o apelido dela é Nat, adicione fatos encadeados: "
                "1. source='Léo', relation='namorada', target='Natalia', category='person' "
                "2. source='Natalia', relation='apelido', target='Nat', category='person' "
                "NUNCA crie relações achatadas ou redundantes no Léo como 'Léo -> namorada_apelido -> Nat' "
                "e nunca use artigos no nome dos nós (use 'Nat', nunca 'A Nat')."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": ["add_fact", "query_entity", "list_all", "delete_fact", "delete_node"],
                        "description": "Operação no grafo de conhecimento.",
                    },
                    "source": {"type": "string", "description": "Entidade de origem (ex: 'Léo', 'Natalia', 'Arch Linux')."},
                    "relation": {"type": "string", "description": "Relação semântica (ex: 'namorada', 'apelido', 'mora_em', 'estuda', 'gosta_de', 'usa', 'criador_de')."},
                    "target": {"type": "string", "description": "Entidade de destino (ex: 'Natalia', 'Nat', 'Presidente Epitácio', 'Python')."},
                    "category": {"type": "string", "description": "Categoria: person, place, tech, preference, activity, project, concept."},
                },
                "required": ["op"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "agenda_tasks",
            "description": (
                "Gerencia a Agenda do Léo (eventos do Google Calendar + tarefas e lembretes locais da Alicia). "
                "Permite criar uma tarefa/lembrete (add_task), listar compromissos e tarefas (list), "
                "concluir uma tarefa (complete_task) ou excluir (delete_task)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": ["add_task", "list", "complete_task", "delete_task"],
                        "description": "Operação na agenda.",
                    },
                    "text": {
                        "type": "string",
                        "description": "Texto natural ou título da tarefa (ex: 'estudar sistemas distribuídos amanhã 14h' ou 'comprar café').",
                    },
                },
                "required": ["op"],
            },
        },
    },
]


# ==============================================================================
# EXECUTORES DAS FERRAMENTAS
# ==============================================================================

def _exec_desktop_control(args: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    action = (args.get("action") or "").strip()
    target = (args.get("target") or "").strip()

    if action == "open_app":
        key = target.lower()
        cmd = APP_ALIASES.get(key, target)
        if not cmd:
            return "Nenhum aplicativo especificado.", None
        if cmd.startswith("noctalia "):
            _spawn_detached(cmd.split())
            return f"Comando Noctalia executado: {cmd}.", None
        binary = cmd.split()[0]
        if shutil.which(binary):
            _spawn_detached(cmd, shell=(" " in cmd))
            return f"Aplicativo '{binary}' aberto.", None
        # Tenta via gtk-launch caso seja um .desktop
        if shutil.which("gtk-launch"):
            _spawn_detached(["gtk-launch", binary])
            return f"Tentativa de abrir '{binary}' via launcher.", None
        return f"Aplicativo '{target}' não encontrado no PATH.", None

    if action == "open_url":
        url = target
        if not url:
            return "URL vazia.", None
        if not re.match(r"^https?://", url, re.IGNORECASE):
            if "." in url and " " not in url:
                url = "https://" + url
            else:
                url = "https://www.google.com/search?q=" + urllib.parse.quote(url)
        _spawn_detached(["xdg-open", url])
        return f"URL aberta no navegador: {url}", None

    if action == "open_path":
        p = _expand_path(target)
        if not p.exists():
            return f"Caminho não encontrado: {p}", None
        _spawn_detached(["xdg-open", str(p)])
        return f"Aberto: {p}", None

    if action == "workspace":
        if target in ("next", "prev", "previous", "anterior", "proximo", "próximo"):
            direction = "prev" if target in ("prev", "previous", "anterior") else "next"
            _run_capture(["noctalia", "msg", "workspace-switch", direction])
            return f"Workspace alterado ({direction}).", None
        m = re.search(r"\d+", target)
        if m:
            ws_num = m.group(0)
            code, out = _run_capture(["hyprctl", "dispatch", "workspace", ws_num])
            if code != 0:
                _run_capture(["hyprctl", "eval", f"hl.dispatch(hl.dsp.workspace.num({ws_num}))"])
            return f"Mudei para o workspace {ws_num}.", None
        return "Informe o número do workspace ou 'next'/'prev'.", None

    if action == "list_windows":
        code, raw = _run_capture(["hyprctl", "clients", "-j"])
        if code != 0 or not raw:
            return "Não consegui listar as janelas.", None
        try:
            clients = json.loads(raw)
            lines = [
                f"- ws {c.get('workspace', {}).get('id')}: {c.get('class')} — {c.get('title')}"
                for c in clients[:15]
            ]
            return "Janelas abertas:\n" + "\n".join(lines) if lines else "Nenhuma janela aberta.", None
        except Exception:
            return "Erro ao ler janelas do Hyprland.", None

    if action == "focus_window":
        code, raw = _run_capture(["hyprctl", "clients", "-j"])
        if code == 0 and raw:
            try:
                clients = json.loads(raw)
                t_low = target.lower()
                for c in clients:
                    if t_low in (c.get("title") or "").lower() or t_low in (c.get("class") or "").lower():
                        addr = c.get("address")
                        c_code, _ = _run_capture(["hyprctl", "dispatch", "focuswindow", f"address:{addr}"])
                        if c_code != 0:
                            _run_capture(["hyprctl", "eval", f"hl.dispatch(hl.dsp.window.focus('address:{addr}'))"])
                        return f"Janela '{c.get('title')}' focada.", None
            except Exception:
                pass
        return f"Nenhuma janela encontrada para '{target}'.", None

    if action == "close_window":
        if not target:
            _run_capture(["hyprctl", "dispatch", "killactive"])
            return "Janela ativa fechada.", None
        code, raw = _run_capture(["hyprctl", "clients", "-j"])
        if code == 0 and raw:
            try:
                clients = json.loads(raw)
                t_low = target.lower()
                for c in clients:
                    if t_low in (c.get("title") or "").lower() or t_low in (c.get("class") or "").lower():
                        addr = c.get("address")
                        _run_capture(["hyprctl", "dispatch", "closewindow", f"address:{addr}"])
                        return f"Janela '{c.get('title')}' fechada.", None
            except Exception:
                pass
        return f"Janela '{target}' não encontrada.", None

    if action == "screenshot":
        mode = "screenshot-region" if "reg" in target.lower() or "area" in target.lower() else "screenshot-fullscreen"
        _spawn_detached(["noctalia", "msg", mode])
        return f"Captura de tela iniciada ({mode}).", None

    if action == "clipboard_get":
        _, txt = _run_capture(["noctalia", "msg", "clipboard-text"])
        if not txt and shutil.which("wl-paste"):
            _, txt = _run_capture(["wl-paste", "--no-newline"])
        return f"Clipboard atual: {txt[:500]}" if txt else "Clipboard vazio.", None

    if action == "clipboard_set":
        _run_capture(["noctalia", "msg", "clipboard-copy", target])
        return f"Texto copiado para o clipboard ({len(target)} caracteres).", None

    if action == "volume_set":
        m = re.search(r"\d+", target)
        val = max(0, min(100, int(m.group(0)))) if m else 50
        _run_capture(["noctalia", "msg", "volume-set", str(val)])
        return f"Volume ajustado para {val}%.", None

    if action == "volume_mute":
        _run_capture(["noctalia", "msg", "volume-mute"])
        return f"Mute alternado. {get_audio_status()}", None

    if action == "brightness_set":
        m = re.search(r"\d+", target)
        val = max(5, min(100, int(m.group(0)))) if m else 50
        _run_capture(["noctalia", "msg", "brightness-set", str(val)])
        return f"Brilho ajustado para {val}%.", None

    if action == "play_music":
        from alicia.services.media import MediaService

        _, msg = MediaService().play_spotify_query(target)
        return msg, None

    if action == "media":
        sub = target.strip().lower()
        if sub in ("next", "proxima", "próxima", "prox", "skip"):
            _run_capture(["playerctl", "next"])
            return "Mídia: próxima faixa.", None
        if sub in ("previous", "prev", "anterior", "volta"):
            _run_capture(["playerctl", "previous"])
            return "Mídia: faixa anterior.", None
        if sub in ("", "play", "pause", "play-pause", "toggle", "pausa", "continua"):
            _run_capture(["playerctl", "play-pause"])
            return "Mídia: reprodução/pausa alternada.", None
        from alicia.services.media import MediaService

        _, msg = MediaService().play_spotify_query(target)
        return msg, None

    if action == "wallpaper_next":
        _run_capture(["noctalia", "msg", "wallpaper-next"])
        return "Papel de parede trocado para o próximo.", None

    if action == "nightlight_toggle":
        _run_capture(["noctalia", "msg", "nightlight-force-toggle"])
        return "Luz noturna alternada.", None

    if action == "dnd_toggle":
        _run_capture(["noctalia", "msg", "notification-dnd-toggle"])
        return "Modo Não Perturbe alternado.", None

    if action == "get_status":
        t = target.lower()
        if "weather" in t or "clima" in t:
            return get_weather_info(target), None
        if "calendar" in t or "agenda" in t:
            return get_calendar_events_summary(), None
        if "audio" in t or "som" in t:
            return get_audio_status(), None
        if "hypr" in t:
            return get_hyprland_status(), None
        return get_system_performance_status(), None

    return f"Ação desconhecida: {action}", None


def _exec_file_manager(args: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    op = (args.get("op") or "").strip()
    raw_path = (args.get("path") or "").strip()
    extra = args.get("dest_or_content") or ""

    if op == "list":
        p = _expand_path(raw_path or "~")
        if not p.exists():
            return f"Pasta não encontrada: {p}", None
        return list_directory_summary(p, max_items=35), None

    if op == "read":
        p = _expand_path(raw_path)
        if not p.exists() or not p.is_file():
            return f"Arquivo não encontrado: {p}", None
        return read_file_snippet(p, max_chars=2500), None

    if op == "search":
        found = search_files_in_home(raw_path, max_results=12)
        if not found:
            return f"Nenhum arquivo/pasta encontrado com '{raw_path}'.", None
        return "Encontrados:\n" + "\n".join(f"- {f}" for f in found), None

    if op == "grep":
        base = _expand_path(raw_path or "~")
        if not extra:
            return "Informe o texto a procurar em dest_or_content.", None
        cmd = ["rg", "-n", "--max-count", "15", extra, str(base)] if shutil.which("rg") else ["grep", "-rn", "-m", "15", extra, str(base)]
        _, out = _run_capture(cmd, timeout=5.0)
        return out or f"Nenhuma ocorrência de '{extra}' em {base}.", None

    if op == "mkdir":
        p = _expand_path(raw_path)
        p.mkdir(parents=True, exist_ok=True)
        return f"Pasta criada: {p}", None

    if op == "write":
        p = _expand_path(raw_path)
        # Se o arquivo já existe, pede confirmação no pop-up para não sobrescrever sem querer
        if p.exists():
            pending = {
                "source": "Alicia",
                "title": f"Sobrescrever: {p.name}",
                "description": f"Caminho: {p}\nNovo conteúdo ({len(extra)} chars)",
                "action_type": "write_file",
                "target_path": str(p),
                "content": extra,
            }
            return f"Aguardando confirmação no pop-up para sobrescrever {p}.", pending
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(extra, encoding="utf-8")
        return f"Arquivo criado em {p}.", None

    if op == "move":
        src = _expand_path(raw_path)
        dst = _expand_path(extra)
        if not src.exists():
            return f"Origem não encontrada: {src}", None
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return f"Movido de {src} para {dst}.", None

    if op == "delete":
        p = _expand_path(raw_path)
        if not p.exists():
            return f"Caminho não encontrado: {p}", None
        pending = {
            "source": "Alicia",
            "title": f"Apagar: {p.name}",
            "description": f"Confirmar exclusão permanente de:\n{p}",
            "action_type": "delete_path",
            "target_path": str(p),
        }
        return f"Aguardando sua confirmação no pop-up para apagar {p}.", pending

    return f"Operação inválida: {op}", None


def _is_safe_readonly_shell(cmd: str) -> bool:
    stripped = cmd.strip()
    if any(tok in stripped for tok in DANGEROUS_SHELL_TOKENS):
        return False
    return any(stripped.startswith(pref) for pref in SAFE_SHELL_PREFIXES)


def _exec_run_shell(args: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    cmd = (args.get("command") or "").strip()
    if not cmd:
        return "Comando vazio.", None

    if _is_safe_readonly_shell(cmd):
        code, out = _run_capture(["bash", "-lc", cmd], timeout=6.0)
        return f"Saída (exit {code}):\n{out or '(sem saída)'}", None

    pending = {
        "source": "Alicia",
        "title": "Executar comando",
        "description": cmd[:110],
        "action_type": "run_command",
        "command": cmd,
    }
    return f"Comando '{cmd}' enviado para sua confirmação no pop-up.", pending


def _exec_knowledge_graph(args: dict[str, Any], graph: Any = None) -> tuple[str, dict[str, Any] | None]:
    if graph is not None:
        kg = graph
    else:
        from alicia.graph import KnowledgeGraph
        kg = KnowledgeGraph()
    op = (args.get("op") or "").strip()

    if op == "add_fact":
        src = (args.get("source") or "Léo").strip()
        rel = (args.get("relation") or "conhece").strip()
        tgt = (args.get("target") or "").strip()
        cat = (args.get("category") or "concept").strip()
        if not tgt:
            return "Fato precisa de uma entidade destino (target).", None
        edge = kg.add_relation(src, rel, tgt, target_category=cat)
        kg.save()
        return f"Fato gravado no Grafo de Conhecimento: ({edge.source}) --[{edge.relation}]--> ({edge.target}).", None

    if op == "delete_fact":
        src = (args.get("source") or "").strip()
        rel = (args.get("relation") or "").strip()
        tgt = (args.get("target") or "").strip()
        if not src or not tgt or not rel:
            return "Para deletar um fato, especifique source, relation e target.", None
        removed = kg.remove_relation(src, rel, tgt)
        if removed:
            return f"Fato removido do Grafo: ({src}) --[{rel}]--> ({tgt}).", None
        return f"Fato não encontrado no Grafo: ({src}) --[{rel}]--> ({tgt}).", None

    if op == "delete_node":
        target = (args.get("target") or args.get("source") or "").strip()
        if not target:
            return "Especifique o nó a ser removido.", None
        removed = kg.remove_node(target)
        if removed:
            return f"Nó '{target}' e suas relações foram removidos do Grafo.", None
        return f"Nó '{target}' não foi encontrado no Grafo.", None

    if op == "query_entity":
        src = (args.get("source") or args.get("target") or "Léo").strip()
        facts = kg.get_related(src, depth=2)
        if not facts:
            return f"Nenhum fato encontrado no grafo relacionado a '{src}'.", None
        return f"Fatos conectados a '{src}':\n" + "\n".join(f"- {f}" for f in facts[:10]), None

    if op == "list_all":
        lines = [f"- {e.source} --[{e.relation}]--> {e.target}" for e in kg.edges[:18]]
        total_nodes = len(kg.nodes)
        total_edges = len(kg.edges)
        return f"Grafo de Conhecimento ({total_nodes} nós, {total_edges} conexões):\n" + "\n".join(lines), None

    return f"Operação desconhecida no grafo: {op}", None


def _exec_agenda_tasks(args: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    from alicia.services.agenda import AgendaService

    ag = AgendaService()
    op = (args.get("op") or "list").strip()
    text = (args.get("text") or "").strip()

    if op == "add_task":
        if not text:
            return "Informe a descrição da tarefa ou lembrete.", None
        task = ag.add_from_text(text)
        when = f" para {task.due_date}" if task.due_date else ""
        if task.due_time:
            when += f" às {task.due_time}"
        return f"Tarefa adicionada na Agenda: '{task.title}'{when}.", None

    if op == "complete_task":
        t = ag.find_task(text)
        if not t:
            return f"Tarefa '{text}' não encontrada.", None
        t.done = True
        ag.save()
        return f"Tarefa '{t.title}' marcada como concluída.", None

    if op == "delete_task":
        t = ag.find_task(text)
        if not t:
            return f"Tarefa '{text}' não encontrada.", None
        ag.delete_task(t.id)
        return f"Tarefa '{t.title}' removida.", None

    return ag.summary_for_llm(days=7), None


def execute_tool_call(
    name: str,
    raw_args: str | dict[str, Any],
    graph: Any = None,
) -> tuple[str, dict[str, Any] | None]:
    """Executa uma chamada de ferramenta do modelo e retorna (texto_resultado, pending_action)."""
    if isinstance(raw_args, str):
        try:
            args = json.loads(raw_args) if raw_args.strip() else {}
        except Exception:
            args = {}
    else:
        args = raw_args or {}

    try:
        if name == "desktop_control":
            return _exec_desktop_control(args)
        if name == "file_manager":
            return _exec_file_manager(args)
        if name == "run_shell":
            return _exec_run_shell(args)
        if name == "knowledge_graph":
            return _exec_knowledge_graph(args, graph=graph)
        if name == "agenda_tasks":
            return _exec_agenda_tasks(args)
        return f"Ferramenta desconhecida: {name}", None
    except Exception as exc:
        return f"Erro ao executar {name}: {exc}", None
