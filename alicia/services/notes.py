"""
Notas Markdown da Alicia ("Second Brain" leve integrado ao fluxo de estudos/TCC).

Armazena notas organizadas em ~/Documentos/AliciaNotas/ com tags e [[links]]
entre matérias/projetos, mantendo um SCHEMA.md com as convenções do vault.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata
from typing import Any


def get_notes_dir() -> Path:
    home = Path.home()
    docs = home / "Documentos"
    if not docs.exists() and (home / "Documents").exists():
        docs = home / "Documents"
    vault = docs / "AliciaNotas"
    vault.mkdir(parents=True, exist_ok=True)
    schema = vault / "SCHEMA.md"
    if not schema.exists():
        schema.write_text(
            "# Esquema de Notas da Alicia\n\n"
            "- Cada nota representa um conceito, matéria, livro, aula ou tópico do TCC.\n"
            "- Use `Tags: #materia #topico` no cabeçalho para agrupar assuntos.\n"
            "- Use `Relacionado: [[Outra Nota]]` para ligar conceitos entre si.\n"
            "- Mantenha o conteúdo objetivo: resumo, pontos-chave e próximos passos.\n",
            encoding="utf-8",
        )
    return vault


def _load_meta() -> dict[str, Any]:
    meta_file = get_notes_dir() / ".notes_meta.json"
    if meta_file.exists():
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"done": []}


def _save_meta(meta: dict[str, Any]) -> None:
    try:
        meta_file = get_notes_dir() / ".notes_meta.json"
        meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def toggle_note_done(slug: str) -> bool:
    meta = _load_meta()
    done_list = list(meta.get("done") or [])
    if slug in done_list:
        done_list = [s for s in done_list if s != slug]
        new_state = False
    else:
        done_list.append(slug)
        new_state = True
    meta["done"] = done_list
    _save_meta(meta)
    return new_state


def delete_note(slug: str) -> bool:
    vault = get_notes_dir()
    p = vault / f"{slug}.md"
    removed = False
    if p.exists() and p.is_file():
        p.unlink()
        removed = True
    meta = _load_meta()
    done_list = [s for s in (meta.get("done") or []) if s != slug]
    meta["done"] = done_list
    _save_meta(meta)
    return removed


def clear_done_notes() -> int:
    vault = get_notes_dir()
    meta = _load_meta()
    done_list = list(meta.get("done") or [])
    count = 0
    for slug in done_list:
        p = vault / f"{slug}.md"
        if p.exists() and p.is_file():
            p.unlink()
            count += 1
    meta["done"] = []
    _save_meta(meta)
    return count


def _slugify(title: str) -> str:
    norm = "".join(
        c for c in unicodedata.normalize("NFD", title.strip().lower()) if unicodedata.category(c) != "Mn"
    )
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return slug or "nota"


def save_note(
    title: str,
    content: str,
    tags: list[str] | None = None,
    links: list[str] | None = None,
    append: bool = False,
) -> Path:
    vault = get_notes_dir()
    clean_title = title.strip() or "Nota sem título"
    path = vault / f"{_slugify(clean_title)}.md"

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    tag_list = [f"#{t.strip().lstrip('#').replace(' ', '_')}" for t in (tags or []) if t.strip()]
    link_list = [f"[[{lk.strip().strip('[]')}]]" for lk in (links or []) if lk.strip()]

    if append and path.exists():
        existing = path.read_text(encoding="utf-8")
        addition = f"\n\n---\n*Atualizado em {now_str}*\n\n{content.strip()}\n"
        path.write_text(existing.rstrip() + addition, encoding="utf-8")
        return path

    header_lines = [f"# {clean_title}"]
    if tag_list:
        header_lines.append(f"Tags: {' '.join(tag_list)}")
    if link_list:
        header_lines.append(f"Relacionado: {' '.join(link_list)}")
    header_lines.append(f"Atualizado: {now_str}")

    body = "\n".join(header_lines) + "\n\n" + content.strip() + "\n"
    path.write_text(body, encoding="utf-8")
    return path


def list_notes(limit: int = 20) -> list[dict[str, Any]]:
    vault = get_notes_dir()
    done_set = set(_load_meta().get("done") or [])
    files = sorted(
        (p for p in vault.glob("*.md") if p.name != "SCHEMA.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    out: list[dict[str, Any]] = []
    for p in files[:limit]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        lines = text.splitlines()
        title = lines[0].lstrip("# ").strip() if lines else p.stem
        tags_line = next((ln for ln in lines[:6] if ln.startswith("Tags:")), "")
        out.append(
            {
                "title": title,
                "slug": p.stem,
                "tags": tags_line.replace("Tags:", "").strip(),
                "path": str(p),
                "mtime": datetime.fromtimestamp(p.stat().st_mtime).strftime("%d/%m %H:%M"),
                "done": p.stem in done_set,
            }
        )
    out.sort(key=lambda item: bool(item["done"]))
    return out


def read_note(title_or_slug: str, max_chars: int = 4000) -> str | None:
    vault = get_notes_dir()
    target = _slugify(title_or_slug)
    exact = vault / f"{target}.md"
    if exact.exists():
        txt = exact.read_text(encoding="utf-8", errors="replace")
        return txt[:max_chars] + ("\n... [truncado]" if len(txt) > max_chars else "")

    for p in vault.glob("*.md"):
        if p.name == "SCHEMA.md":
            continue
        if target in p.stem or title_or_slug.strip().lower() in p.stem.lower():
            txt = p.read_text(encoding="utf-8", errors="replace")
            return txt[:max_chars] + ("\n... [truncado]" if len(txt) > max_chars else "")
    return None


def search_notes(query: str, max_results: int = 4) -> list[dict[str, str]]:
    vault = get_notes_dir()
    tokens = [t for t in re.findall(r"[a-zA-ZÀ-ÿ0-9_]+", query.lower()) if len(t) >= 3]
    if not tokens:
        return []
    scored: list[tuple[int, Path, str]] = []
    for p in vault.glob("*.md"):
        if p.name == "SCHEMA.md":
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        low = txt.lower()
        hits = sum(1 for tok in tokens if tok in low)
        if hits > 0:
            scored.append((hits, p, txt))
    scored.sort(key=lambda item: item[0], reverse=True)
    results: list[dict[str, str]] = []
    for _hits, p, txt in scored[:max_results]:
        title = txt.splitlines()[0].lstrip("# ").strip() if txt else p.stem
        snippet = txt[:450].replace("\n", " ").strip()
        results.append({"title": title, "path": str(p), "snippet": snippet})
    return results


def query_notes_for_prompt(user_text: str) -> str:
    """Retorna um resumo compacto de notas relevantes se a pergunta mencionar estudos/notas/TCC."""
    low = user_text.lower()
    if not any(
        w in low
        for w in ("nota", "anot", "resum", "estudo", "tcc", "revis", "matéria", "materia", "seminário", "seminario", "prova")
    ):
        return ""
    matches = search_notes(user_text, max_results=2)
    if not matches:
        return ""
    parts = [f"- {m['title']}: {m['snippet'][:220]}" for m in matches]
    return "Notas salvas (AliciaNotas):\n" + "\n".join(parts)
