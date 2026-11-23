"""
Regras explícitas do usuário ("Como eu gosto") persistidas em data/user_rules.json.
"""

from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
RULES_FILE = DATA_DIR / "user_rules.json"


def load_rules(path: Path = RULES_FILE) -> list[str]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception:
        pass
    return []


def save_rules(rules: list[str], path: Path = RULES_FILE) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        clean = [r.strip() for r in rules if r.strip()]
        path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def add_rule(text: str, path: Path = RULES_FILE) -> list[str]:
    clean = text.strip()
    rules = load_rules(path)
    if clean and clean not in rules:
        rules.append(clean)
        save_rules(rules, path)
    return rules


def remove_rule(idx: int, path: Path = RULES_FILE) -> list[str]:
    rules = load_rules(path)
    if 0 <= idx < len(rules):
        rules.pop(idx)
        save_rules(rules, path)
    return rules


def rules_for_prompt(path: Path = RULES_FILE) -> str:
    rules = load_rules(path)
    if not rules:
        return ""
    joined = " | ".join(rules[-8:])
    return f" Regras fixas do Léo: {joined}."
