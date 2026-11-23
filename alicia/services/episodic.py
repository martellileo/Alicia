"""
Memória Episódica de Conversas da Alicia.

Guarda resumos leves de interações passadas em `data/episodes.json` e recupera
episódios relevantes por similaridade lexical (TF/overlap + recência) para que
a Alicia lembre de assuntos discutidos além da janela curta do `chat_history`.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
EPISODES_FILE = DATA_DIR / "episodes.json"

STOPWORDS_PT = {
    "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "em",
    "no", "na", "nos", "nas", "por", "para", "pra", "com", "sem", "que", "e",
    "ou", "se", "mas", "como", "qual", "quais", "quem", "onde", "quando",
    "oi", "olá", "ola", "alicia", "leo", "léo", "eu", "tu", "vc", "você",
    "voce", "meu", "minha", "meus", "minhas", "seu", "sua", "isso", "isto",
    "aqui", "ali", "ter", "ser", "estar", "foi", "é", "são", "sao", "ta", "tá",
    "sim", "não", "nao", "mais", "muito", "pouco", "já", "ja", "tudo", "bem",
}


def _tokenize(text: str) -> set[str]:
    norm = "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn"
    )
    words = re.findall(r"[a-z0-9_]{3,}", norm)
    return {w for w in words if w not in STOPWORDS_PT}


_SYNONYMS: dict[str, set[str]] = {
    "faculdade": {"ifsp", "curso", "materia", "aula", "seminario", "prova", "professor"},
    "ifsp": {"faculdade", "campus", "aula", "materia", "tcc"},
    "tcc": {"monografia", "proposta", "vilson", "orientador", "projeto"},
    "codigo": {"python", "script", "bug", "erro", "git", "funcao", "api"},
    "python": {"codigo", "script", "erro", "bug"},
    "musica": {"spotify", "tocar", "playlist", "som"},
    "spotify": {"musica", "tocar", "playlist"},
    "namorada": {"natalia", "nat"},
    "natalia": {"namorada", "nat"},
    "agenda": {"tarefa", "calendario", "evento", "lembrete", "compromisso"},
}


def _expand_tokens(tokens: set[str]) -> tuple[set[str], set[str]]:
    """Retorna (tokens_exatos, tokens_expandidos_por_sinonimos)."""
    expanded = set(tokens)
    for tok in tokens:
        if tok in _SYNONYMS:
            expanded |= _SYNONYMS[tok]
    return tokens, expanded


class EpisodicMemory:
    """Armazena e consulta episódios passados de conversa."""

    MAX_EPISODES = 250

    def __init__(self, path: Path = EPISODES_FILE) -> None:
        self.path = path
        self.episodes: list[dict[str, Any]] = self._load()
        self._last_consolidated_len = len(self.episodes)

    def _load(self) -> list[dict[str, Any]]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self.episodes[-self.MAX_EPISODES :], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def backfill_from_history(self, chat_history: list[dict[str, str]]) -> None:
        """Popula episódios iniciais a partir do chat_history se ainda estiver vazio."""
        if self.episodes or not chat_history:
            return
        for i in range(0, len(chat_history) - 1, 2):
            u = chat_history[i]
            a = chat_history[i + 1]
            if u.get("role") == "user" and a.get("role") == "assistant":
                self.record(u.get("content", ""), a.get("content", ""), save=False)
        self._save()

    def record(self, user_text: str, reply_text: str, save: bool = True) -> None:
        u = user_text.strip()
        r = reply_text.strip()
        tokens = _tokenize(f"{u} {r}")
        if len(tokens) < 2:
            return

        ep = {
            "ts": datetime.now().isoformat(timespec="minutes"),
            "user": u[:180],
            "reply": r[:220],
            "tokens": sorted(tokens)[:24],
        }
        self.episodes.append(ep)
        if len(self.episodes) > self.MAX_EPISODES:
            self.episodes = self.episodes[-self.MAX_EPISODES :]
        if save:
            self._save()

    def query_relevant(self, user_text: str, top_k: int = 3, skip_recent: int = 2) -> str:
        """Busca híbrida (exata + expansão semântica + raridade de termo + recência)."""
        q_raw = _tokenize(user_text)
        if not q_raw or len(self.episodes) <= skip_recent:
            return ""

        q_exact, q_expanded = _expand_tokens(q_raw)
        pool = self.episodes[:-skip_recent] if skip_recent > 0 else self.episodes
        total = len(pool)

        # Frequência de documento para dar mais peso a termos específicos (estilo IDF leve)
        df: dict[str, int] = {}
        for ep in pool:
            for t in set(ep.get("tokens") or []):
                df[t] = df.get(t, 0) + 1

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, ep in enumerate(pool):
            ep_tokens = set(ep.get("tokens") or [])
            exact_hits = q_exact & ep_tokens
            sem_hits = (q_expanded - q_exact) & ep_tokens
            if not exact_hits and not sem_hits:
                continue
            score = 0.0
            for t in exact_hits:
                score += 1.0 + 1.0 / (1.0 + df.get(t, 1) * 0.25)
            for t in sem_hits:
                score += 0.45 / (1.0 + df.get(t, 1) * 0.25)
            score += 0.20 * (idx / max(1, total))
            scored.append((score, ep))

        if not scored:
            return ""

        scored.sort(key=lambda pair: pair[0], reverse=True)
        lines = []
        for _sc, ep in scored[:top_k]:
            when = str(ep.get("ts", ""))[:16].replace("T", " ")
            lines.append(f"- [{when}] Léo: \"{ep['user']}\" -> Alicia: \"{ep['reply']}\"")

        return "Memória Episódica (conversas anteriores relevantes):\n" + "\n".join(lines)

    def recurring_topics(self, min_count: int = 3, limit: int = 5) -> list[tuple[str, int]]:
        """Identifica tópicos que aparecem repetidamente nos episódios recentes."""
        counts: dict[str, int] = {}
        for ep in self.episodes[-60:]:
            for tok in set(ep.get("tokens") or []):
                if len(tok) >= 4:
                    counts[tok] = counts.get(tok, 0) + 1
        ranked = [(k, v) for k, v in counts.items() if v >= min_count]
        ranked.sort(key=lambda kv: kv[1], reverse=True)
        return ranked[:limit]

    def pending_consolidation_text(self, min_new: int = 6, min_count: int = 3) -> str:
        """Retorna um resumo de episódios recorrentes prontos para consolidação no grafo."""
        if len(self.episodes) - self._last_consolidated_len < min_new:
            return ""
        self._last_consolidated_len = len(self.episodes)
        topics = [t for t, _ in self.recurring_topics(min_count=min_count, limit=3)]
        if not topics:
            return ""
        lines: list[str] = []
        for ep in self.episodes[-25:]:
            ep_toks = set(ep.get("tokens") or [])
            if ep_toks & set(topics):
                lines.append(f"Léo disse: {ep.get('user', '')}")
        return "\n".join(lines[-5:])
