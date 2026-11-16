"""
Conector do Cérebro Neural da Alicia com a API Gratuita do Groq (principal) + LLM7 (fallback).

- Zero consumo de RAM/CPU para inferência de linguagem no notebook.
- Lê `GROQ_API_KEY` e `LLM7_API_KEY` do arquivo `.env` na raiz do projeto.
- Usa no Groq o `qwen/qwen3.8-27b` (~0.25s de resposta), com fallback automático para
  `openai/gpt-oss-120b` (Groq) e depois `LLM7` (100.000 tokens/dia).
- Modula o System Prompt e a Temperatura de acordo com os 40 neurônios artificiais
  da Alicia e o histórico de estímulos (cuddle = +1, bonk = -1).
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any
import urllib.request

from alicia.desktop import build_desktop_context_for_query
from alicia.files import build_file_context_for_query
from alicia.graph import KnowledgeGraph
from alicia.services.episodic import EpisodicMemory
from alicia.tools import TOOL_DEFINITIONS, execute_tool_call

if TYPE_CHECKING:
    from alicia.brain import ArtificialBrain


class OllamaBrainConnector:
    """Conecta a rede neural da Alicia ao Gemini ou ao modo Gratuito (Groq + fallback LLM7)."""

    GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    DEFAULT_GEMINI_MODEL = "auto"
    FALLBACK_GEMINI_MODEL = "gemini-flash-lite-latest"
    GEMINI_TIER_MODELS = {
        "lite": "gemini-3.5-flash-lite",
        "flash": "gemini-3.5-flash-lite",
        "pro": "gemini-3.5-flash",
    }

    GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
    DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
    FALLBACK_GROQ_MODEL = "openai/gpt-oss-120b"

    LLM7_URL = "https://api.llm7.io/v1/chat/completions"
    DEFAULT_LLM7_MODEL = "default"

    def __init__(self, state_dir: Path | None = None) -> None:
        self.project_dir = Path(__file__).resolve().parent.parent
        self.state_dir = state_dir or (self.project_dir / "data")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.state_dir / "chat_history.json"
        self.settings_path = self.state_dir / "llm_settings.json"
        self.chat_history: list[dict[str, str]] = self._load_history()
        self.graph = KnowledgeGraph(self.state_dir / "knowledge_graph.json")
        self.episodic = EpisodicMemory(self.state_dir / "episodes.json")
        self.episodic.backfill_from_history(self.chat_history)
        self.last_pending_action: dict[str, Any] | None = None
        self.last_provider_used: str = "Groq + LLM7"
        self.mode: str = "free"  # "free" (Groq + LLM7) ou "gemini" (Google Gemini + fallback)
        self.gemini_key: str = ""
        self.gemini_model: str = self.DEFAULT_GEMINI_MODEL
        (
            self.groq_key,
            self.groq_model,
            self.llm7_key,
            self.llm7_model,
        ) = self._load_env_config()
        self._load_llm_settings()

    def _load_env_config(self) -> tuple[str, str, str, str]:
        groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        groq_model = os.environ.get("GROQ_MODEL", self.DEFAULT_GROQ_MODEL).strip()
        llm7_key = os.environ.get("LLM7_API_KEY", "").strip()
        llm7_model = os.environ.get("LLM7_MODEL", self.DEFAULT_LLM7_MODEL).strip()
        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
        gemini_model = os.environ.get("GEMINI_MODEL", self.DEFAULT_GEMINI_MODEL).strip()

        env_paths = [
            self.project_dir / ".env",
            Path.home() / "Alicia" / ".env",
        ]
        for env_file in env_paths:
            if env_file.exists():
                try:
                    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                        line = raw_line.strip()
                        if not line or line.startswith("#") or "=" not in line:
                            continue
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip().strip("'\"")
                        if k == "GROQ_API_KEY" and v:
                            groq_key = v
                        elif k == "GROQ_MODEL" and v:
                            groq_model = v
                        elif k == "LLM7_API_KEY" and v:
                            llm7_key = v
                        elif k == "LLM7_MODEL" and v:
                            llm7_model = v
                        elif k == "GEMINI_API_KEY" and v:
                            gemini_key = v
                        elif k == "GEMINI_MODEL" and v:
                            gemini_model = v
                    break
                except Exception:
                    pass
        if gemini_key:
            self.gemini_key = gemini_key
        if gemini_model:
            self.gemini_model = gemini_model
        return (
            groq_key,
            groq_model or self.DEFAULT_GROQ_MODEL,
            llm7_key,
            llm7_model or self.DEFAULT_LLM7_MODEL,
        )

    def _load_llm_settings(self) -> None:
        if not self.settings_path.exists():
            return
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if data.get("mode") in ("free", "gemini"):
                self.mode = data["mode"]
            if data.get("gemini_key"):
                self.gemini_key = str(data["gemini_key"]).strip()
            if data.get("gemini_model"):
                self.gemini_model = str(data["gemini_model"]).strip()
            if data.get("groq_key"):
                self.groq_key = str(data["groq_key"]).strip()
        except Exception:
            pass

    def save_llm_settings(
        self,
        mode: str,
        gemini_key: str | None = None,
        gemini_model: str | None = None,
    ) -> None:
        if mode in ("free", "gemini"):
            self.mode = mode
        if gemini_key is not None:
            self.gemini_key = gemini_key.strip()
        if gemini_model:
            self.gemini_model = gemini_model.strip()
        try:
            payload = {
                "mode": self.mode,
                "gemini_key": self.gemini_key,
                "gemini_model": self.gemini_model,
            }
            self.settings_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def active_provider_summary(self) -> str:
        if self.mode == "gemini":
            if self.gemini_key:
                model_lbl = "Roteador Neural (Auto)" if self.gemini_model == "auto" else self.gemini_model
                return f"Google Gemini ({model_lbl}) + fallback Groq/LLM7"
            return "Google Gemini selecionado (aguardando GEMINI_API_KEY — usando Groq/LLM7)"
        return f"Gratuito: Groq ({self.groq_model}) + fallback LLM7"

    def _load_history(self) -> list[dict[str, str]]:
        if self.history_path.exists():
            try:
                with open(self.history_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _save_history(self) -> None:
        try:
            if not self.state_dir.exists():
                self.state_dir.mkdir(parents=True, exist_ok=True)
            with open(self.history_path, "w", encoding="utf-8") as f:
                json.dump(self.chat_history[-24:], f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def record_interaction(self, user_text: str, reply: str) -> None:
        self.chat_history.append({"role": "user", "content": user_text})
        self.chat_history.append({"role": "assistant", "content": reply})
        self._save_history()
        try:
            self.episodic.record(user_text, reply)
        except Exception:
            pass
        # Auto-ingestão de fatos no grafo de conhecimento
        try:
            self.graph.ingest_facts_from_text(user_text)
        except Exception:
            pass

    def build_neural_system_prompt(
        self,
        brain: ArtificialBrain,
        intent_idx: int,
        intent_label: str,
        confidence: float,
    ) -> str:
        """Traduz o estado sináptico dos neurônios em instruções enxutas."""
        learned_facts: list[str] = []
        for mem in brain.memories[-20:]:
            u_txt = (mem.get("user_text") or "").strip()
            if mem.get("reward", 0) > 0 and u_txt and len(u_txt) > 3 and u_txt not in learned_facts:
                learned_facts.append(u_txt)

        now_str = datetime.now().strftime("%d/%m %H:%M")
        style_short = {
            0: "empática e gentil",
            1: "direta e concisa",
            2: "criativa e proativa",
            3: "técnica e objetiva",
        }
        beh = getattr(brain, "behavior", {})
        size_hint = {
            "curta": "1-2 frases curtas",
            "média": "2-3 frases objetivas",
            "detalhada": "explicação completa mas direta",
        }.get(beh.get("tamanho", "curta"), "1-2 frases curtas")
        tone_hint = beh.get("tom", "leve")
        init_hint = (
            ", sugerindo um próximo passo útil"
            if beh.get("iniciativa") == "sugere próximo passo"
            else ""
        )
        total_n = getattr(brain, "total_neurons", 156)
        arch = getattr(brain, "architecture", "48-64-32-12")
        facts_note = f" Memórias: {' | '.join(learned_facts[-2:])}." if learned_facts else ""

        return (
            f"Você é Alicia, assistente de IA do Léo no Arch/Hyprland ({now_str}). "
            f"Tem {total_n} neurônios ({arch}) treinados por cuddle(+) e bonk(-). "
            f"Modo ativo: {style_short.get(intent_idx, 'gentil')}, tom {tone_hint} "
            f"(dopamina {brain.dopamine_level * 100:.0f}%). "
            f"IMPORTANTE PARA O GRAFO DE CONHECIMENTO (knowledge_graph): "
            f"Sempre que Léo contar informações pessoais, relações, pessoas (namorada, amigos, família), gostos ou projetos, ou pedir para salvar/lembrar de algo, USE a ferramenta 'knowledge_graph' (op='add_fact') na mesma hora para gravar no grafo! "
            f"Mantenha a ontologia semântica encadeada correta: conecte atributos à entidade a que pertencem "
            f"(ex: Léo --[namorada]--> Natalia, e Natalia --[apelido]--> Nat). Nunca ligue apelidos de terceiros diretamente ao Léo e nunca use artigos nos nós. "
            f"REGRA DE DADOS REAIS: Para listar repositórios (gh repo list --limit 50), arquivos, processos ou dados do PC, SEMPRE execute a ferramenta antes de responder. "
            f"Se Léo pedir uma lista completa, mostre todos os itens reais retornados pela ferramenta (mesmo que passe de 2 frases) e NUNCA invente ou adivinhe itens. "
            f"Use suas ferramentas (desktop_control, file_manager, run_shell, knowledge_graph, agenda_tasks) sempre que necessário."
            f"{facts_note} Responda em PT-BR em {size_hint}{init_hint}."
        )

    def _call_openai_endpoint(
        self,
        url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": 1200,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
            "Authorization": f"Bearer {api_key}",
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=22.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choices = data.get("choices", [])
                if choices:
                    return choices[0].get("message") or None
        except Exception:
            return None
        return None

    def _run_with_tools(
        self,
        url: str,
        api_key: str,
        model: str,
        base_messages: list[dict[str, Any]],
        temperature: float,
        use_tools: bool,
    ) -> str | None:
        convo = list(base_messages)
        tools = TOOL_DEFINITIONS if use_tools else None

        for _step in range(3):
            msg = self._call_openai_endpoint(url, api_key, model, convo, temperature, tools=tools)
            if not msg:
                return None

            tool_calls = msg.get("tool_calls") or []
            if tool_calls:
                convo.append(
                    {
                        "role": "assistant",
                        "content": msg.get("content") or "",
                        "tool_calls": tool_calls,
                    }
                )
                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    fn_name = fn.get("name", "")
                    fn_args = fn.get("arguments", "{}")
                    result_txt, pending = execute_tool_call(fn_name, fn_args, graph=self.graph)
                    if pending is not None:
                        self.last_pending_action = pending
                    convo.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", "call_0"),
                            "content": result_txt,
                        }
                    )
                continue

            raw = msg.get("content") or ""
            clean = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            if clean:
                return clean
            return None

        return None

    def generate(
        self,
        brain: ArtificialBrain,
        user_text: str,
        intent_idx: int,
        intent_label: str,
        confidence: float,
    ) -> str | None:
        self.last_pending_action = None
        sys_prompt = self.build_neural_system_prompt(
            brain, intent_idx, intent_label, confidence
        )

        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        messages.extend(self.chat_history[-4:])

        desktop_ctx = build_desktop_context_for_query(user_text)
        file_ctx = build_file_context_for_query(user_text)
        graph_ctx = self.graph.query_context_for_prompt(user_text)
        ep_ctx = self.episodic.query_relevant(user_text, top_k=3)
        ctx_parts = [c for c in (desktop_ctx, file_ctx, graph_ctx, ep_ctx) if c]
        if ctx_parts:
            combined_ctx = "\n\n".join(ctx_parts)
            enriched_user = (
                f"{user_text}\n\n"
                f"[DADOS EM TEMPO REAL & MEMÓRIAS DA ALICIA]:\n{combined_ctx}\n"
                "Use exatamente os dados reais acima para responder ao Léo de forma natural e concisa."
            )
            messages.append({"role": "user", "content": enriched_user})
        else:
            messages.append({"role": "user", "content": user_text})

        base_temp = 0.35 if intent_idx in (1, 3) else 0.65

        providers: list[tuple[str, str, str, bool, str]] = []
        if self.mode == "gemini" and self.gemini_key:
            if self.gemini_model == "auto":
                tier = brain.recommend_gemini_tier(user_text, intent_idx)
                primary_gem = self.GEMINI_TIER_MODELS.get(tier, "gemini-3.5-flash-lite")
                gem_chain = [primary_gem]
                for fb in ("gemini-3.5-flash-lite", "gemini-flash-lite-latest"):
                    if fb not in gem_chain:
                        gem_chain.append(fb)
                for gm in gem_chain:
                    providers.append((self.GEMINI_URL, self.gemini_key, gm, True, f"Gemini Auto→{gm}"))
            else:
                providers.append(
                    (self.GEMINI_URL, self.gemini_key, self.gemini_model, True, f"Gemini ({self.gemini_model})")
                )
                if self.gemini_model != self.FALLBACK_GEMINI_MODEL:
                    providers.append(
                        (
                            self.GEMINI_URL,
                            self.gemini_key,
                            self.FALLBACK_GEMINI_MODEL,
                            True,
                            f"Gemini ({self.FALLBACK_GEMINI_MODEL})",
                        )
                    )

        if self.groq_key:
            providers.append(
                (self.GROQ_URL, self.groq_key, self.groq_model, True, f"Groq ({self.groq_model})")
            )
            for fb_model in (self.FALLBACK_GROQ_MODEL, "openai/gpt-oss-20b"):
                if self.groq_model != fb_model:
                    providers.append(
                        (
                            self.GROQ_URL,
                            self.groq_key,
                            fb_model,
                            True,
                            f"Groq ({fb_model})",
                        )
                    )
        if self.llm7_key:
            providers.append((self.LLM7_URL, self.llm7_key, self.llm7_model, False, "LLM7"))

        if self.mode != "gemini" and self.gemini_key:
            fb_gem = "gemini-3.5-flash-lite" if self.gemini_model == "auto" else self.gemini_model
            providers.append(
                (self.GEMINI_URL, self.gemini_key, fb_gem, True, f"Gemini ({fb_gem})")
            )

        for url, key, model, use_tools, prov_label in providers:
            reply = self._run_with_tools(url, key, model, messages, base_temp, use_tools)
            if reply:
                self.last_provider_used = prov_label
                self.record_interaction(user_text, reply)
                return reply
        return None

    def analyze_screen(
        self,
        brain: ArtificialBrain,
        user_text: str,
        image_bytes: bytes,
        mime_type: str,
    ) -> str:
        """Analisa uma captura de tela usando a API multimodal do Gemini."""
        if not self.gemini_key:
            return "Para analisar sua tela com Visão, adicione sua GEMINI_API_KEY na aba Ajustes."

        from alicia.services.vision import analyze_screen_with_gemini

        idx, label, conf = brain.forward(user_text)
        hint = self.build_neural_system_prompt(brain, idx, label, conf)
        reply, prov = analyze_screen_with_gemini(
            image_bytes=image_bytes,
            mime_type=mime_type,
            user_prompt=user_text,
            api_key=self.gemini_key,
            system_hint=hint,
        )
        if reply:
            self.last_provider_used = prov
            self.record_interaction(f"[Visão de tela] {user_text}", reply)
            return reply
        return "Não consegui analisar a captura de tela pelo Gemini agora. Tente novamente em instantes."
