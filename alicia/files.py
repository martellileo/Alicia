"""
Módulo de Acesso aos Arquivos do Usuário para a Cleo.

Permite que a Cleo:
1. Liste pastas do usuário (/home/martelli, Downloads, Documentos, .config, etc.)
2. Busque arquivos pelo nome no computador do usuário.
3. Leia o conteúdo de arquivos de texto/código solicitados no chat.
4. Prepare ações de criação/escrita de arquivos (com confirmação do usuário).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


HOME_DIR = Path.home()

# Mapeamento de apelidos comuns de pastas em português/inglês
FOLDER_ALIASES: dict[str, Path] = {
    "home": HOME_DIR,
    "inicio": HOME_DIR,
    "início": HOME_DIR,
    "downloads": HOME_DIR / "Downloads",
    "download": HOME_DIR / "Downloads",
    "documentos": HOME_DIR / "Documentos",
    "documents": HOME_DIR / "Documents",
    "desktop": HOME_DIR / "Área de Trabalho",
    "area de trabalho": HOME_DIR / "Área de Trabalho",
    "área de trabalho": HOME_DIR / "Área de Trabalho",
    "imagens": HOME_DIR / "Imagens",
    "pictures": HOME_DIR / "Pictures",
    "pasta alicia": HOME_DIR / "Alicia",
    "pasta da alicia": HOME_DIR / "Alicia",
    "config": HOME_DIR / ".config",
    "hypr": HOME_DIR / ".config" / "hypr",
    "hyprland": HOME_DIR / ".config" / "hypr",
}


def resolve_user_path(raw_path: str) -> Path | None:
    """Resolve um caminho ou nome de pasta citado pelo usuário."""
    cleaned = raw_path.strip().strip("'\"`.,;:?!")
    if not cleaned:
        return None
    if cleaned.startswith("~"):
        p = Path(os.path.expanduser(cleaned))
        if p.exists():
            return p
    if cleaned.startswith("/"):
        p = Path(cleaned)
        if p.exists():
            return p

    lower = cleaned.lower()
    if lower in FOLDER_ALIASES and FOLDER_ALIASES[lower].exists():
        return FOLDER_ALIASES[lower]

    candidate = HOME_DIR / cleaned
    if candidate.exists():
        return candidate

    candidate_alicia = HOME_DIR / "Alicia" / cleaned
    if candidate_alicia.exists():
        return candidate_alicia

    return None


def list_directory_summary(directory: Path, max_items: int = 25) -> str:
    """Retorna uma listagem limpa e compacta dos arquivos de uma pasta."""
    try:
        items = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except Exception as exc:
        return f"Erro ao ler diretório {directory}: {exc}"

    lines: list[str] = []
    for item in items[:max_items]:
        prefix = "[DIR]" if item.is_dir() else "[ARQ]"
        lines.append(f"{prefix} {item.name}")

    more = f"\n... (+{len(items) - max_items} itens)" if len(items) > max_items else ""
    if not lines:
        return f"A pasta {directory} está vazia."
    return f"Conteúdo de {directory} ({len(items)} itens):\n" + "\n".join(lines) + more


def _extract_docx_text(file_path: Path) -> str:
    """Extrai texto limpo de arquivos .docx sem dependências externas."""
    with zipfile.ZipFile(file_path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paras: list[str] = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            paras.append(line)
    return "\n".join(paras)


def _pdf_page_count(file_path: Path) -> int | None:
    if not shutil.which("pdfinfo"):
        return None
    try:
        res = subprocess.run(["pdfinfo", str(file_path)], capture_output=True, text=True, timeout=3.0)
        m = re.search(r"Pages:\s*(\d+)", res.stdout or "")
        return int(m.group(1)) if m else None
    except Exception:
        return None


def read_file_snippet(
    file_path: Path,
    max_chars: int = 2500,
    page_start: int | None = None,
    page_end: int | None = None,
) -> str:
    """Lê texto de arquivos comuns, .docx ou extrai texto de PDFs (inclusive por intervalo de páginas)."""
    try:
        if file_path.stat().st_size > 15_000_000:
            return f"Arquivo {file_path} é muito grande ({file_path.stat().st_size} bytes)."
        ext = file_path.suffix.lower()
        if ext == ".docx":
            content = _extract_docx_text(file_path).strip()
            if not content:
                return f"Documento .docx {file_path} está vazio."
            limit = max(max_chars, 8000)
            if len(content) > limit:
                content = content[:limit] + "\n... [truncado]"
            return f"Conteúdo extraído do DOCX {file_path}:\n{content}"
        if ext == ".pdf":
            if not shutil.which("pdftotext"):
                return f"Arquivo PDF {file_path}, mas 'pdftotext' não está instalado para extrair texto."
            cmd = ["pdftotext"]
            if page_start is not None and page_start >= 1:
                cmd.extend(["-f", str(page_start)])
            if page_end is not None and page_end >= 1:
                cmd.extend(["-l", str(page_end)])
            cmd.extend([str(file_path), "-"])
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=8.0)
            content = (res.stdout or "").strip()
            if not content:
                return f"PDF {file_path} sem texto extraível nessa faixa (pode ser imagem/escaneado)."
            limit = max(max_chars, 8000)
            total_pages = _pdf_page_count(file_path)
            if len(content) > limit:
                pg_hint = f" (total: {total_pages} págs; use page_start/page_end)" if total_pages else ""
                content = content[:limit] + f"\n... [truncado{pg_hint}]"
            page_tag = f" [págs {page_start or 1}–{page_end or (total_pages or '?')}]" if (page_start or page_end or total_pages) else ""
            return f"Conteúdo extraído do PDF {file_path}{page_tag}:\n{content}"
        content = file_path.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            content = content[:max_chars] + "\n... [truncado]"
        return f"Conteúdo do arquivo {file_path}:\n{content}"
    except Exception as exc:
        return f"Não foi possível ler {file_path}: {exc}"


def search_files_in_home(keyword: str, max_results: int = 10) -> list[Path]:
    """Busca rápida por nome de arquivo/pasta dentro do diretório do usuário (até nível 3)."""
    kw = keyword.lower().strip()
    matches: list[Path] = []
    skip_dirs = {".cache", ".local", ".npm", ".cargo", ".venv", "node_modules", "__pycache__", ".git"}

    def _walk(current: Path, depth: int) -> None:
        if depth > 3 or len(matches) >= max_results:
            return
        try:
            for entry in current.iterdir():
                if entry.name.startswith(".") and entry.name not in (".config", ".claude", ".gemini"):
                    continue
                if entry.name in skip_dirs:
                    continue
                if kw in entry.name.lower():
                    matches.append(entry)
                    if len(matches) >= max_results:
                        return
                if entry.is_dir():
                    _walk(entry, depth + 1)
        except PermissionError:
            pass
        except OSError:
            pass

    _walk(HOME_DIR, 1)
    return matches


def build_file_context_for_query(user_text: str) -> str:
    """
    Analisa a mensagem do usuário e, se envolver arquivos/pastas do computador,
    coleta automaticamente os dados reais do sistema de arquivos para a IA.
    """
    lower = user_text.lower()
    file_trigger_words = [
        "arquivo", "arquivos", "pasta", "pastas", "diretório", "diretorio",
        "downloads", "download", "baixei", "pdf", "docx", "documentos", "ler ", "lê ", "leia", "listar", "lista",
        "o que tem na", "o que tem no", "o que tem em", "meus arquivos",
        "minhas pastas", "onde está", "onde esta", "procura", "acha",
        "~/", "/home/", ".py", ".conf", ".lua", ".txt", ".md", ".json", ".pdf", ".docx"
    ]
    if not any(w in lower for w in file_trigger_words):
        return ""

    collected: list[str] = []

    # 1. Procura caminhos explícitos na frase (ex: ~/..., /home/..., main.py)
    tokens = re.findall(r"[~/a-zA-Z0-9_.\-]+", user_text)
    ignore_words = {
        "oi", "ola", "olá", "alicia", "cleo", "leo", "léo", "eu", "me", "na",
        "no", "da", "do", "de", "em", "um", "uma", "que", "tem", "como", "para", "por"
    }
    for tok in tokens:
        if len(tok) < 2 or tok.lower() in ignore_words:
            continue
        resolved = resolve_user_path(tok)
        if resolved is not None:
            if resolved.is_dir():
                collected.append(list_directory_summary(resolved))
            elif resolved.is_file():
                collected.append(read_file_snippet(resolved))

    # 2. Se perguntou "o que tem na minha home / arquivos / pastas" e nada específico bateu
    if not collected:
        for alias_key, alias_path in FOLDER_ALIASES.items():
            if alias_key in lower and alias_path.exists():
                if alias_path.is_dir():
                    collected.append(list_directory_summary(alias_path))
                break

    # 3. Se pediu para procurar/achar algo ou mencionou um nome de arquivo
    if not collected and any(w in lower for w in ["acha", "procura", "onde", "arquivo", "pasta", "tem"]):
        for tok in reversed(tokens):
            if len(tok) >= 3 and tok.lower() not in {"arquivo", "arquivos", "pasta", "pastas", "minha", "meus", "onde", "está", "esta", "tem", "que", "acha", "procura"}:
                found = search_files_in_home(tok)
                if found:
                    collected.append(
                        f"Arquivos/pastas encontrados para '{tok}':\n"
                        + "\n".join(f"- {p}" for p in found)
                    )
                    if len(found) == 1 and found[0].is_file():
                        collected.append(read_file_snippet(found[0]))
                    elif len(found) == 1 and found[0].is_dir():
                        collected.append(list_directory_summary(found[0]))
                    break

    # Fallback: se falou "baixei" sem pasta, lista Downloads; se falou "meus arquivos", mostra /home/martelli
    if not collected and "baixei" in lower and (HOME_DIR / "Downloads").exists():
        collected.append(list_directory_summary(HOME_DIR / "Downloads"))
    elif not collected and any(w in lower for w in ["meus arquivos", "minhas pastas", "meu computador"]):
        collected.append(list_directory_summary(HOME_DIR))

    return "\n\n".join(collected[:2])


def parse_file_action_request(user_text: str) -> dict[str, Any] | None:
    """
    Detecta se o usuário pediu explicitamente para criar/salvar um arquivo
    (ex: 'cria um arquivo nota.txt com ...') para disparar confirmação na Cleo.
    """
    pattern = re.compile(
        r"(?:cria|criar|crie|salva|salvar|salve|escreve|escreva)\s+(?:um\s+)?arquivo\s+([^\s:]+)(?:\s+com\s+(?:o\s+texto\s+|o\s+conte[uú]do\s+)?(.+))?",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(user_text.strip())
    if not match:
        return None

    raw_name = match.group(1).strip("'\"`")
    content = (match.group(2) or "Criado pela Alicia.\n").strip().strip("'\"`")
    if raw_name.startswith("~/"):
        target_path = Path(os.path.expanduser(raw_name))
    elif raw_name.startswith("/"):
        target_path = Path(raw_name)
    else:
        target_path = HOME_DIR / raw_name

    return {
        "source": "Alicia",
        "title": f"Criar arquivo: {target_path.name}",
        "description": f"Caminho: {target_path}\nConteúdo: {content[:80]}",
        "action_type": "write_file",
        "target_path": str(target_path),
        "content": content,
    }
