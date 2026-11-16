"""
Ponte de Integração com Plataformas de Agentes (Antigravity, Claude Code, etc.).

1. Monitora em tempo real os logs de sessão do Antigravity (`transcript.jsonl`)
   para detectar perguntas (`ask_question`) ou ações que aguardam confirmação.
2. Expõe um endpoint local leve (`http://127.0.0.1:18991/notify`) para que
   qualquer agente externo (Claude Code hooks, scripts, etc.) possa disparar
   um pop-up de ação na Cleo minimizada.
3. Permite executar ações confirmadas (como criar arquivos da Cleo ou focar
   a janela do agente no Hyprland).
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable


class AgentBridge:
    """Monitora plataformas de agentes e gerencia confirmações de ações na Cleo."""

    PORT = 18991

    def __init__(self, on_action_event: Callable[[dict[str, Any]], None]) -> None:
        self.on_action_event = on_action_event
        self._running = True
        self._antigravity_dir = Path.home() / ".gemini" / "antigravity" / "brain"
        self._seen_steps: dict[str, int] = {}

        # Inicializa a leitura dos transcripts atuais para não alertar eventos antigos do passado
        self._prime_existing_transcripts()

        threading.Thread(target=self._watch_antigravity_loop, daemon=True).start()
        threading.Thread(target=self._run_http_server, daemon=True).start()

    def _prime_existing_transcripts(self) -> None:
        if not self._antigravity_dir.exists():
            return
        for p in self._antigravity_dir.glob("*/.system_generated/logs/transcript.jsonl"):
            try:
                lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
                self._seen_steps[str(p)] = len(lines)
            except Exception:
                pass

    def _watch_antigravity_loop(self) -> None:
        while self._running:
            try:
                if self._antigravity_dir.exists():
                    for p in self._antigravity_dir.glob("*/.system_generated/logs/transcript.jsonl"):
                        key = str(p)
                        try:
                            stat = p.stat()
                            # Ignora conversas inativas há mais de 10 minutos
                            if (time.time() - stat.st_mtime) > 600:
                                continue
                            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
                        except Exception:
                            continue

                        prev_count = self._seen_steps.get(key, len(lines))
                        if len(lines) > prev_count:
                            new_lines = lines[prev_count:]
                            self._seen_steps[key] = len(lines)
                            for line in new_lines:
                                self._inspect_antigravity_step(line)
                        else:
                            self._seen_steps[key] = len(lines)
            except Exception:
                pass
            time.sleep(1.2)

    def _inspect_antigravity_step(self, raw_line: str) -> None:
        try:
            step = json.loads(raw_line)
        except Exception:
            return

        if step.get("type") != "PLANNER_RESPONSE":
            return

        tool_calls = step.get("tool_calls") or []
        for tc in tool_calls:
            name = tc.get("name", "")
            args = tc.get("arguments") or tc.get("args") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}

            if "ask_question" in name:
                questions = args.get("questions", [])
                q_text = questions[0].get("question", "Pergunta aguardando resposta") if questions else "Confirmação solicitada"
                self.on_action_event(
                    {
                        "source": "Antigravity",
                        "title": "Aguardando sua escolha",
                        "description": q_text[:90],
                        "action_type": "focus_window",
                        "window_match": "Antigravity",
                    }
                )
            elif "write_file" in name and isinstance(args, dict) and args.get("ArtifactMetadata", {}).get("RequestFeedback"):
                summary = args.get("ArtifactMetadata", {}).get("Summary", "Plano aguardando revisão")
                self.on_action_event(
                    {
                        "source": "Antigravity",
                        "title": "Plano pronto p/ aprovar",
                        "description": summary[:90],
                        "action_type": "focus_window",
                        "window_match": "Antigravity",
                    }
                )
            elif "run_command" in name and isinstance(args, dict):
                cmd_str = args.get("CommandLine") or args.get("toolSummary") or "Comando no terminal"
                # Aguarda 1.2s: se o comando estiver aguardando aprovação do usuário no Antigravity, dispara o pop-up
                threading.Thread(
                    target=self._alert_if_command_waiting,
                    args=(cmd_str,),
                    daemon=True,
                ).start()

    def _alert_if_command_waiting(self, cmd_str: str) -> None:
        time.sleep(1.2)
        try:
            for p in self._antigravity_dir.glob("*/.system_generated/logs/transcript.jsonl"):
                if (time.time() - p.stat().st_mtime) > 30:
                    continue
                lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
                if not lines:
                    continue
                last = json.loads(lines[-1])
                if last.get("type") == "PLANNER_RESPONSE":
                    self.on_action_event(
                        {
                            "source": "Antigravity",
                            "title": "Comando aguarda permissão",
                            "description": str(cmd_str)[:90],
                            "action_type": "focus_window",
                            "window_match": "Antigravity",
                        }
                    )
                    return
        except Exception:
            pass

    def _run_http_server(self) -> None:
        bridge = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                    data = json.loads(body)
                    event = {
                        "source": data.get("source", "Agent"),
                        "title": data.get("title", "Confirmação de ação"),
                        "description": data.get("description", "Uma ação aguarda sua atenção."),
                        "action_type": data.get("action_type", "focus_window"),
                        "window_match": data.get("window_match", data.get("source", "")),
                        "command": data.get("command"),
                    }
                    bridge.on_action_event(event)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"ok": true}')
                except Exception as exc:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(str(exc).encode("utf-8"))

            def log_message(self, format: str, *args: Any) -> None:
                pass

        try:
            server = HTTPServer(("127.0.0.1", self.PORT), _Handler)
            server.serve_forever()
        except Exception:
            pass

    @staticmethod
    def execute_confirmed_action(action: dict[str, Any]) -> str:
        """Executa a ação quando o usuário clica em Confirmar / Abrir no pop-up da Cleo."""
        act_type = action.get("action_type", "")

        if act_type == "write_file":
            target = Path(action["target_path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(action.get("content", ""), encoding="utf-8")
            return f"Arquivo salvo em {target}"

        if act_type == "delete_path":
            import shutil
            target = Path(action["target_path"])
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
            return f"Removido: {target}"

        if act_type == "run_command" and action.get("command"):
            cmd = str(action["command"]).strip()
            try:
                res = subprocess.run(
                    ["bash", "-lc", cmd],
                    capture_output=True,
                    text=True,
                    timeout=10.0,
                    stdin=subprocess.DEVNULL,
                )
                out = (res.stdout or res.stderr or "").strip()
                if len(out) > 1200:
                    out = out[:1200] + "…"
                if res.returncode == 0:
                    return f"Comando executado ({cmd}):\n{out}" if out else f"Comando executado com sucesso: {cmd}"
                return f"Erro ao executar '{cmd}' (exit {res.returncode}):\n{out or 'sem saída'}"
            except subprocess.TimeoutExpired:
                return f"Comando '{cmd}' iniciou em segundo plano (timeout de 10s atingido)."
            except Exception as exc:
                return f"Erro ao executar '{cmd}': {exc}"

        if act_type == "focus_window":
            match_str = (action.get("window_match") or "Antigravity").lower()
            try:
                out = subprocess.check_output(["hyprctl", "clients", "-j"], text=True, timeout=2)
                clients = json.loads(out)
                for c in clients:
                    title = (c.get("title") or "").lower()
                    cls = (c.get("class") or "").lower()
                    if match_str in title or match_str in cls:
                        addr = c.get("address")
                        subprocess.run(
                            ["hyprctl", "dispatch", "focuswindow", f"address:{addr}"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        return f"Janela '{c.get('title')}' focada."
            except Exception:
                pass
            return "Alerta visualizado."

        return "Ação confirmada."
