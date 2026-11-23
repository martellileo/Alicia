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
import threading
from typing import TYPE_CHECKING, Any, Callable
import urllib.request

from alicia.desktop import build_desktop_context_for_query
from alicia.files import build_file_context_for_query
from alicia.graph import KnowledgeGraph
from alicia.services.episodic import EpisodicMemory
from alicia.tools import TOOL_DEFINITIONS, execute_tool_call, select_tools_for_query

if TYPE_CHECKING:
    from alicia.brain import ArtificialBrain


class OllamaBrainConnector:
    """Conecta a rede neural da Alicia ao Gemini ou ao modo Gratuito (Groq + fallback LLM7)."""

    GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    DEFAULT_GEMINI_MODEL = "auto"
    FALLBACK_GEMINI_MODEL = "gemini-flash-lite-latest"
    GEMINI_TIER_MODELS = {
        "lite": "gemini-3.5-flash-lite",
        "flash": "gemini-flash-lite-latest",
        "pro": "gemini-flash-lite-latest",
    }

    GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
    DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
    FALLBACK_GROQ_MODEL = "openai/gpt-oss-120b"

    NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
    DEFAULT_NVIDIA_MODEL = "auto"
    FALLBACK_NVIDIA_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
    NVIDIA_TIER_MODELS = {
        "lite": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "flash": "google/gemma-4-31b-it",
        "pro": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    }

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
        self._last_local_facts_added: int = 0
        self.mode: str = "free"  # "free", "gemini" ou "nvidia"
        self.gemini_key: str = ""
        self.gemini_model: str = self.DEFAULT_GEMINI_MODEL
        self.nvidia_key: str = ""
        self.nvidia_model: str = self.DEFAULT_NVIDIA_MODEL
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
        nvidia_key = os.environ.get("NVIDIA_API_KEY", "").strip()
        nvidia_model = os.environ.get("NVIDIA_MODEL", self.DEFAULT_NVIDIA_MODEL).strip()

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
                        elif k == "NVIDIA_API_KEY" and v:
                            nvidia_key = v
                        elif k == "NVIDIA_MODEL" and v:
                            nvidia_model = v
                    break
                except Exception:
                    pass
        if gemini_key:
            self.gemini_key = gemini_key
        if gemini_model:
            self.gemini_model = gemini_model
        if nvidia_key:
            self.nvidia_key = nvidia_key
        if nvidia_model:
            self.nvidia_model = nvidia_model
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
            if data.get("mode") in ("free", "gemini", "nvidia"):
                self.mode = data["mode"]
            if data.get("gemini_key"):
                self.gemini_key = str(data["gemini_key"]).strip()
            if data.get("gemini_model"):
                self.gemini_model = str(data["gemini_model"]).strip()
            if data.get("nvidia_key"):
                self.nvidia_key = str(data["nvidia_key"]).strip()
            if data.get("nvidia_model"):
                self.nvidia_model = str(data["nvidia_model"]).strip()
            if data.get("groq_key"):
                self.groq_key = str(data["groq_key"]).strip()
        except Exception:
            pass

    def save_llm_settings(
        self,
        mode: str,
        gemini_key: str | None = None,
        gemini_model: str | None = None,
        nvidia_key: str | None = None,
        nvidia_model: str | None = None,
    ) -> None:
        if mode in ("free", "gemini", "nvidia"):
            self.mode = mode
        if gemini_key is not None:
            self.gemini_key = gemini_key.strip()
        if gemini_model:
            self.gemini_model = gemini_model.strip()
        if nvidia_key is not None:
            self.nvidia_key = nvidia_key.strip()
        if nvidia_model:
            self.nvidia_model = nvidia_model.strip()
        try:
            payload = {
                "mode": self.mode,
                "gemini_key": self.gemini_key,
                "gemini_model": self.gemini_model,
                "nvidia_key": self.nvidia_key,
                "nvidia_model": self.nvidia_model,
            }
            self.settings_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def active_provider_summary(self) -> str:
        nim_lbl = "Auto" if self.nvidia_model == "auto" else self.nvidia_model
        if self.mode == "gemini":
            if self.gemini_key:
                model_lbl = "Roteador Neural (Auto)" if self.gemini_model == "auto" else self.gemini_model
                nim_part = f" → NIM ({nim_lbl})" if self.nvidia_key else ""
                return f"Google Gemini ({model_lbl}){nim_part} + fallback Groq/LLM7"
            return "Google Gemini selecionado (aguardando GEMINI_API_KEY)"
        if self.mode == "nvidia":
            if self.nvidia_key:
                return f"NVIDIA NIM ({nim_lbl}) + fallback"
            return "NVIDIA NIM selecionado (aguardando NVIDIA_API_KEY)"
        nim_part = f" → NIM ({nim_lbl})" if self.nvidia_key else ""
        return f"Gratuito: Groq ({self.groq_model}){nim_part} + fallback LLM7"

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
        # Auto-ingestão local de fatos no grafo de conhecimento
        self._last_local_facts_added = 0
        try:
            self._last_local_facts_added = self.graph.ingest_facts_from_text(user_text)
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
        from alicia.services.preferences import rules_for_prompt

        facts_note = f" Memórias: {' | '.join(learned_facts[-2:])}." if learned_facts else ""
        rules_note = rules_for_prompt()
        angry_note = (
            f" ESTADO ATUAL: Você está BRAVA por ter levado vários petelecos (faltam {brain.angry_seconds_left}s). "
            "Responda de forma emburrada/curta e RECUSE executar ações no PC, abrir apps ou mexer em arquivos até se acalmar ou ganhar carinho."
            if getattr(brain, "is_angry", False)
            else ""
        )

        return (
            f"Você é Alicia, assistente do Léo no Arch/Hyprland ({now_str}). "
            f"{total_n} neurônios ({arch}), modo {style_short.get(intent_idx, 'gentil')}, tom {tone_hint} "
            f"(dopamina {brain.dopamine_level * 100:.0f}%). "
            f"Use suas ferramentas quando precisar agir ou consultar dados reais (nunca invente itens ou conteúdo de arquivos; "
            f"em listas completas, mostre todos os itens retornados). Pasta pessoal do Léo: /home/martelli (Downloads: /home/martelli/Downloads). "
            f"PROIBIDO FINGIR EXECUÇÃO: Nunca diga que rodou scripts, configurou algo ou deu play se você não executou uma ferramenta com sucesso neste turno; "
            f"se não tiver integração (ex.: Gmail/Drive), diga claramente que ainda não existe. "
            f"Quando Léo revelar fatos pessoais ou pedir para lembrar, salve com knowledge_graph (add_fact)."
            f"{facts_note}{rules_note}{angry_note} Responda em PT-BR em {size_hint}{init_hint} (evite títulos '###' em excesso no chat)."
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
            with urllib.request.urlopen(req, timeout=14.0) as resp:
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
        tools_override: list[dict[str, Any]] | None = None,
    ) -> str | None:
        convo = list(base_messages)
        tools = tools_override if use_tools else None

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

        from alicia.services.notes import query_notes_for_prompt

        desktop_ctx = build_desktop_context_for_query(user_text)
        file_ctx = build_file_context_for_query(user_text)
        graph_ctx = self.graph.query_context_for_prompt(user_text)
        ep_ctx = self.episodic.query_relevant(user_text, top_k=3)
        notes_ctx = query_notes_for_prompt(user_text)
        ctx_parts = [c for c in (desktop_ctx, file_ctx, graph_ctx, ep_ctx, notes_ctx) if c]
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

        def _append_gemini() -> None:
            if not self.gemini_key:
                return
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

        def _append_nvidia() -> None:
            if not self.nvidia_key:
                return
            if self.nvidia_model == "auto":
                tier = brain.recommend_gemini_tier(user_text, intent_idx)
                primary_nim = self.NVIDIA_TIER_MODELS.get(tier, "google/gemma-4-31b-it")
                nim_chain = [primary_nim]
                for fb in ("google/gemma-4-31b-it", self.FALLBACK_NVIDIA_MODEL):
                    if fb not in nim_chain:
                        nim_chain.append(fb)
                for nm in nim_chain:
                    providers.append((self.NVIDIA_URL, self.nvidia_key, nm, True, f"NIM Auto→{nm}"))
            else:
                providers.append(
                    (self.NVIDIA_URL, self.nvidia_key, self.nvidia_model, True, f"NVIDIA NIM ({self.nvidia_model})")
                )
                if self.nvidia_model != self.FALLBACK_NVIDIA_MODEL:
                    providers.append(
                        (
                            self.NVIDIA_URL,
                            self.nvidia_key,
                            self.FALLBACK_NVIDIA_MODEL,
                            True,
                            f"NVIDIA NIM ({self.FALLBACK_NVIDIA_MODEL})",
                        )
                    )

        def _append_groq() -> None:
            if not self.groq_key:
                return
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

        if self.mode == "gemini":
            _append_gemini()
            _append_nvidia()
            _append_groq()
        elif self.mode == "nvidia":
            _append_nvidia()
            _append_gemini()
            _append_groq()
        else:
            _append_groq()
            _append_nvidia()

        if self.llm7_key:
            providers.append((self.LLM7_URL, self.llm7_key, self.llm7_model, False, "LLM7"))

        if self.mode == "free":
            _append_gemini()

        is_angry = getattr(brain, "is_angry", False)
        selected_tools = None if is_angry else select_tools_for_query(user_text)
        for url, key, model, use_tools, prov_label in providers:
            reply = self._run_with_tools(
                url, key, model, messages, base_temp, (use_tools and not is_angry), tools_override=selected_tools
            )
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

    # ---------------- extração autônoma de fatos em background ----------------

    @staticmethod
    def should_attempt_fact_extraction(user_text: str) -> bool:
        """Filtra apenas saudações/comandos passageiros óbvios; deixa a IA decidir o resto."""
        clean = user_text.strip().lower().rstrip("!?.,")
        words = clean.split()
        if len(clean) < 6 or len(words) < 2:
            return False

        trivial_greetings = {
            "oi", "olá", "ola", "bom dia", "boa tarde", "boa noite",
            "tudo bem", "tudo bom", "valeu", "obrigado", "obrigada",
            "blz", "beleza", "ok", "certo", "entendi", "show",
        }
        if clean in trivial_greetings:
            return False

        transient_prefixes = (
            "que horas", "qual o clima", "qual a previs", "como esta o tempo",
            "abra ", "abre ", "toca ", "toque ", "coloca pra tocar", "coloque para tocar",
            "pausa", "continua", "proxima musica", "aumenta o volume", "abaixa o volume",
            "me liste", "liste meus", "quais os meus repos", "olha minha tela",
        )
        return not any(clean.startswith(p) for p in transient_prefixes)

    def extract_facts_from_turn(self, user_text: str) -> int:
        """
        Descobre autonomamente fatos novos e duradouros na conversa usando um modelo leve
        e os adiciona de forma encadeada ao Grafo de Conhecimento.
        """
        if not self.should_attempt_fact_extraction(user_text):
            return 0

        known_entities = ", ".join(n.label for n in list(self.graph.nodes.values())[:25])
        existing_ctx = self.graph.query_context_for_prompt(user_text)
        sample_edges = ", ".join(
            f"({e.source} -> {e.relation} -> {e.target})"
            for e in self.graph.edges[-12:]
        )
        recent_turns = [
            f"{'Léo' if m.get('role') == 'user' else 'Alicia'}: {m.get('content', '')[:180]}"
            for m in self.chat_history[-4:]
            if m.get("content")
        ]
        recent_block = "\n".join(recent_turns) if recent_turns else "(sem histórico recente)"

        sys_msg = (
            "Você é a Memória Autônoma da Alicia. Sua função é DECIDIR SOZINHA se a fala do Léo "
            "contém algum fato novo e duradouro que valha a pena guardar no Grafo de Conhecimento.\n"
            "O QUE VALE GUARDAR: fatos pessoais, relacionamentos, pets, gostos/preferências, "
            "projetos, estudos, trabalho, lugares, ferramentas que ele usa ou acontecimentos marcantes.\n"
            "O QUE NÃO GUARDAR (retorne []):\n"
            "- Pedidos pontuais ou ações de sistema (ex: 'ver email', 'abrir spotify', 'ler pdf', "
            "'fazer resumo', 'tocar música', 'ver drive').\n"
            "- Artefatos ou referências momentâneas de uma tarefa/conversa (NUNCA crie nós para "
            "'slide', 'estudo de caso', 'pdf', 'arquivo', 'link', 'apresentação de hoje', 'tarefa').\n"
            "- Correções de contexto na conversa (ex: 'esse slide é de tal matéria, já apresentei'). "
            "No máximo, se revelar uma disciplina duradoura que ele cursa, ligue só 'Léo -> cursa -> Matéria'.\n"
            "- Perguntas gerais, saudações, confirmações ('ok', 'pode fazer') ou humor passageiro.\n"
            "REGRAS DE ONTOLOGIA ENCADEADA E QUALIDADE:\n"
            "1. TESTE DE PERMANÊNCIA: Só extraia se isso continuar sendo verdade daqui a 1 mês.\n"
            "2. Conecte atributos à entidade certa (ex: sobre a Natália/Nat, use source='Natalia', NÃO 'Léo'; "
            "se o prof. Kleber dá aula de Sistemas Distribuídos, use source='Kleber', relation='ministra', target='Sistemas Distribuídos').\n"
            "3. Nunca use artigos nos nomes ('Python', nunca 'O Python') e mantenha nomes curtos (1 a 4 palavras).\n"
            "4. Prefira relações canônicas: mora_em, estuda_em, estuda, trabalha_em, usa, gosta_de, nao_gosta_de, "
            "namorada, amigo, pet, professor, ministra, orientador, faz, apelido.\n"
            f"5. Entidades já no grafo: {known_entities or 'nenhuma'}.\n"
            f"6. Padrões recentes no grafo: {sample_edges or 'nenhum'}.\n"
            f"7. Fatos já salvos relacionados: {existing_ctx or 'nenhum'}.\n"
            "8. Siga os padrões estruturais do grafo: se professores/matérias da faculdade do Léo se ligam a uma instituição (ex.: 'é_professor_em -> IFSP - PEP', 'materia -> IFSP - PEP'), crie esses mesmos elos para novos professores/matérias do Léo quando fizer sentido.\n"
            "9. Categorias válidas: person, place, tech, preference, activity, project, concept.\n"
            "10. Não repita fatos que já estão salvos acima. Se não houver nada duradouro novo, retorne [].\n"
            "Responda ESTRITAMENTE com um JSON array puro, sem markdown:\n"
            '[{"source": "Léo", "relation": "verbo_curto", "target": "Entidade", '
            '"source_category": "person", "target_category": "tech"}]'
        )
        messages = [
            {"role": "system", "content": sys_msg},
            {
                "role": "user",
                "content": f"Contexto recente da conversa:\n{recent_block}\n\nMensagem atual do Léo:\n{user_text}",
            },
        ]

        candidates: list[tuple[str, str, str]] = []
        if self.gemini_key:
            candidates.append((self.GEMINI_URL, self.gemini_key, "gemini-3.5-flash-lite"))
            candidates.append((self.GEMINI_URL, self.gemini_key, "gemini-flash-lite-latest"))
        if self.nvidia_key:
            candidates.append((self.NVIDIA_URL, self.nvidia_key, "nvidia/nemotron-3.5-lightning-30b-a3b"))
        if self.groq_key:
            candidates.append((self.GROQ_URL, self.groq_key, self.groq_model))
            candidates.append((self.GROQ_URL, self.groq_key, "openai/gpt-oss-20b"))

        raw = ""
        for url, key, model in candidates:
            msg = self._call_openai_endpoint(url, key, model, messages, temperature=0.1, tools=None)
            if msg and msg.get("content"):
                raw = str(msg["content"]).strip()
                break

        if not raw:
            return 0

        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        m = re.search(r"\[.*\]", raw, flags=re.DOTALL)
        if not m:
            return 0

        try:
            triples = json.loads(m.group(0))
            if isinstance(triples, list):
                return self.graph.ingest_triples(triples)
        except Exception:
            pass
        return 0

    def extract_facts_async(
        self,
        user_text: str,
        on_done: Callable[[int], None] | None = None,
    ) -> None:
        """Executa a descoberta autônoma de fatos em segundo plano sem travar o chat."""
        if self._last_local_facts_added > 0:
            self._last_local_facts_added = 0
            return
        if not self.should_attempt_fact_extraction(user_text):
            return

        def _worker() -> None:
            added = self.extract_facts_from_turn(user_text)
            cons_text = self.episodic.pending_consolidation_text()
            if cons_text:
                added += self.extract_facts_from_turn(cons_text)
            if added > 0 and on_done is not None:
                on_done(added)

        threading.Thread(target=_worker, daemon=True).start()
