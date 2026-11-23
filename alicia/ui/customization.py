"""
Módulo de personalização visual da Alicia: fantasias (moletons/capuzes), cores do corpo,
cor do selo de status e acessórios (óculos, blush permanente, brilhos).

Persistência em `data/appearance.json`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from typing import Callable

import cairo

TAU = math.tau

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
APPEARANCE_FILE = DATA_DIR / "appearance.json"


def _squircle_path(
    cr: cairo.Context, cx: float, cy: float, a: float, b: float, n: float = 3.3, steps: int = 56
) -> None:
    e = 2.0 / n
    for i in range(steps):
        th = TAU * i / steps
        c, s = math.cos(th), math.sin(th)
        x = cx + a * math.copysign(abs(c) ** e, c)
        y = cy + b * math.copysign(abs(s) ** e, s)
        if i == 0:
            cr.move_to(x, y)
        else:
            cr.line_to(x, y)
    cr.close_path()


@dataclass
class AppearanceConfig:
    costume: str = "gengar"
    body_theme: str = "marshmallow"
    badge_color: str = "auto"
    glasses: bool = False
    always_blush: bool = False
    sparkles: bool = False


@dataclass(frozen=True)
class CostumeSpec:
    id: str
    name: str
    description: str
    tag: str


COSTUMES: dict[str, CostumeSpec] = {
    "none": CostumeSpec(
        id="none",
        name="Clássica",
        description="Visual marshmallow original sem fantasia.",
        tag="Padrão",
    ),
    "gengar": CostumeSpec(
        id="gengar",
        name="Moletom do Gengar",
        description="Capuz roxo com orelhas pontudas, topete, olhos vermelhos e sorriso na gola.",
        tag="Pokémon",
    ),
    "neko": CostumeSpec(
        id="neko",
        name="Capuz Neko",
        description="Moletom escuro com orelhinhas de gato e guizo dourado na gola.",
        tag="Fofo",
    ),
}

# Cada tema define 5 paradas de cor (topo -> base) do gradiente do corpo
BODY_THEMES: dict[str, tuple[str, tuple[tuple[float, float, float], ...]]] = {
    "marshmallow": (
        "Marshmallow (Clássico)",
        (
            (1.00, 1.00, 1.00),
            (0.95, 0.96, 0.985),
            (0.84, 0.875, 0.94),
            (0.90, 0.925, 0.975),
            (0.78, 0.82, 0.90),
        ),
    ),
    "lavender": (
        "Lavanda Suave",
        (
            (0.98, 0.96, 1.00),
            (0.93, 0.89, 0.98),
            (0.84, 0.78, 0.94),
            (0.89, 0.84, 0.97),
            (0.76, 0.69, 0.89),
        ),
    ),
    "strawberry": (
        "Morango Pastel",
        (
            (1.00, 0.97, 0.98),
            (0.99, 0.90, 0.93),
            (0.95, 0.80, 0.86),
            (0.97, 0.85, 0.90),
            (0.90, 0.71, 0.79),
        ),
    ),
    "mint": (
        "Menta Refrescante",
        (
            (0.96, 1.00, 0.98),
            (0.88, 0.97, 0.93),
            (0.77, 0.91, 0.85),
            (0.83, 0.94, 0.89),
            (0.68, 0.85, 0.78),
        ),
    ),
    "peach": (
        "Pêssego Cremoso",
        (
            (1.00, 0.98, 0.95),
            (0.99, 0.92, 0.86),
            (0.95, 0.84, 0.75),
            (0.97, 0.88, 0.80),
            (0.90, 0.76, 0.65),
        ),
    ),
}

BADGE_COLORS: dict[str, tuple[str, tuple[float, float, float] | None]] = {
    "auto": ("Dinâmico (por humor)", None),
    "blue": ("Azul Clássico", (0.23, 0.51, 0.96)),
    "purple": ("Roxo Gengar", (0.56, 0.36, 0.90)),
    "pink": ("Rosa Suave", (0.96, 0.47, 0.64)),
    "emerald": ("Esmeralda", (0.20, 0.78, 0.56)),
    "amber": ("Âmbar", (0.96, 0.64, 0.24)),
}


def load_appearance() -> AppearanceConfig:
    if not APPEARANCE_FILE.exists():
        cfg = AppearanceConfig()
        save_appearance(cfg)
        return cfg
    try:
        raw = json.loads(APPEARANCE_FILE.read_text(encoding="utf-8"))
        return AppearanceConfig(
            costume=raw.get("costume", "gengar") if raw.get("costume") in COSTUMES else "gengar",
            body_theme=raw.get("body_theme", "marshmallow") if raw.get("body_theme") in BODY_THEMES else "marshmallow",
            badge_color=raw.get("badge_color", "auto") if raw.get("badge_color") in BADGE_COLORS else "auto",
            glasses=bool(raw.get("glasses", False)),
            always_blush=bool(raw.get("always_blush", False)),
            sparkles=bool(raw.get("sparkles", False)),
        )
    except Exception:
        return AppearanceConfig()


def save_appearance(cfg: AppearanceConfig) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        APPEARANCE_FILE.write_text(
            json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


# --- Renderizadores de Fantasias ----------------------------------------------

def _gengar_back(cr: cairo.Context, bw: float, bh: float, mid: float, compact: bool) -> None:
    a, b = bw / 2.0, bh / 2.0
    ps = 0.42 if compact else 1.0

    # 1. Orelhas pontudas do Gengar
    for side in (-1, 1):
        cr.save()
        cr.move_to(side * a * 0.48, -bh * (0.96 + 0.04 * ps))
        cr.curve_to(
            side * a * (0.76 + 0.08 * ps),
            -bh * (1.04 + 0.18 * ps),
            side * a * (0.98 + 0.12 * ps),
            -bh * (1.08 + 0.22 * ps),
            side * a * (1.02 + 0.14 * ps),
            -bh * (1.06 + 0.22 * ps),
        )
        cr.curve_to(
            side * a * (1.05 + 0.08 * ps),
            -bh * (0.92 + 0.10 * ps),
            side * a * (1.04 + 0.04 * ps),
            -bh * 0.78,
            side * a * 0.96,
            -bh * 0.62,
        )
        cr.close_path()
        ear_grad = cairo.LinearGradient(0, -bh * 1.3, 0, -bh * 0.6)
        ear_grad.add_color_stop_rgb(0.0, 0.52, 0.36, 0.76)
        ear_grad.add_color_stop_rgb(1.0, 0.36, 0.22, 0.58)
        cr.set_source(ear_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.16, 0.08, 0.28, 0.75)
        cr.set_line_width(max(bh * 0.022, 0.8))
        cr.stroke()

        # Detalhe interno da orelha
        if not compact:
            cr.move_to(side * a * 0.62, -bh * 0.94)
            cr.line_to(side * a * 1.02, -bh * 1.16)
            cr.line_to(side * a * 0.94, -bh * 0.78)
            cr.close_path()
            cr.set_source_rgba(0.24, 0.12, 0.42, 0.55)
            cr.fill()
        cr.restore()

    # 2. Topete de 3 espinhos no topo do capuz
    cr.save()
    spikes = [
        (-a * 0.32, -bh * (0.98 + 0.04 * ps), -a * 0.25, -bh * (1.06 + 0.16 * ps), -a * 0.10, -bh * (1.00 + 0.06 * ps)),
        (-a * 0.12, -bh * (1.00 + 0.06 * ps), 0.0, -bh * (1.08 + 0.21 * ps), a * 0.12, -bh * (1.00 + 0.06 * ps)),
        (a * 0.10, -bh * (1.00 + 0.06 * ps), a * 0.25, -bh * (1.06 + 0.16 * ps), a * 0.32, -bh * (0.98 + 0.04 * ps)),
    ]
    for x0, y0, xt, yt, x1, y1 in spikes:
        cr.move_to(x0, y0)
        cr.line_to(xt, yt)
        cr.line_to(x1, y1)
        cr.close_path()
        cr.set_source_rgb(0.45, 0.30, 0.69)
        cr.fill_preserve()
        cr.set_source_rgba(0.16, 0.08, 0.28, 0.75)
        cr.set_line_width(max(bh * 0.02, 0.8))
        cr.stroke()
    cr.restore()

    # 3. Manguinhas fofinhas do moletom nas laterais inferiores
    if not compact:
        for side in (-1, 1):
            cr.save()
            cr.translate(side * a * 1.05, -bh * 0.16)
            cr.rotate(side * 0.38)
            _squircle_path(cr, 0.0, 0.0, a * 0.18, bh * 0.14, n=2.8, steps=28)
            cr.set_source_rgb(0.34, 0.21, 0.55)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.08, 0.28, 0.75)
            cr.set_line_width(max(bh * 0.022, 0.9))
            cr.stroke()
            cr.restore()

    # 4. Casca externa do capuz/moletom roxo
    a_hood = a * (1.08 + 0.10 * ps)
    b_hood = b * (1.07 + 0.13 * ps)
    hood_mid = mid - bh * (0.015 * ps)
    _squircle_path(cr, 0.0, hood_mid, a_hood, b_hood, n=3.3)
    hood_grad = cairo.LinearGradient(0, hood_mid - b_hood, 0, hood_mid + b_hood)
    hood_grad.add_color_stop_rgb(0.00, 0.50, 0.36, 0.75)
    hood_grad.add_color_stop_rgb(0.55, 0.39, 0.25, 0.62)
    hood_grad.add_color_stop_rgb(1.00, 0.26, 0.15, 0.45)
    cr.set_source(hood_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.16, 0.08, 0.28, 0.80)
    cr.set_line_width(max(bh * 0.024, 0.9))
    cr.stroke()


def _gengar_front(cr: cairo.Context, bw: float, bh: float, mid: float, compact: bool) -> None:
    a, b = bw / 2.0, bh / 2.0
    ps = 0.42 if compact else 1.0

    # Sombra interna suave da borda do capuz ao redor do rosto da Alicia
    cr.save()
    _squircle_path(cr, 0.0, mid, a * 0.99, b * 0.99, n=3.3)
    cr.set_source_rgba(0.16, 0.08, 0.30, 0.38 if not compact else 0.25)
    cr.set_line_width(max(bh * (0.055 if not compact else 0.04), 1.0))
    cr.stroke()
    cr.restore()

    # Aba superior do capuz (testa do Gengar acima do rosto, sem corte reto)
    a_hood = a * (1.08 + 0.10 * ps)
    b_hood = b * (1.07 + 0.13 * ps)
    hood_mid = mid - bh * (0.015 * ps)

    cr.save()
    cr.move_to(-a * 0.96, -bh * (0.82 if not compact else 0.88))
    cr.curve_to(
        -a * 0.45,
        -bh * (0.92 if not compact else 0.94),
        a * 0.45,
        -bh * (0.92 if not compact else 0.94),
        a * 0.96,
        -bh * (0.82 if not compact else 0.88),
    )
    cr.line_to(a_hood, hood_mid - b_hood * 1.02)
    cr.line_to(-a_hood, hood_mid - b_hood * 1.02)
    cr.close_path()
    cr.clip()
    _squircle_path(cr, 0.0, hood_mid, a_hood, b_hood, n=3.3)
    top_grad = cairo.LinearGradient(0, hood_mid - b_hood, 0, -bh * 0.80)
    top_grad.add_color_stop_rgb(0.0, 0.50, 0.36, 0.75)
    top_grad.add_color_stop_rgb(1.0, 0.40, 0.26, 0.63)
    cr.set_source(top_grad)
    cr.fill()
    cr.restore()

    # Linha da costura da aba do capuz na testa
    cr.save()
    cr.move_to(-a * 0.92, -bh * (0.83 if not compact else 0.88))
    cr.curve_to(
        -a * 0.40,
        -bh * (0.92 if not compact else 0.94),
        a * 0.40,
        -bh * (0.92 if not compact else 0.94),
        a * 0.92,
        -bh * (0.83 if not compact else 0.88),
    )
    cr.set_source_rgba(0.18, 0.09, 0.32, 0.55)
    cr.set_line_width(max(bh * 0.02, 0.8))
    cr.stroke()
    cr.restore()

    # Olhos vermelhos inclinados do Gengar na testa do capuz
    if not compact:
        for side in (-1, 1):
            cr.save()
            ex = side * a * 0.34
            ey = -bh * 0.98
            cr.move_to(ex - side * a * 0.14, ey - bh * 0.03)
            cr.line_to(ex + side * a * 0.18, ey - bh * 0.09)
            cr.curve_to(
                ex + side * a * 0.16,
                ey + bh * 0.03,
                ex - side * a * 0.04,
                ey + bh * 0.05,
                ex - side * a * 0.14,
                ey - bh * 0.03,
            )
            cr.close_path()
            cr.set_source_rgb(0.94, 0.22, 0.28)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.05, 0.18, 0.8)
            cr.set_line_width(max(bh * 0.015, 0.7))
            cr.stroke()

            # Pupila escura do Gengar
            cr.arc(ex + side * a * 0.02, ey - bh * 0.03, max(bh * 0.018, 1.0), 0, TAU)
            cr.set_source_rgb(0.10, 0.04, 0.12)
            cr.fill()
            cr.restore()

    # Gola inferior do moletom + sorriso clássico de dentes do Gengar
    if not compact:
        cr.save()
        cr.move_to(-a * 0.96, -bh * 0.11)
        cr.curve_to(-a * 0.45, -bh * 0.02, a * 0.45, -bh * 0.02, a * 0.96, -bh * 0.11)
        cr.curve_to(a * 0.92, bh * 0.07, a * 0.48, bh * 0.13, 0.0, bh * 0.13)
        cr.curve_to(-a * 0.48, bh * 0.13, -a * 0.92, bh * 0.07, -a * 0.96, -bh * 0.11)
        cr.close_path()
        collar_grad = cairo.LinearGradient(0, -bh * 0.10, 0, bh * 0.13)
        collar_grad.add_color_stop_rgb(0.0, 0.36, 0.22, 0.58)
        collar_grad.add_color_stop_rgb(1.0, 0.25, 0.14, 0.44)
        cr.set_source(collar_grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.16, 0.08, 0.28, 0.8)
        cr.set_line_width(max(bh * 0.022, 0.9))
        cr.stroke()

        # Sorriso branco largo com divisórias de dentes
        cr.move_to(-a * 0.46, -bh * 0.01)
        cr.curve_to(-a * 0.20, bh * 0.03, a * 0.20, bh * 0.03, a * 0.46, -bh * 0.01)
        cr.curve_to(a * 0.28, bh * 0.095, -a * 0.28, bh * 0.095, -a * 0.46, -bh * 0.01)
        cr.close_path()
        cr.set_source_rgb(0.97, 0.97, 0.99)
        cr.fill_preserve()
        cr.set_source_rgba(0.16, 0.08, 0.28, 0.85)
        cr.set_line_width(max(bh * 0.015, 0.75))
        cr.stroke()

        # Divisórias dos dentes
        for tx in (-0.24, -0.08, 0.08, 0.24):
            x_pos = a * tx
            y_top = bh * (0.012 if abs(tx) < 0.15 else 0.004)
            y_bot = bh * (0.072 if abs(tx) < 0.15 else 0.060)
            cr.move_to(x_pos, y_top)
            cr.line_to(x_pos, y_bot)
            cr.stroke()
        cr.restore()


def _neko_back(cr: cairo.Context, bw: float, bh: float, mid: float, compact: bool) -> None:
    a, b = bw / 2.0, bh / 2.0
    ps = 0.42 if compact else 1.0

    # Orelhinhas de gato
    for side in (-1, 1):
        cr.save()
        cr.move_to(side * a * 0.46, -bh * (0.96 + 0.04 * ps))
        cr.line_to(side * a * (0.94 + 0.10 * ps), -bh * (1.10 + 0.24 * ps))
        cr.line_to(side * a * 0.98, -bh * 0.66)
        cr.close_path()
        cr.set_source_rgb(0.20, 0.22, 0.30)
        cr.fill_preserve()
        cr.set_source_rgba(0.08, 0.09, 0.14, 0.8)
        cr.set_line_width(max(bh * 0.02, 0.8))
        cr.stroke()

        if not compact:
            cr.move_to(side * a * 0.58, -bh * 0.94)
            cr.line_to(side * a * 0.94, -bh * 1.22)
            cr.line_to(side * a * 0.90, -bh * 0.78)
            cr.close_path()
            cr.set_source_rgb(0.96, 0.60, 0.72)
            cr.fill()
        cr.restore()

    # Capuz escuro aconchegante
    a_hood = a * (1.07 + 0.09 * ps)
    b_hood = b * (1.06 + 0.11 * ps)
    hood_mid = mid - bh * (0.015 * ps)
    _squircle_path(cr, 0.0, hood_mid, a_hood, b_hood, n=3.3)
    grad = cairo.LinearGradient(0, hood_mid - b_hood, 0, hood_mid + b_hood)
    grad.add_color_stop_rgb(0.0, 0.24, 0.27, 0.36)
    grad.add_color_stop_rgb(1.0, 0.14, 0.16, 0.23)
    cr.set_source(grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.08, 0.09, 0.14, 0.8)
    cr.set_line_width(max(bh * 0.022, 0.8))
    cr.stroke()


def _neko_front(cr: cairo.Context, bw: float, bh: float, mid: float, compact: bool) -> None:
    a, b = bw / 2.0, bh / 2.0
    cr.save()
    _squircle_path(cr, 0.0, mid, a * 0.99, b * 0.99, n=3.3)
    cr.set_source_rgba(0.08, 0.09, 0.14, 0.35 if not compact else 0.22)
    cr.set_line_width(max(bh * 0.05, 1.0))
    cr.stroke()
    cr.restore()

    if not compact:
        # Coleira rosa + guizo dourado
        cr.save()
        cr.move_to(-a * 0.72, -bh * 0.04)
        cr.curve_to(-a * 0.30, bh * 0.06, a * 0.30, bh * 0.06, a * 0.72, -bh * 0.04)
        cr.set_source_rgb(0.94, 0.45, 0.62)
        cr.set_line_width(max(bh * 0.055, 2.0))
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.stroke()

        r_bell = max(bh * 0.065, 2.5)
        cr.arc(0.0, bh * 0.045, r_bell, 0.0, TAU)
        cr.set_source_rgb(0.98, 0.80, 0.28)
        cr.fill_preserve()
        cr.set_source_rgba(0.55, 0.38, 0.08, 0.85)
        cr.set_line_width(max(bh * 0.015, 0.8))
        cr.stroke()
        cr.restore()


_BACK_RENDERERS: dict[str, Callable[[cairo.Context, float, float, float, bool], None]] = {
    "gengar": _gengar_back,
    "neko": _neko_back,
}

_FRONT_RENDERERS: dict[str, Callable[[cairo.Context, float, float, float, bool], None]] = {
    "gengar": _gengar_front,
    "neko": _neko_front,
}


def draw_costume_back(cr: cairo.Context, costume_id: str, bw: float, bh: float, mid: float, compact: bool) -> None:
    fn = _BACK_RENDERERS.get(costume_id)
    if fn is not None:
        fn(cr, bw, bh, mid, compact)


def draw_costume_front(cr: cairo.Context, costume_id: str, bw: float, bh: float, mid: float, compact: bool) -> None:
    fn = _FRONT_RENDERERS.get(costume_id)
    if fn is not None:
        fn(cr, bw, bh, mid, compact)


def draw_glasses(
    cr: cairo.Context, ex_off: float, ey: float, gx: float, gy: float, bw: float, bh: float
) -> None:
    r = max(bw * 0.095, 3.2)
    lx = -ex_off + gx * 0.65
    rx = ex_off + gx * 0.65
    cy = ey + gy * 0.65

    cr.save()
    cr.set_line_width(max(bh * 0.025, 1.1))
    cr.set_source_rgba(0.14, 0.16, 0.24, 0.92)
    for cx_eye in (lx, rx):
        cr.arc(cx_eye, cy, r, 0.0, TAU)
        cr.stroke()
        cr.set_source_rgba(0.65, 0.82, 1.0, 0.14)
        cr.arc(cx_eye, cy, r * 0.92, 0.0, TAU)
        cr.fill()
        cr.set_source_rgba(0.14, 0.16, 0.24, 0.92)

    # Ponte dos óculos
    cr.move_to(lx + r, cy)
    cr.curve_to(0.0, cy - r * 0.28, 0.0, cy - r * 0.28, rx - r, cy)
    cr.stroke()
    cr.restore()


def draw_sparkles(cr: cairo.Context, top_x: float, top_y: float, bw: float, bh: float, t: float) -> None:
    pts = (
        (-0.56, 0.12, 0.0),
        (0.58, 0.20, 2.1),
        (0.46, -0.08, 4.2),
    )
    cr.save()
    for ox, oy, phase in pts:
        pulse = 0.5 + 0.5 * math.sin(t * 3.2 + phase)
        s = bh * (0.045 + 0.03 * pulse)
        px = top_x + bw * ox
        py = top_y + bh * oy - pulse * bh * 0.03
        cr.set_source_rgba(1.0, 0.90, 0.48, 0.35 + 0.6 * pulse)
        cr.move_to(px, py - s)
        cr.line_to(px + s * 0.28, py - s * 0.28)
        cr.line_to(px + s, py)
        cr.line_to(px + s * 0.28, py + s * 0.28)
        cr.line_to(px, py + s)
        cr.line_to(px - s * 0.28, py + s * 0.28)
        cr.line_to(px - s, py)
        cr.line_to(px - s * 0.28, py - s * 0.28)
        cr.close_path()
        cr.fill()
    cr.restore()


def draw_music_note(cr: cairo.Context, top_x: float, top_y: float, bw: float, bh: float, t: float) -> None:
    """Desenha uma notinha musical flutuante quando há música tocando no sistema."""
    bob = math.sin(t * 3.4) * bh * 0.04
    nx = top_x + bw * 0.56
    ny = top_y + bh * 0.14 + bob
    r = max(bh * 0.055, 2.2)

    cr.save()
    cr.set_source_rgba(0.58, 0.78, 1.0, 0.92)
    cr.arc(nx, ny + r * 1.8, r, 0.0, TAU)
    cr.fill()
    cr.set_line_width(max(r * 0.65, 1.4))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.move_to(nx + r * 0.75, ny + r * 1.7)
    cr.line_to(nx + r * 0.75, ny - r * 1.4)
    cr.line_to(nx + r * 2.1, ny - r * 0.8)
    cr.stroke()
    cr.restore()


def draw_focus_indicator(cr: cairo.Context, top_x: float, top_y: float, bw: float, bh: float, t: float) -> None:
    """Mãozinha ☝️ estilo meme nerd ao lado esquerdo do rosto durante modo foco/IDE."""
    bob = math.sin(t * 2.6) * bh * 0.018
    hx = top_x - bw * 0.56
    hy = top_y + bh * 0.64 + bob
    s = max(bh * 0.14, 5.0)

    cr.save()
    cr.translate(hx, hy)

    # Dedo indicador levantado (☝️)
    fw = s * 0.42
    fh = s * 1.95
    cr.save()
    cr.move_to(-fw * 0.5, 0.0)
    cr.line_to(-fw * 0.5, -fh)
    cr.arc(0.0, -fh, fw * 0.5, math.pi, TAU)
    cr.line_to(fw * 0.5, 0.0)
    cr.close_path()
    f_grad = cairo.LinearGradient(-fw, -fh, fw, 0)
    f_grad.add_color_stop_rgb(0.0, 1.00, 0.86, 0.36)
    f_grad.add_color_stop_rgb(1.0, 0.95, 0.68, 0.14)
    cr.set_source(f_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.26, 0.04, 0.85)
    cr.set_line_width(max(s * 0.11, 0.9))
    cr.stroke()
    cr.restore()

    # Palma arredondada
    cr.save()
    cr.translate(s * 0.10, s * 0.36)
    cr.scale(s * 0.72, s * 0.66)
    cr.arc(0.0, 0.0, 1.0, 0.0, TAU)
    cr.restore()
    p_grad = cairo.RadialGradient(-s * 0.1, s * 0.2, 0, s * 0.1, s * 0.36, s * 0.8)
    p_grad.add_color_stop_rgb(0.0, 1.00, 0.87, 0.38)
    p_grad.add_color_stop_rgb(1.0, 0.93, 0.64, 0.12)
    cr.set_source(p_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.26, 0.04, 0.85)
    cr.set_line_width(max(s * 0.11, 0.9))
    cr.stroke()

    # Dedinhos dobrados + polegar na frente da palma
    for ox, oy, rx, ry in (
        (s * 0.32, s * 0.08, s * 0.24, s * 0.18),
        (s * 0.42, s * 0.34, s * 0.24, s * 0.17),
        (-s * 0.20, s * 0.26, s * 0.28, s * 0.20),
    ):
        cr.save()
        cr.translate(ox, oy)
        cr.scale(rx, ry)
        cr.arc(0.0, 0.0, 1.0, 0.0, TAU)
        cr.restore()
        cr.set_source_rgb(0.99, 0.78, 0.24)
        cr.fill_preserve()
        cr.set_source_rgba(0.45, 0.26, 0.04, 0.80)
        cr.set_line_width(max(s * 0.09, 0.8))
        cr.stroke()

    cr.restore()


def draw_mini_fan(cr: cairo.Context, top_x: float, top_y: float, bw: float, bh: float, t: float) -> None:
    """Ventiladorzinho girando ao lado da Alicia quando o processador está quente em standby."""
    fx = top_x + bw * 0.62
    fy = top_y + bh * 0.54
    r = max(bh * 0.14, 5.5)

    cr.save()
    # Suporte / pezinho
    cr.set_source_rgba(0.48, 0.58, 0.72, 0.90)
    cr.set_line_width(max(r * 0.24, 1.5))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.move_to(fx, fy + r)
    cr.line_to(fx, fy + r * 1.55)
    cr.move_to(fx - r * 0.55, fy + r * 1.55)
    cr.line_to(fx + r * 0.55, fy + r * 1.55)
    cr.stroke()

    # Aro do ventilador
    cr.set_source_rgba(0.16, 0.20, 0.30, 0.85)
    cr.arc(fx, fy, r, 0.0, TAU)
    cr.fill()
    cr.set_source_rgba(0.60, 0.78, 0.98, 0.90)
    cr.set_line_width(max(r * 0.14, 1.1))
    cr.arc(fx, fy, r, 0.0, TAU)
    cr.stroke()

    # 3 pás girando
    cr.save()
    cr.translate(fx, fy)
    cr.rotate(t * 14.0)
    cr.set_source_rgba(0.55, 0.84, 1.0, 0.92)
    for k in range(3):
        cr.save()
        cr.rotate(k * TAU / 3.0)
        cr.scale(r * 0.26, r * 0.76)
        cr.arc(0.0, -0.55, 0.55, 0.0, TAU)
        cr.fill()
        cr.restore()
    cr.restore()

    # Centro
    cr.set_source_rgb(0.92, 0.96, 1.0)
    cr.arc(fx, fy, max(r * 0.20, 1.4), 0.0, TAU)
    cr.fill()

    # Risquinhos de vento soprando na direção da Alicia
    cr.set_source_rgba(0.68, 0.90, 1.0, 0.70)
    cr.set_line_width(max(r * 0.10, 1.0))
    phase = (t * 2.5) % 1.0
    for dy in (-r * 0.45, 0.0, r * 0.45):
        wx = fx - r * (1.25 + phase * 0.55)
        cr.move_to(wx, fy + dy)
        cr.line_to(wx - r * 0.45, fy + dy)
        cr.stroke()
    cr.restore()


def draw_cold_shiver(cr: cairo.Context, top_x: float, top_y: float, bw: float, bh: float, t: float) -> None:
    """Ondinhas azuladas de frio/tremor ao redor da Alicia em standby quando CPU está fria."""
    alpha = 0.55 + 0.30 * math.sin(t * 10.0)
    cr.save()
    cr.set_source_rgba(0.52, 0.86, 1.0, alpha)
    cr.set_line_width(max(bh * 0.022, 1.2))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for side in (-1, 1):
        bx = top_x + side * bw * 0.58
        by = top_y + bh * 0.48
        cr.move_to(bx, by - bh * 0.12)
        cr.curve_to(bx + side * bw * 0.04, by, bx + side * bw * 0.04, by, bx, by + bh * 0.12)
        cr.stroke()
    cr.restore()


def draw_sweat_drop(cr: cairo.Context, bw: float, bh: float, mid: float, t: float) -> None:
    """Gota de suor animada na lateral superior do rosto quando está com calor."""
    drop_y = mid - bh * 0.28 + ((t * 1.4) % 1.0) * bh * 0.05
    drop_x = bw * 0.34
    s = max(bh * 0.09, 3.5)

    cr.save()
    cr.move_to(drop_x, drop_y - s)
    cr.curve_to(drop_x + s * 0.72, drop_y + s * 0.15, drop_x + s * 0.65, drop_y + s * 0.95, drop_x, drop_y + s * 0.95)
    cr.curve_to(drop_x - s * 0.65, drop_y + s * 0.95, drop_x - s * 0.72, drop_y + s * 0.15, drop_x, drop_y - s)
    cr.close_path()

    grad = cairo.LinearGradient(drop_x, drop_y - s, drop_x, drop_y + s)
    grad.add_color_stop_rgba(0.0, 0.72, 0.94, 1.0, 0.95)
    grad.add_color_stop_rgba(1.0, 0.28, 0.68, 0.98, 0.95)
    cr.set_source(grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.14, 0.44, 0.78, 0.80)
    cr.set_line_width(max(s * 0.14, 0.9))
    cr.stroke()

    # Brilho da gota
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
    cr.arc(drop_x - s * 0.16, drop_y + s * 0.22, max(s * 0.16, 0.9), 0.0, TAU)
    cr.fill()
    cr.restore()
