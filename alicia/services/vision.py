"""
Serviço de Visão de Tela (Multimodal) da Alicia.

Captura a tela via `grim` (Wayland/Hyprland) e envia para a API nativa do
Google Gemini (`generateContent`) para diagnosticar erros, ler código ou
descrever o que está na tela do Léo.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unicodedata
import urllib.request

VISION_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.5-flash",
)


def _strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )


def wants_screen_vision(user_text: str) -> bool:
    """Detecta se o usuário pediu para a Alicia olhar/analisar a tela atual."""
    norm = _strip_accents(user_text.strip().lower())
    triggers = (
        "olha minha tela",
        "olha a tela",
        "olhe a tela",
        "olhe minha tela",
        "veja minha tela",
        "ve minha tela",
        "le minha tela",
        "ler minha tela",
        "analisa minha tela",
        "analise minha tela",
        "o que tem na minha tela",
        "o que esta na tela",
        "o que ta na tela",
        "olha esse erro",
        "olha essa tela",
        "printa e analisa",
        "tira print e analisa",
    )
    return any(t in norm for t in triggers)


def capture_screen() -> tuple[bytes, str] | None:
    """Captura a tela inteira via `grim` e retorna `(bytes, mime_type)`."""
    if not shutil.which("grim"):
        return None

    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        res = subprocess.run(
            ["grim", "-t", "jpeg", "-q", "85", str(tmp_path)],
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        if res.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
            return tmp_path.read_bytes(), "image/jpeg"

        # Fallback para PNG caso a versão do grim não suporte jpeg
        png_path = tmp_path.with_suffix(".png")
        res2 = subprocess.run(
            ["grim", "-t", "png", str(png_path)],
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        if res2.returncode == 0 and png_path.exists() and png_path.stat().st_size > 0:
            data = png_path.read_bytes()
            png_path.unlink(missing_ok=True)
            return data, "image/png"
    except Exception:
        pass
    finally:
        tmp_path.unlink(missing_ok=True)
    return None


def analyze_screen_with_gemini(
    image_bytes: bytes,
    mime_type: str,
    user_prompt: str,
    api_key: str,
    system_hint: str = "",
) -> tuple[str | None, str]:
    """
    Envia a captura de tela + pergunta para a API multimodal do Gemini.
    Retorna `(resposta, modelo_usado)`.
    """
    if not api_key:
        return None, ""

    b64 = base64.b64encode(image_bytes).decode("ascii")
    prompt = (
        f"{system_hint}\n\n" if system_hint else ""
    ) + (
        f"Você é a Alicia, assistente do Léo no Arch Linux / Hyprland. "
        f"Analise a captura de tela anexada e responda em português (PT-BR) de forma objetiva e útil.\n"
        f"Pedido do Léo: {user_prompt}"
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": mime_type, "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900},
    }
    raw_body = json.dumps(payload).encode("utf-8")

    for model in VISION_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(
            url,
            data=raw_body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=25.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cands = data.get("candidates") or []
                if not cands:
                    continue
                parts = (cands[0].get("content") or {}).get("parts") or []
                txt = "".join(p.get("text", "") for p in parts).strip()
                if txt:
                    return txt, f"Gemini Vision ({model})"
        except Exception:
            continue

    return None, ""
