"""Página Mente: rede neural da Alicia (156 neurônios) e estado comportamental."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import cairo
import gi
import numpy as np

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.ui.character import ACCENT_IDLE  # noqa: E402
from alicia.ui.pages.base import Page, card, label  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

SHORT_LABELS = ["emp", "dir", "cri", "téc", "cur", "méd", "det", "sér", "lev", "hum", "res", "sug"]


class MindPage(Page):
    name = "mind"
    title = "Mente"
    nav_icon = "\uf0e7"
    nav_label = "Mente"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)

        stats = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        stats.set_homogeneous(True)
        self.stat_values: dict[str, Gtk.Label] = {}
        for key, title in (
            ("dop", "DOPAMINA"),
            ("style", "ESTILO"),
            ("tone", "TOM / TAMANHO"),
            ("stim", "ESTÍMULOS"),
        ):
            c = card(spacing=2)
            c.pack_start(label(title, "card-title"), False, False, 0)
            v = label("–", "card-value", ellipsize=True)
            c.pack_start(v, False, False, 0)
            self.stat_values[key] = v
            stats.pack_start(c, True, True, 0)
        self.pack_start(stats, False, False, 0)

        net_card = card(spacing=4)
        self.net_info = label("", "muted", ellipsize=True)
        net_card.pack_start(self.net_info, False, False, 0)
        self.canvas = Gtk.DrawingArea()
        self.canvas.connect("draw", self._draw)
        net_card.pack_start(self.canvas, True, True, 0)
        self.pack_start(net_card, True, True, 0)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hint = label(
            "Faça carinho na Alicia (esfregue o mouse nela) para reforçar o jeito atual, ou dê um peteleco (clique) para corrigir.",
            "muted",
            wrap=True,
            max_chars=54,
        )
        foot.pack_start(hint, True, True, 0)
        btn_rebal = Gtk.Button(label="equilibrar neurônios")
        btn_rebal.get_style_context().add_class("ghost-btn")
        btn_rebal.set_valign(Gtk.Align.CENTER)
        btn_rebal.connect("clicked", lambda _b: self._rebalance())
        foot.pack_end(btn_rebal, False, False, 0)
        self.pack_start(foot, False, False, 0)
        self.refresh()

    def get_subtitle(self) -> str:
        b = self.app.brain
        return f"{getattr(b, 'total_neurons', 156)} neurônios · arquitetura {getattr(b, 'architecture', '48-64-32-12')}"

    def refresh(self) -> None:
        b = self.app.brain
        beh = getattr(b, "behavior", {})
        self.stat_values["dop"].set_text(f"{int(b.dopamine_level * 100)}%")
        self.stat_values["style"].set_text(str(b.INTENT_LABELS[b.last_chosen_idx]))
        self.stat_values["tone"].set_text(f"{beh.get('tom', 'leve')} · {beh.get('tamanho', 'curta')}")
        self.stat_values["stim"].set_text(str(b.total_stimuli))
        imp = f"  ·  Último treino: {b.last_implicit_event}" if getattr(b, "last_implicit_event", "") else ""
        prov = getattr(b.llm, "last_provider_used", "")
        prov_txt = f"  ·  Motor: {prov}" if prov else ""
        topic = getattr(b, "last_topic", "geral")
        angry_txt = f"  ·  😠 Brava ({b.angry_seconds_left}s)" if getattr(b, "is_angry", False) else ""
        self.net_info.set_text(
            f"Tópico: {topic}  ·  Iniciativa: {beh.get('iniciativa', 'só responde')}{prov_txt}{imp}{angry_txt}"
        )
        self.canvas.queue_draw()

    def _rebalance(self) -> None:
        self.app.brain.rebalance_weights()
        self.app.brain.forward(self.app.brain.last_user_text or "oi")
        self.refresh()
        self.app.home_page.refresh_brain_summary()

    def on_show(self) -> None:
        super().on_show()
        self.refresh()

    def _draw(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        b = self.app.brain
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())

        in_act = b.last_x[:10]
        h1_act = b.last_h1[:14]
        h2_act = b.last_h2[:10]
        out_act = np.concatenate([b.last_head_probs[name] for name, _ in b.HEADS])
        layers = [in_act, h1_act, h2_act, out_act]
        xs = [24.0, w * 0.32, w * 0.58, w * 0.84]

        coords: list[list[tuple[float, float]]] = []
        for li, layer in enumerate(layers):
            n = len(layer)
            pad = 12.0
            coords.append(
                [(xs[li], pad + (h - 2 * pad) * i / max(1, n - 1) if n > 1 else h / 2) for i in range(n)]
            )

        weights = [b.W1[:10, :14], b.W2[:14, :10], b.W3[:10, :12]]
        for li, W in enumerate(weights):
            for i, (x1, y1) in enumerate(coords[li]):
                for j, (x2, y2) in enumerate(coords[li + 1]):
                    sig = abs(float(layers[li][i]) * float(W[i, j]))
                    cr.set_source_rgba(0.42, 0.62, 0.98, float(np.clip(0.04 + sig * 0.55, 0.03, 0.6)))
                    cr.set_line_width(0.5 + min(sig * 1.4, 1.3))
                    cr.move_to(x1, y1)
                    cr.line_to(x2, y2)
                    cr.stroke()

        active = {sl.start + b.last_choices[name] for name, sl in b.head_slices.items()}
        for li, layer_coords in enumerate(coords):
            for i, (nx, ny) in enumerate(layer_coords):
                inten = float(np.clip(abs(float(layers[li][i])), 0.0, 1.0))
                r = 3.4 + inten * 2.0
                if li == 3 and i in active:
                    cr.set_source_rgb(*ACCENT_IDLE)
                else:
                    cr.set_source_rgba(0.95, 0.96, 0.99, 0.22 + 0.7 * inten)
                cr.arc(nx, ny, r, 0, 2 * math.pi)
                cr.fill()

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(9.0)
        for i, (nx, ny) in enumerate(coords[3]):
            cr.set_source_rgba(0.9, 0.94, 0.98, 0.95 if i in active else 0.45)
            cr.move_to(nx + 9, ny + 3)
            cr.show_text(SHORT_LABELS[i] if i < len(SHORT_LABELS) else "")
        return False
