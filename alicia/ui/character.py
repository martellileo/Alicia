"""
Personagem da Alicia — modelo de animação + renderização Cairo.

Identidade visual (baseada na referência):
- Corpo em forma de "squircle" macio (superelipse), branco com gradiente suave
  para um azul-acinzentado claro na base, como um marshmallow.
- Dois olhos pretos ovais pequenos, próximos ao centro.
- Selo azul no canto superior esquerdo com três pontos brancos (indicador de estado).

Arquitetura (fácil de estender):
- `Expression`: descreve uma expressão (formato dos olhos, abertura, olhar, squash,
  blush, cor de destaque, estilo dos pontos e duração).
- `EXPRESSIONS`: registro de expressões por nome. Para criar uma nova, basta
  adicionar uma entrada aqui (e, se precisar de um olho novo, um renderer em `EYE_RENDERERS`).
- `AliciaCharacter`: estado + física leve (molas) + comportamentos idle
  (respiração, piscar, olhar ao redor) + partículas (corações / impacto).
- `draw_status_dots`: desenha os três pontos animados (idle ↔ thinking com mistura suave).

Sem dependências novas: apenas `math`, `random` e `cairo` (já usado pelo GTK).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
import time
from typing import Callable

import cairo

from alicia.ui.customization import (
    BADGE_COLORS,
    BODY_THEMES,
    AppearanceConfig,
    draw_cold_shiver,
    draw_costume_back,
    draw_costume_front,
    draw_focus_indicator,
    draw_glasses,
    draw_mini_fan,
    draw_music_note,
    draw_sparkles,
    draw_sweat_drop,
    load_appearance,
)

TAU = math.tau

# --- Paleta -----------------------------------------------------------------
ACCENT_IDLE = (0.23, 0.51, 0.96)    # azul do selo (referência)
ACCENT_THINK = (0.42, 0.45, 0.98)   # azul-índigo enquanto pensa
ACCENT_HAPPY = (0.96, 0.47, 0.64)   # rosa suave no carinho
ACCENT_BONK = (0.98, 0.63, 0.28)    # laranja suave no bonk
ACCENT_ANGRY = (0.92, 0.24, 0.24)   # vermelho quando fica brava
EYE_COLOR = (0.05, 0.06, 0.08)
BLUSH_COLOR = (1.0, 0.56, 0.66)
PANEL_BG = (0.067, 0.075, 0.106)    # mesma cor do painel (anel "recortado" do selo)

BODY_ASPECT = 1.42  # largura / altura do corpo


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp3(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (_lerp(a[0], b[0], t), _lerp(a[1], b[1], t), _lerp(a[2], b[2], t))


def _smooth(dt: float, rate: float) -> float:
    """Fator de suavização exponencial independente de FPS."""
    return 1.0 - math.exp(-dt * rate)


class Spring:
    """Mola amortecida simples (semi-implícita) para movimentos orgânicos."""

    __slots__ = ("value", "velocity", "target", "stiffness", "damping")

    def __init__(self, value: float = 0.0, stiffness: float = 170.0, damping: float = 16.0) -> None:
        self.value = value
        self.velocity = 0.0
        self.target = value
        self.stiffness = stiffness
        self.damping = damping

    def step(self, dt: float) -> None:
        force = -self.stiffness * (self.value - self.target) - self.damping * self.velocity
        self.velocity += force * dt
        self.value += self.velocity * dt

    def kick(self, velocity: float) -> None:
        self.velocity += velocity

    @property
    def settled(self) -> bool:
        return abs(self.value - self.target) < 1e-3 and abs(self.velocity) < 1e-3


# --- Expressões ---------------------------------------------------------------

@dataclass(frozen=True)
class Expression:
    eyes: str = "oval"                       # chave em EYE_RENDERERS
    eye_open: float = 1.0                    # 0 = fechado, 1 = normal
    gaze: tuple[float, float] | None = None  # None = comportamento livre (idle / cursor)
    squash: float = 0.0                      # + estica, - achata
    blush: float = 0.0
    accent: tuple[float, float, float] = ACCENT_IDLE
    thinking: bool = False                   # pontos no modo "pensando"
    snap_eyes: bool = False                  # troca o olho na hora (sem piscar)
    duration: float | None = None            # expressões transitórias voltam sozinhas


EXPRESSIONS: dict[str, Expression] = {
    "idle": Expression(),
    "thinking": Expression(eye_open=0.88, accent=ACCENT_THINK, thinking=True),
    "alert": Expression(eye_open=1.12, squash=0.03, gaze=(0.0, -0.25)),
    "cuddle": Expression(eyes="happy", blush=1.0, squash=0.03, accent=ACCENT_HAPPY, duration=1.7),
    "bonk": Expression(eyes="squeeze", squash=-0.12, accent=ACCENT_BONK, snap_eyes=True, duration=1.0),
    "angry": Expression(eyes="angry", eye_open=0.85, squash=-0.06, accent=ACCENT_ANGRY, snap_eyes=True),
}


# --- Renderers de olhos -------------------------------------------------------
# Assinatura: (cr, cx, cy, ew, eh, openness, side)  side = -1 (esq) / +1 (dir)

def _eye_oval(cr: cairo.Context, cx: float, cy: float, ew: float, eh: float, openness: float, side: int) -> None:
    h = max(eh * openness, ew * 0.35)
    cr.save()
    cr.translate(cx, cy)
    cr.scale(ew / 2.0, h / 2.0)
    cr.arc(0.0, 0.0, 1.0, 0.0, TAU)
    cr.restore()
    cr.fill()


def _eye_happy(cr: cairo.Context, cx: float, cy: float, ew: float, eh: float, openness: float, side: int) -> None:
    r = ew * 0.95
    cr.set_line_width(max(ew * 0.55, 1.2))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.arc(cx, cy + r * 0.45, r, math.pi * 1.08, math.pi * 1.92)
    cr.stroke()


def _eye_squeeze(cr: cairo.Context, cx: float, cy: float, ew: float, eh: float, openness: float, side: int) -> None:
    s = ew * 0.95
    d = -side  # olho esquerdo ">" / direito "<"
    cr.set_line_width(max(ew * 0.5, 1.2))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.move_to(cx - d * s, cy - s * 1.0)
    cr.line_to(cx + d * s * 0.9, cy)
    cr.line_to(cx - d * s, cy + s * 1.0)
    cr.stroke()


def _eye_angry(cr: cairo.Context, cx: float, cy: float, ew: float, eh: float, openness: float, side: int) -> None:
    _eye_oval(cr, cx, cy + eh * 0.08, ew, eh * 0.85, openness, side)
    # Sobrancelha franzida apontando para o centro
    cr.save()
    cr.set_line_width(max(ew * 0.42, 1.3))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    outer_x = cx + side * ew * 0.85
    inner_x = cx - side * ew * 0.75
    outer_y = cy - eh * 0.62
    inner_y = cy - eh * 0.25
    cr.move_to(outer_x, outer_y)
    cr.line_to(inner_x, inner_y)
    cr.stroke()
    cr.restore()


EYE_RENDERERS: dict[str, Callable[..., None]] = {
    "oval": _eye_oval,
    "happy": _eye_happy,
    "squeeze": _eye_squeeze,
    "angry": _eye_angry,
}


# --- Indicador de estado (três pontos) ------------------------------------------

def draw_status_dots(
    cr: cairo.Context,
    cx: float,
    cy: float,
    spacing: float,
    radius: float,
    t: float,
    think_mix: float,
    color: tuple[float, float, float] = (1.0, 1.0, 1.0),
    alpha: float = 1.0,
) -> None:
    """
    idle: onda lenta de brilho (respiração discreta).
    thinking: pontos saltando em sequência.
    `think_mix` (0..1) mistura os dois modos para transições suaves.
    """
    for i in range(3):
        idle_a = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(t * TAU / 2.6 - i * 0.95))
        bounce = max(0.0, math.sin(t * TAU / 0.95 - i * 0.85))
        think_a = 0.55 + 0.45 * bounce
        a = _lerp(idle_a, think_a, think_mix)
        dy = -bounce * spacing * 0.55 * think_mix
        r = radius * (1.0 + 0.15 * bounce * think_mix)
        cr.set_source_rgba(color[0], color[1], color[2], a * alpha)
        cr.arc(cx + (i - 1) * spacing, cy + dy, r, 0.0, TAU)
        cr.fill()


def _heart_path(cr: cairo.Context, x: float, y: float, s: float) -> None:
    cr.move_to(x, y + s * 0.38)
    cr.curve_to(x - s * 1.05, y - s * 0.30, x - s * 0.50, y - s * 1.05, x, y - s * 0.42)
    cr.curve_to(x + s * 0.50, y - s * 1.05, x + s * 1.05, y - s * 0.30, x, y + s * 0.38)
    cr.close_path()


def _squircle_path(cr: cairo.Context, cx: float, cy: float, a: float, b: float, n: float = 3.3, steps: int = 56) -> None:
    """Superelipse |x/a|^n + |y/b|^n = 1 — cantos bem macios, como na referência."""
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


# --- Personagem -------------------------------------------------------------------

class AliciaCharacter:
    """Estado animado da Alicia, compartilhado por todas as views (pílula, pop-up, painel)."""

    def __init__(self) -> None:
        self.t = 0.0
        self.thinking = False
        self.alert = False
        self.angry = False
        self.listening_music = False
        self.focus_mode = False
        self.thermal_state = "normal"  # "normal" | "hot" | "cold"
        self.thermal_override_until = 0.0
        self.transient: str | None = None
        self.transient_left = 0.0

        # Molas
        self.squash = Spring(0.0, stiffness=260.0, damping=11.0)
        self.lift = Spring(0.0, stiffness=180.0, damping=14.0)
        self.tilt = Spring(0.0, stiffness=200.0, damping=13.0)
        self.eye_open = Spring(1.0, stiffness=380.0, damping=28.0)
        self.gaze_x = Spring(0.0, stiffness=120.0, damping=15.0)
        self.gaze_y = Spring(0.0, stiffness=120.0, damping=15.0)
        self.badge_scale = Spring(1.0, stiffness=320.0, damping=12.0)
        self._springs = (
            self.squash, self.lift, self.tilt, self.eye_open,
            self.gaze_x, self.gaze_y, self.badge_scale,
        )

        # Valores suavizados
        self.blush = 0.0
        self.think_mix = 0.0
        self.tint = 0.0  # 0 = neutro, 1 = estado ativo (pílula colore os pontos)
        self.accent = ACCENT_IDLE
        self.pet = 0.0
        self._pet_dir = 0.0
        self.shake = 0.0

        # Olhos / piscar
        self.eye_shape = "oval"
        self._pending_shape: str | None = None
        self._blink_p = -1.0
        self._double_blink = False
        self._next_blink = random.uniform(2.0, 4.5)

        # Olhar
        self._look_target: tuple[float, float] | None = None
        self._wander_target = (0.0, 0.0)
        self._next_wander = random.uniform(2.5, 5.0)

        self.particles: list[dict[str, float | str]] = []
        self.appearance: AppearanceConfig = load_appearance()

    # --- API pública ---

    @property
    def expression_name(self) -> str:
        if self.angry:
            return "angry" if self.transient != "bonk" else "bonk"
        if self.transient:
            return self.transient
        if self.thinking:
            return "thinking"
        if self.alert:
            return "alert"
        return "idle"

    @property
    def expression(self) -> Expression:
        return EXPRESSIONS.get(self.expression_name, EXPRESSIONS["idle"])

    def set_thinking(self, value: bool) -> None:
        if value != self.thinking:
            self.thinking = value
            self.badge_scale.kick(2.5)
            self._request_eyes()

    def set_alert(self, value: bool) -> None:
        if value != self.alert:
            self.alert = value
            if value:
                self.badge_scale.kick(4.0)
                self.lift.kick(-1.2)

    def trigger(self, name: str, at_x: float = 0.0) -> None:
        """Dispara uma expressão transitória (ex.: 'cuddle', 'bonk'). `at_x` ∈ [-0.5, 0.5]."""
        expr = EXPRESSIONS.get(name)
        if expr is None:
            return
        self.transient = name
        self.transient_left = expr.duration or 1.0
        self.badge_scale.kick(4.5)

        if name == "bonk":
            self.squash.kick(-2.6)
            self.lift.kick(2.5)
            self.shake = 1.0
            self.pet = 0.0
            self.particles.append({"kind": "impact", "x": max(-0.35, min(0.35, at_x)), "y": 0.0, "age": 0.0, "life": 0.42})
        elif name == "cuddle":
            self.squash.kick(1.8)
            self.lift.kick(-1.0)
            for i in range(2):
                self.particles.append({
                    "kind": "heart",
                    "x": 0.30 + i * 0.12,
                    "y": 0.05 - i * 0.06,
                    "age": -i * 0.22,
                    "life": 1.25,
                    "phase": random.uniform(0.0, TAU),
                })
        self._request_eyes()

    def look_at(self, nx: float, ny: float) -> None:
        self._look_target = (max(-1.0, min(1.0, nx)), max(-1.0, min(1.0, ny)))

    def clear_look(self) -> None:
        self._look_target = None

    def pet_stroke(self, dx_norm: float) -> None:
        """Carinho contínuo (antes de virar cuddle): olhos relaxam e ela inclina levemente."""
        self.pet = min(1.0, self.pet + abs(dx_norm) * 1.6)
        self._pet_dir = _lerp(self._pet_dir, math.copysign(1.0, dx_norm) if dx_norm else 0.0, 0.3)

    def is_busy(self) -> bool:
        return bool(
            self.transient
            or self.particles
            or self.think_mix > 0.02
            or self._blink_p >= 0.0
            or self.pet > 0.02
            or self.shake > 0.01
            or not all(s.settled for s in (self.squash, self.lift, self.tilt, self.badge_scale))
        )

    # --- Atualização ---

    def _request_eyes(self) -> None:
        expr = self.expression
        if expr.eyes == self.eye_shape:
            self._pending_shape = None
            return
        if expr.snap_eyes:
            self.eye_shape = expr.eyes
            self._pending_shape = None
        else:
            self._pending_shape = expr.eyes
            if self._blink_p < 0.0:
                self._blink_p = 0.0

    def update(self, dt: float) -> None:
        dt = max(0.0, min(dt, 0.1))
        self.t += dt

        if self.transient:
            self.transient_left -= dt
            if self.transient_left <= 0.0:
                self.transient = None
                self._request_eyes()

        expr = self.expression
        name = self.expression_name

        # Suavizações
        self.blush = _lerp(self.blush, expr.blush, _smooth(dt, 6.0))
        self.think_mix = _lerp(self.think_mix, 1.0 if expr.thinking else 0.0, _smooth(dt, 5.0))
        self.tint = _lerp(self.tint, 0.0 if name == "idle" else 1.0, _smooth(dt, 5.0))
        self.accent = _lerp3(self.accent, expr.accent, _smooth(dt, 6.0))
        self.pet *= math.exp(-dt * 2.2)
        self.shake *= math.exp(-dt * 9.0)

        # Piscar
        self._next_blink -= dt
        if self._blink_p < 0.0 and self._next_blink <= 0.0 and self.eye_shape == "oval":
            self._blink_p = 0.0
            self._double_blink = random.random() < 0.18
        if self._blink_p >= 0.0:
            self._blink_p += dt / 0.17
            if self._blink_p >= 0.5 and self._pending_shape:
                self.eye_shape = self._pending_shape
                self._pending_shape = None
            if self._blink_p >= 1.0:
                if self._double_blink:
                    self._double_blink = False
                    self._blink_p = 0.0
                else:
                    self._blink_p = -1.0
                    self._next_blink = random.uniform(2.4, 5.8)

        # Olhar
        self._next_wander -= dt
        if self._next_wander <= 0.0:
            if expr.thinking:
                side = -1.0 if self._wander_target[0] > 0 else 1.0
                self._wander_target = (0.55 * side, -0.6)
                self._next_wander = random.uniform(1.1, 2.0)
            else:
                if random.random() < 0.4:
                    self._wander_target = (0.0, 0.0)
                else:
                    self._wander_target = (random.uniform(-0.65, 0.65), random.uniform(-0.45, 0.35))
                self._next_wander = random.uniform(2.5, 6.0)
        if expr.gaze is not None:
            gx, gy = expr.gaze
        elif expr.thinking:
            gx, gy = self._wander_target if self._wander_target[1] < -0.3 else (0.5, -0.6)
        elif self._look_target is not None:
            gx, gy = self._look_target
        else:
            gx, gy = self._wander_target
        self.gaze_x.target, self.gaze_y.target = gx, gy

        # Corpo
        self.eye_open.target = expr.eye_open * (1.0 - 0.55 * self.pet)
        self.squash.target = expr.squash
        tilt = self._pet_dir * 0.05 * self.pet
        if name == "cuddle":
            env = max(0.0, self.transient_left / (expr.duration or 1.0))
            tilt += math.sin(self.t * 10.0) * 0.07 * env
        self.tilt.target = tilt
        self.lift.target = 0.0
        self.badge_scale.target = 1.0

        steps = max(1, math.ceil(dt * 120.0))
        sub = dt / steps
        for _ in range(steps):
            for s in self._springs:
                s.step(sub)

        # Partículas
        alive: list[dict[str, float | str]] = []
        for p in self.particles:
            p["age"] = float(p["age"]) + dt
            if float(p["age"]) < float(p["life"]):
                alive.append(p)
        self.particles = alive

    # --- Renderização ---

    def _blink_closure(self) -> float:
        if self._blink_p < 0.0:
            return 0.0
        return math.sin(math.pi * min(1.0, self._blink_p))

    def render(
        self,
        cr: cairo.Context,
        x: float,
        y: float,
        w: float,
        h: float,
        compact: bool = False,
        show_badge: bool = True,
    ) -> tuple[float, float, float, float]:
        """Desenha a Alicia na área (x, y, w, h). Retorna o retângulo do corpo (para hit-test)."""
        if compact:
            bh = min(h * 0.84, (w * 0.96) / BODY_ASPECT)
        else:
            bh = min(h * 0.62, (w * 0.86) / BODY_ASPECT)
        bw = bh * BODY_ASPECT

        thinking_breath = _lerp(1.0, 1.6, self.think_mix)
        breath = math.sin(self.t * TAU / _lerp(3.8, 2.2, self.think_mix)) * 0.012 * thinking_breath
        float_y = 0.0 if compact else math.sin(self.t * TAU / 5.2) * 0.018

        sq = self.squash.value + breath
        sx = 1.0 - sq * 0.55
        sy = 1.0 + sq

        in_standby = (
            not compact
            and not self.angry
            and (not self.focus_mode or time.monotonic() < self.thermal_override_until)
            and self.expression_name == "idle"
        )
        shiver_x = math.sin(self.t * 44.0) * bw * 0.014 if (in_standby and self.thermal_state == "cold") else 0.0
        cx = x + w / 2.0 + math.sin(self.t * 48.0) * self.shake * bw * 0.03 + shiver_x
        ground = y + h / 2.0 + bh / 2.0 + (0.0 if compact else bh * 0.06)
        bottom = ground + (self.lift.value * 0.06 + float_y - (0.0 if compact else 0.02)) * bh

        # Sombra no "chão"
        if not compact:
            height_off = max(0.0, ground - bottom) / bh
            shw = bw * 0.42 * sx * (1.0 - height_off * 0.8)
            cr.save()
            cr.translate(cx, ground + bh * 0.05)
            cr.scale(shw, bh * 0.07)
            grad = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
            grad.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.42)
            grad.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
            cr.set_source(grad)
            cr.arc(0, 0, 1, 0, TAU)
            cr.fill()
            cr.restore()

        cr.save()
        cr.translate(cx, bottom)
        cr.rotate(self.tilt.value)
        cr.scale(sx, sy)

        a, b = bw / 2.0, bh / 2.0
        mid = -b
        app_cfg = self.appearance

        # Camada traseira da fantasia (capuz, orelhas, espinhos)
        draw_costume_back(cr, app_cfg.costume, bw, bh, mid, compact)

        # Corpo (gradiente marshmallow, tema escolhido ou tint térmico em standby)
        _squircle_path(cr, 0.0, mid, a, b)
        _, stops = BODY_THEMES.get(app_cfg.body_theme, BODY_THEMES["marshmallow"])
        body = cairo.LinearGradient(0, -bh, 0, 0)
        for pos, col in zip((0.00, 0.50, 0.78, 0.88, 1.00), stops):
            if in_standby and self.thermal_state == "hot":
                col = _lerp3(col, (1.00, 0.42, 0.38), 0.25 + 0.35 * pos)
            elif in_standby and self.thermal_state == "cold":
                col = _lerp3(col, (0.45, 0.78, 1.00), 0.28 + 0.38 * pos)
            body.add_color_stop_rgb(pos, *col)
        cr.set_source(body)
        cr.fill_preserve()

        if not compact:
            cr.save()
            cr.clip()
            hl = cairo.RadialGradient(-a * 0.35, -bh * 0.88, 0, -a * 0.35, -bh * 0.88, a * 0.9)
            hl.add_color_stop_rgba(0.0, 1, 1, 1, 0.55)
            hl.add_color_stop_rgba(1.0, 1, 1, 1, 0.0)
            cr.set_source(hl)
            cr.paint()
            cr.restore()
        cr.new_path()

        # Blush
        ex_off = bw * 0.105
        ey = mid - bh * 0.02
        blush_level = max(self.blush, 0.72 if app_cfg.always_blush else 0.0)
        if blush_level > 0.02:
            for side in (-1, 1):
                cr.save()
                cr.translate(side * (ex_off + bw * 0.075), ey + bh * 0.15)
                cr.scale(bw * 0.065, bh * 0.045)
                cr.arc(0, 0, 1, 0, TAU)
                cr.restore()
                cr.set_source_rgba(*BLUSH_COLOR, 0.55 * blush_level)
                cr.fill()

        # Olhos
        ew = max(bw * 0.062, 2.0)
        eh = max(bh * 0.15, 3.4)
        gx = self.gaze_x.value * bw * 0.045
        gy = self.gaze_y.value * bh * 0.07
        openness = max(0.0, self.eye_open.value) * (1.0 - self._blink_closure())
        renderer = EYE_RENDERERS.get(self.eye_shape, _eye_oval)
        cr.set_source_rgb(*EYE_COLOR)
        for side in (-1, 1):
            renderer(cr, side * ex_off + gx, ey + gy, ew, eh, openness, side)

        if (app_cfg.glasses or self.focus_mode) and not compact:
            draw_glasses(cr, ex_off, ey, gx, gy, bw, bh)

        if in_standby and self.thermal_state == "hot":
            draw_sweat_drop(cr, bw, bh, mid, self.t)

        # Camada frontal da fantasia (borda do capuz, testa/olhos do Gengar, gola/sorriso)
        draw_costume_front(cr, app_cfg.costume, bw, bh, mid, compact)

        badge_dev = cr.user_to_device(-a + bw * 0.12, -bh + bh * 0.14)
        top_dev = cr.user_to_device(0.0, -bh)
        cr.restore()

        top_x, top_y = cr.device_to_user(*top_dev)

        # Selo azul com os três pontos (indicador de estado)
        if show_badge:
            bx, by = cr.device_to_user(*badge_dev)
            r = max(bh * 0.17, 4.0) * max(0.6, self.badge_scale.value)
            ring = max(r * 0.16, 1.5)
            _, override_rgb = BADGE_COLORS.get(app_cfg.badge_color, ("", None))
            badge_rgb = override_rgb if (override_rgb is not None and not self.thinking and not self.angry and self.transient is None) else self.accent
            cr.set_source_rgb(*PANEL_BG)
            cr.arc(bx, by, r + ring, 0, TAU)
            cr.fill()
            fill = cairo.RadialGradient(bx - r * 0.35, by - r * 0.4, 0, bx, by, r * 1.1)
            lighter = _lerp3(badge_rgb, (1.0, 1.0, 1.0), 0.22)
            fill.add_color_stop_rgb(0.0, *lighter)
            fill.add_color_stop_rgb(1.0, *badge_rgb)
            cr.set_source(fill)
            cr.arc(bx, by, r, 0, TAU)
            cr.fill()
            if self.think_mix > 0.02:
                start = self.t * 5.0
                cr.set_line_width(max(ring * 0.9, 1.2))
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_source_rgba(*_lerp3(badge_rgb, (1, 1, 1), 0.45), 0.85 * self.think_mix)
                cr.arc(bx, by, r + ring * 0.5, start, start + math.pi * 0.6)
                cr.stroke()
            draw_status_dots(cr, bx, by, r * 0.42, r * 0.13, self.t, self.think_mix)

        if app_cfg.sparkles and not compact:
            draw_sparkles(cr, top_x, top_y, bw, bh, self.t)
        if self.listening_music and not compact and not self.angry:
            draw_music_note(cr, top_x, top_y, bw, bh, self.t)
        if self.focus_mode and not compact and not self.angry:
            draw_focus_indicator(cr, top_x, top_y, bw, bh, self.t)
        if in_standby and self.thermal_state == "hot":
            draw_mini_fan(cr, top_x, top_y, bw, bh, self.t)
        elif in_standby and self.thermal_state == "cold":
            draw_cold_shiver(cr, top_x, top_y, bw, bh, self.t)

        # Partículas
        for p in self.particles:
            age = float(p["age"])
            if age < 0.0:
                continue
            life = float(p["life"])
            k = age / life
            if p["kind"] == "heart":
                px = top_x + float(p["x"]) * bw + math.sin(age * 5.0 + float(p["phase"])) * bw * 0.025
                py = top_y + (float(p["y"]) - k * 0.55) * bh
                s = bh * 0.12 * (0.7 + 0.3 * min(1.0, k * 4.0))
                alpha = (1.0 - k) * min(1.0, k * 6.0)
                _heart_path(cr, px, py, s)
                cr.set_source_rgba(*ACCENT_HAPPY, 0.9 * alpha)
                cr.fill()
            elif p["kind"] == "impact":
                px = top_x + float(p["x"]) * bw
                py = top_y - bh * 0.04
                cr.set_line_width(max(bh * 0.03, 1.2))
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_source_rgba(1.0, 0.93, 0.80, 0.9 * (1.0 - k))
                for ang in (-2.4, -1.5708, -0.74):
                    r0 = bh * (0.06 + 0.10 * k)
                    r1 = r0 + bh * 0.10 * (1.0 - k * 0.5)
                    cr.move_to(px + math.cos(ang) * r0, py + math.sin(ang) * r0)
                    cr.line_to(px + math.cos(ang) * r1, py + math.sin(ang) * r1)
                    cr.stroke()

        body_w, body_h = bw * sx, bh * sy
        return (cx - body_w / 2.0, bottom - body_h, body_w, body_h)
