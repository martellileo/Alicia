"""
Núcleo de Neurônios Artificiais da Alicia (Fase 2 — 156 neurônios).

Rede neural artificial (MLP com modulação por recompensa/dopamina) que lê o
contexto da mensagem, ativa camadas de neurônios e escolhe COMO a Alicia deve
responder. Ela ajusta seus pesos sinápticos a cada estímulo do usuário:
cuddle (+1.0) ou bonk (-1.0), via Policy Gradient (REINFORCE).

Arquitetura:  48 entradas -> 64 ocultos -> 32 ocultos -> 12 saídas  (156 neurônios)

Entradas (48):
  [0:16]  sinais originais da Fase 1 (mesma posição, para preservar o aprendizado)
  [16:24] tema: código, arquivos, sistema, conversa, aprendizado, criatividade, tarefas, números
  [24:28] forma: pergunta aberta, comando, gentileza, empolgação
  [28:32] tom: positivo, frustração, urgência, incerteza
  [32:37] tempo: madrugada, manhã, tarde, noite, fim de semana
  [37:40] estado interno: dopamina, recompensa recente, taxa de aprovação
  [40:48] estrutura: nº de palavras, sinais de código, caminho/URL, continuação,
          emoji, CAIXA ALTA, profundidade da conversa, tempo desde a última mensagem

Saídas (12) — 4 "cabeças" de comportamento, cada uma com seu próprio softmax:
  estilo (4):     empática, direta, criativa, técnica
  tamanho (3):    curta, média, detalhada
  tom (3):        sério, leve, bem-humorado
  iniciativa (2): só responde, sugere próximo passo
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import time
from typing import Any

import numpy as np

from alicia.desktop import try_execute_desktop_command
from alicia.files import parse_file_action_request
from alicia.llm import OllamaBrainConnector


def _has_any(text: str, words: list[str]) -> float:
    return 1.0 if any(w in text for w in words) else 0.0


class ArtificialBrain:
    """Rede neural de política e memória sináptica com aprendizado por reforço."""

    # Cabeça principal (mantida da Fase 1 — a UI e a LLM usam estes rótulos)
    INTENT_LABELS = [
        "Empática & Prestativa",
        "Direta & Analítica",
        "Proativa & Criativa",
        "Técnica & Passo a Passo",
    ]

    # Cabeças de comportamento: (nome, rótulos). A ordem define o layout das saídas.
    HEADS: list[tuple[str, list[str]]] = [
        ("estilo", INTENT_LABELS),
        ("tamanho", ["curta", "média", "detalhada"]),
        ("tom", ["sério", "leve", "bem-humorado"]),
        ("iniciativa", ["só responde", "sugere próximo passo"]),
    ]

    # Viés inicial das cabeças novas (reproduz o comportamento atual: curta, leve, só responde)
    HEAD_DEFAULT_BIAS = {
        "tamanho": [0.6, 0.0, -0.4],
        "tom": [0.0, 0.5, 0.0],
        "iniciativa": [0.4, 0.0],
    }

    LEGACY_INPUTS = 16

    def __init__(self, state_dir: Path | None = None) -> None:
        self.state_dir = state_dir or (Path(__file__).resolve().parent.parent / "data")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.weights_path = self.state_dir / "brain_weights.npz"
        self.memory_path = self.state_dir / "episodic_memory.json"
        self.topic_prefs_path = self.state_dir / "topic_prefs.json"

        self.input_size = 48
        self.hidden1_size = 64
        self.hidden2_size = 32
        self.head_slices: dict[str, slice] = {}
        start = 0
        for name, labels in self.HEADS:
            self.head_slices[name] = slice(start, start + len(labels))
            start += len(labels)
        self.output_size = start  # 12

        self.learning_rate = 0.08
        self.dopamine_level = 0.50  # 0.0 a 1.0 (reflete estímulos recentes)
        self.total_stimuli = 0
        self.positive_stimuli = 0
        self.migrated_from_legacy = False

        # Últimas ativações para visualização na UI e atualização de pesos (eligibility trace)
        self.last_x = np.zeros(self.input_size, dtype=np.float32)
        self.last_h1 = np.zeros(self.hidden1_size, dtype=np.float32)
        self.last_h2 = np.zeros(self.hidden2_size, dtype=np.float32)
        self.last_head_probs: dict[str, np.ndarray] = {
            name: np.ones(len(labels), dtype=np.float32) / len(labels) for name, labels in self.HEADS
        }
        self.last_choices: dict[str, int] = {name: 0 for name, _ in self.HEADS}
        self.last_user_text = ""
        self.last_topic = "geral"
        self._last_message_time: float | None = None
        self._has_previous_pulse = False
        self.last_implicit_event = ""
        self.last_routed_tier = "flash"
        self._bonk_times: list[float] = []
        self.angry_until: float = 0.0

        self._init_or_load_weights()
        self.topic_biases: dict[str, np.ndarray] = self._load_topic_prefs()
        self.memories: list[dict[str, Any]] = self._load_memories()
        self.llm = OllamaBrainConnector()

    # --- Compatibilidade com a Fase 1 (UI / LLM) ---

    @property
    def total_neurons(self) -> int:
        return self.input_size + self.hidden1_size + self.hidden2_size + self.output_size

    @property
    def total_synapses(self) -> int:
        return (
            self.input_size * self.hidden1_size
            + self.hidden1_size * self.hidden2_size
            + self.hidden2_size * self.output_size
        )

    @property
    def architecture(self) -> str:
        return f"{self.input_size}-{self.hidden1_size}-{self.hidden2_size}-{self.output_size}"

    @property
    def last_probs(self) -> np.ndarray:
        return self.last_head_probs["estilo"]

    @property
    def last_chosen_idx(self) -> int:
        return self.last_choices["estilo"]

    @property
    def behavior(self) -> dict[str, str]:
        """Comportamento escolhido na última mensagem, em texto legível."""
        return {name: labels[self.last_choices[name]] for name, labels in self.HEADS}

    @property
    def is_angry(self) -> bool:
        return time.monotonic() < self.angry_until

    @property
    def angry_seconds_left(self) -> int:
        rem = self.angry_until - time.monotonic()
        return max(0, int(rem + 0.99)) if rem > 0.0 else 0

    def register_interaction_stimulus(self, kind: str) -> None:
        now = time.monotonic()
        if kind == "bonk":
            self._bonk_times = [t for t in self._bonk_times if (now - t) <= 10.0]
            self._bonk_times.append(now)
            if len(self._bonk_times) >= 3:
                self.angry_until = now + 25.0
                self._bonk_times.clear()
        elif kind == "cuddle" and self.is_angry:
            self.angry_until = max(0.0, self.angry_until - 8.0)

    def rebalance_weights(self) -> None:
        """Desfaz saturação extrema nos logits mantendo o aprendizado geral."""
        self.W3 = (self.W3 * 0.25).astype(np.float32)
        self.b3 = (self.b3 * 0.25).astype(np.float32)
        for k in list(self.topic_biases):
            self.topic_biases[k] = (self.topic_biases[k] * 0.35).astype(np.float32)
        self._save_topic_prefs()
        self.save_state(save_memories=False)

    def _load_topic_prefs(self) -> dict[str, np.ndarray]:
        if self.topic_prefs_path.exists():
            try:
                raw = json.loads(self.topic_prefs_path.read_text(encoding="utf-8"))
                out: dict[str, np.ndarray] = {}
                for k, v in raw.items():
                    arr = np.array(v, dtype=np.float32)
                    if arr.shape == (self.output_size,):
                        out[str(k)] = arr
                return out
            except Exception:
                pass
        return {}

    def _save_topic_prefs(self) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            data = {k: [round(float(x), 4) for x in v] for k, v in self.topic_biases.items()}
            self.topic_prefs_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def detect_topic(text: str) -> str:
        clean = text.strip().lower()
        topic_rules = (
            ("codigo", ("código", "codigo", "python", "função", "funcao", "bug", "erro", "script", "api", "git", "rust", "js", "sql")),
            ("estudo", ("estudo", "estud", "faculdade", "ifsp", "tcc", "prova", "seminário", "seminario", "matéria", "materia", "professor", "explica", "aprender", "resumo")),
            ("sistema", ("linux", "arch", "hyprland", "terminal", "pacman", "sistema", "wayland", "noctalia", "volume", "brilho")),
            ("arquivos", ("arquivo", "pasta", "diretório", "diretorio", "download", "pdf", "documento", "abre ", "abrir ")),
            ("agenda", ("tarefa", "lembr", "agenda", "calend", "prazo", "hoje", "amanhã", "amanha", "reunião", "reuniao")),
            ("criatividade", ("ideia", "ideias", "criar", "inventa", "design", "criativ", "nome para")),
            ("conversa", ("sinto", "triste", "feliz", "cansado", "namorada", "dia", "vida", "conversa")),
        )
        for name, kws in topic_rules:
            if any(k in clean for k in kws):
                return name
        return "geral"

    def snapshot_last_pulse(self) -> dict[str, Any]:
        """Captura o estado exato da última inferência para feedback tardio (👍/👎 no chat)."""
        return {
            "x": self.last_x.copy(),
            "h1": self.last_h1.copy(),
            "h2": self.last_h2.copy(),
            "head_probs": {k: v.copy() for k, v in self.last_head_probs.items()},
            "choices": dict(self.last_choices),
            "topic": self.last_topic,
            "user_text": self.last_user_text,
        }

    # --- Pesos ---

    def _fresh_weights(self, rng: np.random.Generator) -> None:
        def init(fan_in: int, fan_out: int) -> np.ndarray:
            return rng.normal(0, 1.0 / np.sqrt(fan_in), (fan_in, fan_out)).astype(np.float32)

        self.W1 = init(self.input_size, self.hidden1_size)
        self.b1 = np.zeros(self.hidden1_size, dtype=np.float32)
        self.W2 = init(self.hidden1_size, self.hidden2_size)
        self.b2 = np.zeros(self.hidden2_size, dtype=np.float32)
        self.W3 = init(self.hidden2_size, self.output_size) * 0.5
        self.b3 = np.zeros(self.output_size, dtype=np.float32)
        for name, bias in self.HEAD_DEFAULT_BIAS.items():
            self.b3[self.head_slices[name]] = np.array(bias, dtype=np.float32)

    def _migrate_legacy(self, data: Any) -> None:
        """
        Transplanta a rede da Fase 1 (16-12-8-4) para dentro da nova (48-64-32-12).
        Os neurônios antigos ficam isolados dos novos (pesos cruzados = 0), então a
        cabeça de estilo responde EXATAMENTE como antes; os pesos zerados recebem
        gradiente normalmente e começam a aprender a partir dos próximos estímulos.
        """
        rng = np.random.default_rng(7)
        self._fresh_weights(rng)
        oW1, ob1 = data["W1"], data["b1"]
        oW2, ob2 = data["W2"], data["b2"]
        oW3, ob3 = data["W3"], data["b3"]
        i1, h1 = oW1.shape
        h2 = oW2.shape[1]
        style = self.head_slices["estilo"]

        self.W1[:, :h1] = 0.0
        self.W1[:i1, :h1] = oW1
        self.b1[:h1] = ob1

        self.W2[:, :h2] = 0.0
        self.W2[:h1, :h2] = oW2
        self.b2[:h2] = ob2

        self.W3[:, style] = 0.0
        self.W3[:h2, style] = oW3
        self.b3[style] = ob3
        self.migrated_from_legacy = True

    def _init_or_load_weights(self) -> None:
        if self.weights_path.exists():
            try:
                data = np.load(self.weights_path)
                meta = data["meta"]
                self.dopamine_level = float(meta[0])
                self.total_stimuli = int(meta[1])
                self.positive_stimuli = int(meta[2])
                if data["W1"].shape == (self.input_size, self.hidden1_size) and data["W3"].shape[1] == self.output_size:
                    self.W1, self.b1 = data["W1"], data["b1"]
                    self.W2, self.b2 = data["W2"], data["b2"]
                    self.W3, self.b3 = data["W3"], data["b3"]
                    if float(np.max(np.abs(self.b3))) > 1.8 or float(np.max(np.abs(self.W3))) > 1.2:
                        self.W3 = (self.W3 * 0.25).astype(np.float32)
                        self.b3 = (self.b3 * 0.25).astype(np.float32)
                        self.save_state(save_memories=False)
                else:
                    self._migrate_legacy(data)
                    self.save_state(save_memories=False)
                return
            except Exception:
                pass
        self._fresh_weights(np.random.default_rng(42))

    def save_state(self, save_memories: bool = True) -> None:
        if not self.state_dir.exists():
            alt_dir = Path.home() / "Alicia" / "data"
            if alt_dir.parent.exists():
                self.state_dir = alt_dir
                self.weights_path = self.state_dir / "brain_weights.npz"
                self.memory_path = self.state_dir / "episodic_memory.json"
            self.state_dir.mkdir(parents=True, exist_ok=True)
        meta = np.array(
            [self.dopamine_level, float(self.total_stimuli), float(self.positive_stimuli)],
            dtype=np.float32,
        )
        np.savez(
            self.weights_path,
            W1=self.W1,
            b1=self.b1,
            W2=self.W2,
            b2=self.b2,
            W3=self.W3,
            b3=self.b3,
            meta=meta,
        )
        if save_memories:
            with open(self.memory_path, "w", encoding="utf-8") as f:
                json.dump(self.memories[-150:], f, ensure_ascii=False, indent=2)

    def _load_memories(self) -> list[dict[str, Any]]:
        if self.memory_path.exists():
            try:
                with open(self.memory_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    # --- Percepção ---

    def _encode_legacy(self, clean: str) -> np.ndarray:
        """Os 16 sinais da Fase 1 — mantidos idênticos para preservar os pesos aprendidos."""
        features = np.zeros(self.LEGACY_INPUTS, dtype=np.float32)
        features[0] = min(len(clean) / 100.0, 1.0)
        features[1] = 1.0 if "?" in clean else 0.0
        features[2] = _has_any(clean, ["como", "ajuda", "explica", "fazer"])
        features[3] = _has_any(clean, ["oi", "olá", "bom dia", "boa tarde", "boa noite", "tudo bem"])
        features[4] = _has_any(clean, ["código", "python", "linux", "terminal", "erro", "script"])
        features[5] = _has_any(clean, ["rápido", "resumo", "direto", "curto"])
        for word in clean.split():
            digest = hashlib.md5(word.encode("utf-8")).digest()
            idx = 6 + (digest[0] % (self.LEGACY_INPUTS - 6))
            sign = 1.0 if (digest[1] % 2 == 0) else -1.0
            features[idx] += sign * 0.45
        return np.tanh(features)

    def _encode_context(self, text: str, clean: str, now: datetime) -> np.ndarray:
        f = np.zeros(self.input_size - self.LEGACY_INPUTS, dtype=np.float32)
        words = clean.split()

        # Tema
        f[0] = _has_any(clean, ["código", "codigo", "python", "função", "bug", "erro", "script", "programa", "api", "git", "js", "rust"])
        f[1] = _has_any(clean, ["arquivo", "pasta", "diretório", "diretorio", "documento", "download", "salva", "abre", "abrir"])
        f[2] = _has_any(clean, ["linux", "arch", "hyprland", "terminal", "pacman", "sistema", "config", "wayland", "noctalia", "kernel"])
        f[3] = _has_any(clean, ["sinto", "acho", "triste", "feliz", "cansado", "dia", "vida", "conversa", "você gosta", "voce gosta"])
        f[4] = _has_any(clean, ["explica", "o que é", "o que e", "por que", "porque", "entender", "aprender", "diferença", "significa"])
        f[5] = _has_any(clean, ["ideia", "ideias", "criar", "inventa", "sugest", "nome para", "design", "criativ"])
        f[6] = _has_any(clean, ["tarefa", "lembr", "agenda", "plano", "organiz", "lista", "todo", "prazo", "hoje"])
        f[7] = 1.0 if any(c.isdigit() for c in clean) or _has_any(clean, ["calcul", "quanto", "soma", "porcent"]) else 0.0

        # Forma
        f[8] = _has_any(clean, ["o que", "por que", "qual", "quais", "quando", "onde", "quem", "como"])
        f[9] = 1.0 if words and words[0] in {
            "faz", "faça", "faca", "cria", "crie", "abre", "abra", "mostra", "mostre", "lista", "liste",
            "escreve", "escreva", "gera", "gere", "procura", "procure", "me", "manda", "roda", "rode",
        } else 0.0
        f[10] = _has_any(clean, ["por favor", "pfv", "obrigado", "obrigada", "valeu", "agradeço"])
        f[11] = min(text.count("!") / 3.0, 1.0)

        # Tom
        f[12] = _has_any(clean, ["legal", "ótimo", "otimo", "massa", "show", "perfeito", "top", "adorei", "gostei", "boa"])
        f[13] = _has_any(clean, ["não funciona", "nao funciona", "parou", "travou", "droga", "merda", "irritado", "de novo", "pqp", "ruim"])
        f[14] = _has_any(clean, ["urgente", "agora", "rápido", "rapido", "logo", "já", "asap"])
        f[15] = _has_any(clean, ["talvez", "acho que", "não sei", "nao sei", "será", "sera", "dúvida", "duvida"])

        # Tempo
        hour = now.hour
        period = 0 if hour < 5 else 1 if hour < 12 else 2 if hour < 18 else 3
        f[16 + period] = 1.0
        f[20] = 1.0 if now.weekday() >= 5 else 0.0

        # Estado interno
        f[21] = self.dopamine_level * 2.0 - 1.0
        recent = [float(m.get("reward", 0.0)) for m in self.memories[-5:]]
        f[22] = float(np.mean(recent)) if recent else 0.0
        f[23] = (self.positive_stimuli / max(1, self.total_stimuli)) * 2.0 - 1.0 if self.total_stimuli else 0.0

        # Estrutura
        f[24] = min(len(words) / 40.0, 1.0)
        f[25] = min(sum(text.count(c) for c in "`{}()=_;<>[]") / 6.0, 1.0)
        f[26] = 1.0 if ("/" in text and any(p in text for p in ("~/", "/home", "http", "./"))) else 0.0
        f[27] = 1.0 if words and words[0] in {"e", "mas", "também", "tambem", "isso", "então", "entao", "e se", "ok"} else 0.0
        f[28] = 1.0 if any(ord(c) > 0x2600 for c in text) else 0.0
        letters = [c for c in text if c.isalpha()]
        f[29] = (sum(c.isupper() for c in letters) / len(letters)) if len(letters) > 3 else 0.0
        f[30] = min(len(self.llm.chat_history) / 24.0, 1.0) if hasattr(self, "llm") else 0.0
        if self._last_message_time is None:
            f[31] = 1.0
        else:
            f[31] = min((time.monotonic() - self._last_message_time) / 1800.0, 1.0)
        return f

    def encode_text(self, text: str) -> np.ndarray:
        """Transforma a mensagem + contexto em um vetor de estímulos sensoriais (48 dimensões)."""
        clean = text.strip().lower()
        x = np.zeros(self.input_size, dtype=np.float32)
        if not clean:
            return x
        x[: self.LEGACY_INPUTS] = self._encode_legacy(clean)
        x[self.LEGACY_INPUTS :] = self._encode_context(text, clean, datetime.now())
        return x

    # --- Pulso neural ---

    def _propagate(self, x: np.ndarray, topic: str | None = None) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
        h1 = np.tanh(x @ self.W1 + self.b1)
        h2 = np.tanh(h1 @ self.W2 + self.b2)
        logits = h2 @ self.W3 + self.b3
        if topic and topic in self.topic_biases:
            logits = logits + self.topic_biases[topic]
        head_probs: dict[str, np.ndarray] = {}
        for name, sl in self.head_slices.items():
            z = (logits[sl] - np.max(logits[sl])) / 1.35
            e = np.exp(z)
            head_probs[name] = (e / np.sum(e)).astype(np.float32)
        return h1, h2, head_probs

    def forward(self, text: str) -> tuple[int, str, np.ndarray]:
        """Executa o pulso neural pelas camadas e retorna a estratégia escolhida."""
        x = self.encode_text(text)
        topic = self.detect_topic(text)
        h1, h2, head_probs = self._propagate(x, topic=topic)

        self.last_x = x
        self.last_h1 = h1
        self.last_h2 = h2
        self.last_head_probs = head_probs
        self.last_choices = {name: int(np.argmax(p)) for name, p in head_probs.items()}
        self.last_user_text = text
        self.last_topic = topic
        self._has_previous_pulse = True

        idx = self.last_choices["estilo"]
        return idx, self.INTENT_LABELS[idx], head_probs["estilo"]

    def recommend_gemini_tier(self, user_text: str, intent_idx: int) -> str:
        """
        Roteador inteligente baseado nos sinais da rede neural:
        decide entre 'lite' (gemini-2.5-flash-lite), 'flash' (gemini-2.5-flash)
        e 'pro' (gemini-2.5-pro).
        """
        clean = user_text.strip().lower()
        words = clean.split()
        beh = self.behavior

        deep_kw = (
            "arquitetura", "refator", "debug", "otimiz", "algoritmo", "complexidade",
            "explica detalhad", "analisa", "compare", "sistema distribu", "rede neural",
            "diferença entre", "por que esse erro", "stack trace", "traceback",
        )
        tool_kw = (
            "github", "repo", "reposit", "agenda", "calend", "tarefa", "lembr",
            "arquivo", "pasta", "spotify", "toca", "clima", "previs", "comando", "pc",
        )

        # Tarefas pesadas de raciocínio, código complexo ou explicação detalhada -> Pro
        if (
            any(k in clean for k in deep_kw)
            or len(words) >= 28
            or (beh.get("tamanho") == "detalhada" and intent_idx in (1, 3))
            or (intent_idx == 3 and len(words) >= 14 and not any(k in clean for k in tool_kw))
        ):
            self.last_routed_tier = "pro"
            return "pro"

        # Perguntas curtas e casuais sem necessidade de ferramentas pesadas -> Lite
        if len(words) <= 6 and not any(k in clean for k in tool_kw) and "?" not in clean:
            self.last_routed_tier = "lite"
            return "lite"

        self.last_routed_tier = "flash"
        return "flash"

    def _detect_implicit_feedback(self, user_text: str) -> tuple[float, dict[str, int] | None, str]:
        """Detecta elogios ou correções de comportamento no texto do usuário."""
        clean = user_text.strip().lower()
        words = clean.split()
        target_heads: dict[str, int] = {}

        # Correções direcionadas de tamanho / tom / estilo
        if any(k in clean for k in ("mais curta", "mais curto", "muito longo", "muito longa", "resume", "resuma", "menos texto")):
            target_heads["tamanho"] = 0  # curta
        elif any(k in clean for k in ("mais detalhad", "explica melhor", "mais complet", "aprofunda")):
            target_heads["tamanho"] = 2  # detalhada

        if any(k in clean for k in ("mais séria", "mais seria", "sem brincadeira", "fala sério", "fala serio")):
            target_heads["tom"] = 0  # sério
        elif any(k in clean for k in ("bem-humorad", "bem humorad", "engraçad", "engracad", "mais humor")):
            target_heads["tom"] = 2  # bem-humorado
        elif any(k in clean for k in ("mais leve", "descontraid", "brincalh")):
            target_heads["tom"] = 1  # leve

        if any(k in clean for k in ("mais técnic", "mais tecnic", "passo a passo")):
            target_heads["estilo"] = 3  # Técnica
        elif any(k in clean for k in ("mais diret", "direto ao ponto", "sem enrola")):
            target_heads["estilo"] = 1  # Direta
        elif any(k in clean for k in ("mais criativ", "proativ")):
            target_heads["estilo"] = 2  # Criativa
        elif any(k in clean for k in ("mais empátic", "mais empatic", "mais gentil")):
            target_heads["estilo"] = 0  # Empática

        if target_heads:
            desc = ", ".join(f"{k}→{dict(self.HEADS)[k][v]}" for k, v in target_heads.items())
            return -1.4, target_heads, f"ajuste implícito ({desc})"

        # Reprovação geral
        if any(k in clean for k in ("não era isso", "nao era isso", "tá errado", "ta errado", "resposta ruim", "não ajudou", "nao ajudou", "nada a ver")):
            return -0.5, None, "correção implícita (-0.50)"

        # Elogio / agradecimento (em mensagens curtas ou claras de aprovação)
        if len(words) <= 10 and any(
            k in clean for k in ("obrigado", "obrigada", "valeu", "perfeito", "mandou bem", "ajudou muito", "isso mesmo", "muito bom", "show", "top")
        ):
            return 0.45, None, "elogio implícito (+0.45)"

        return 0.0, None, ""

    def _fast_reflex_reply(self, user_text: str, idx: int) -> str | None:
        """
        Camada de Reflexo Neural Instantâneo (~1ms):
        Responde perguntas básicas imediatamente usando os próprios neurônios
        sem precisar chamar a API.
        """
        clean = user_text.strip().lower().rstrip("?!.")
        now = datetime.now()

        # 1. Saudações rápidas
        if clean in {"oi", "olá", "ola", "oi alicia", "ola alicia", "olá alicia", "oi cleo", "opa", "e ai", "e aí", "bom dia", "boa tarde", "boa noite", "tudo bem", "oi tudo bem"}:
            by_circuit = {
                0: "Oi, Léo! Tudo ótimo por aqui. Como posso te ajudar agora?",
                1: "Olá, Léo. Pronta para o próximo comando.",
                2: "Oi, Léo! Meus neurônios estão acesos, o que vamos criar hoje?",
                3: f"Olá, Léo. Sistema ativo ({int(self.dopamine_level * 100)}% dopamina). Aguardando instrução.",
            }
            return by_circuit.get(idx, by_circuit[0])

        # 2. Horário / Data
        if any(q in clean for q in ["que horas", "qual o horario", "qual o horário", "horas sao", "horas são", "que dia é hoje", "qual a data"]):
            return f"Agora são exatamente {now.strftime('%H:%M')} do dia {now.strftime('%d/%m/%Y')}, Léo."

        # 3. Nome do usuário / Nome da assistente
        if any(q in clean for q in ["qual o meu nome", "qual é o meu nome", "quem sou eu", "como eu me chamo"]):
            return "Você se chama Léo! E eu sou a Alicia, sua assistente neural."
        if any(q in clean for q in ["qual o seu nome", "qual é o seu nome", "quem é você", "quem e voce", "como voce se chama", "como você se chama"]):
            return (
                f"Eu sou a Alicia, sua assistente com {self.total_neurons} neurônios artificiais "
                "que aprende com cuddle (+) e bonk (-)."
            )

        # 4. Quantidade de neurônios / Arquitetura neural
        if any(q in clean for q in ["quantos neuronios", "quantos neurônios", "sua rede neural", "quantas sinapses"]):
            return (
                f"Eu tenho {self.total_neurons} neurônios artificiais em 4 camadas "
                f"({self.architecture}) e {self.total_synapses} sinapses. "
                f"Eles decidem meu estilo, tamanho, tom e iniciativa, e já recebi "
                f"{self.total_stimuli} estímulos seus!"
            )

        # 5. Comandos diretos de controle do Noctalia / Hyprland (volume, mídia, brilho, wallpaper...)
        if self.is_angry:
            # Se estiver brava, restringe comandos diretos de controle do PC
            if try_execute_desktop_command is not None:
                probe_words = ("volume", "brilho", "abre ", "abra ", "toca ", "toque ", "pausa", "wallpaper", "muda ")
                if any(w in clean for w in probe_words):
                    return (
                        f"Tô brava agora com esses petelecos 😤 ({self.angry_seconds_left}s). "
                        "Me dá um tempinho ou faz um carinho antes de eu mexer nisso!"
                    )
        else:
            desktop_cmd_reply = try_execute_desktop_command(user_text)
            if desktop_cmd_reply:
                return desktop_cmd_reply

        return None

    def generate_reply(self, user_text: str) -> dict[str, Any]:
        """Processa a entrada na rede neural e formula uma resposta com reflexo rápido ou LLM."""
        implicit_info: dict[str, Any] | None = None
        if self._has_previous_pulse:
            imp_reward, imp_targets, imp_reason = self._detect_implicit_feedback(user_text)
            if imp_reward != 0.0 or imp_targets:
                self.apply_stimulus(imp_reward, target_heads=imp_targets)
                self.last_implicit_event = imp_reason
                implicit_info = {"reward": imp_reward, "reason": imp_reason}

        idx, label, probs = self.forward(user_text)
        self._last_message_time = time.monotonic()
        confidence = float(probs[idx]) * 100.0
        pending_action = parse_file_action_request(user_text)

        # 1. Verifica se os próprios neurônios têm um reflexo instantâneo (~1ms)
        reflex = self._fast_reflex_reply(user_text, idx)
        if reflex and not pending_action:
            self.llm.record_interaction(user_text, reflex)
            return {
                "reply": reflex,
                "intent_idx": idx,
                "intent_label": label,
                "confidence": confidence,
                "probs": probs.tolist(),
                "behavior": self.behavior,
                "pending_action": None,
                "implicit_feedback": implicit_info,
            }

        # 2. Caso contrário, usa a LLM na nuvem (Gemini / Groq -> LLM7), guiada pelo comportamento escolhido
        llm_reply = self.llm.generate(
            brain=self,
            user_text=user_text,
            intent_idx=idx,
            intent_label=label,
            confidence=confidence,
        )

        if llm_reply:
            final_pending = pending_action or self.llm.last_pending_action
            return {
                "reply": llm_reply,
                "intent_idx": idx,
                "intent_label": label,
                "confidence": confidence,
                "probs": probs.tolist(),
                "behavior": self.behavior,
                "pending_action": final_pending,
                "implicit_feedback": implicit_info,
            }

        # Fallback caso esteja sem internet no momento
        responses_by_intent = {
            0: f"[{label} | {confidence:.0f}%] Estou sem conexão com a API no momento, Léo, mas registrei: \"{user_text}\"!",
            1: f"[{label} | {confidence:.0f}%] Sem resposta da API agora. Entrada: \"{user_text}\".",
            2: f"[{label} | {confidence:.0f}%] Tentando reconectar à API para responder \"{user_text}\".",
            3: f"[{label} | {confidence:.0f}%] API temporariamente indisponível para processar \"{user_text}\".",
        }

        return {
            "reply": responses_by_intent[idx],
            "intent_idx": idx,
            "intent_label": label,
            "confidence": confidence,
            "probs": probs.tolist(),
            "behavior": self.behavior,
        }

    # --- Aprendizado ---

    def apply_stimulus(
        self,
        reward: float,
        target_heads: dict[str, int] | None = None,
        pulse_snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Aplica um estímulo de reforço (+1.0 cuddle, -1.0 bonk, 👍/👎 ou feedback implícito).
        Policy Gradient (REINFORCE) em todas as cabeças + aprendizado contextual por tópico.
        """
        self.total_stimuli += 1
        if reward > 0:
            self.positive_stimuli += 1

        # Atualiza nível de dopamina (média móvel exponencial)
        target_dopamine = 1.0 if reward > 0 else 0.1
        self.dopamine_level = float(np.clip(0.75 * self.dopamine_level + 0.25 * target_dopamine, 0.05, 1.0))

        snap = pulse_snapshot or {}
        x_vec = snap.get("x", self.last_x)
        h1_vec = snap.get("h1", self.last_h1)
        h2_vec = snap.get("h2", self.last_h2)
        probs_map = snap.get("head_probs", self.last_head_probs)
        choices_map = snap.get("choices", self.last_choices)
        topic = str(snap.get("topic") or self.last_topic or "geral")
        u_text = str(snap.get("user_text") if "user_text" in snap else self.last_user_text)

        # dL/dlogits = (one_hot(escolha) - probs) * recompensa, por cabeça
        d_logits = np.zeros(self.output_size, dtype=np.float32)
        for name, sl in self.head_slices.items():
            one_hot = np.zeros(sl.stop - sl.start, dtype=np.float32)
            if target_heads and name in target_heads:
                one_hot[target_heads[name]] = 1.0
                d_logits[sl] = (one_hot - probs_map[name]) * max(1.8, abs(float(reward)) * 2.0)
            else:
                one_hot[choices_map[name]] = 1.0
                d_logits[sl] = (one_hot - probs_map[name]) * float(reward)

        dW3 = np.outer(h2_vec, d_logits)
        db3 = d_logits
        dh2 = (d_logits @ self.W3.T) * (1.0 - h2_vec ** 2)
        dW2 = np.outer(h1_vec, dh2)
        db2 = dh2
        dh1 = (dh2 @ self.W2.T) * (1.0 - h1_vec ** 2)
        dW1 = np.outer(x_vec, dh1)
        db1 = dh1

        lr = self.learning_rate
        self.W3 = np.clip(self.W3 * 0.985 + lr * dW3, -1.5, 1.5).astype(np.float32)
        self.b3 = np.clip(self.b3 * 0.985 + lr * db3, -2.0, 2.0).astype(np.float32)
        self.W2 += lr * dW2
        self.b2 += lr * db2
        self.W1 += lr * dW1
        self.b1 += lr * db1

        # Atualiza viés contextual específico do tópico (ex.: estudo vs conversa)
        t_bias = self.topic_biases.get(topic, np.zeros(self.output_size, dtype=np.float32))
        t_bias = np.clip(t_bias * 0.98 + (lr * 2.8) * d_logits, -2.0, 2.0).astype(np.float32)
        self.topic_biases[topic] = t_bias
        self._save_topic_prefs()

        delta_norm = float(np.linalg.norm(dW3) + np.linalg.norm(dW2) + np.linalg.norm(dW1))

        chosen_style = int(choices_map.get("estilo", self.last_chosen_idx))
        chosen_behavior = {name: labels[int(choices_map.get(name, 0))] for name, labels in self.HEADS}

        # Recalcula probabilidades pós-estímulo com o MESMO vetor de entrada
        _h1, _h2, new_probs = self._propagate(self.last_x, topic=self.last_topic)

        self.memories.append(
            {
                "user_text": u_text,
                "topic": topic,
                "intent": self.INTENT_LABELS[chosen_style],
                "behavior": chosen_behavior,
                "reward": reward,
                "delta_norm": round(delta_norm, 4),
            }
        )
        self.save_state()

        new_style = int(np.argmax(new_probs["estilo"]))
        return {
            "reward": reward,
            "dopamine": self.dopamine_level,
            "delta_norm": delta_norm,
            "new_intent": self.INTENT_LABELS[new_style],
            "new_confidence": float(new_probs["estilo"][chosen_style]) * 100.0,
            "total_stimuli": self.total_stimuli,
            "approval_rate": (self.positive_stimuli / max(1, self.total_stimuli)) * 100.0,
        }
