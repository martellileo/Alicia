"""Página Memória: grafo de conhecimento interativo (zoom, pan, arrastar e inspecionar)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from alicia.ui.pages.base import Page, card, clear_box, icon, label  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

CAT_COLORS = {
    "person": (0.38, 0.82, 1.0),
    "place": (0.42, 0.95, 0.65),
    "tech": (0.98, 0.65, 0.35),
    "activity": (0.95, 0.45, 0.75),
    "preference": (1.0, 0.85, 0.4),
    "project": (0.70, 0.60, 1.0),
    "concept": (0.8, 0.85, 0.95),
}
CAT_LABELS = {
    "person": "pessoa",
    "place": "lugar",
    "tech": "tecnologia",
    "activity": "atividade",
    "preference": "gosto",
    "project": "projeto",
    "concept": "conceito",
}


class MemoryPage(Page):
    name = "memory"
    title = "Memória"
    nav_icon = "\uf1e0"
    nav_label = "Memória"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.zoom = 1.05
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.selected: str | None = None
        self.dragged: str | None = None
        self.panning = False
        self.last_x = 0.0
        self.last_y = 0.0
        self._press_x = 0.0
        self._press_y = 0.0
        self.hover: str | None = None

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(body, True, True, 0)

        canvas_card = card(spacing=0)
        canvas_card.set_property("margin", 0)
        self.canvas = Gtk.DrawingArea()
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.canvas.connect("draw", self._draw)
        self.canvas.connect("button-press-event", self._on_press)
        self.canvas.connect("button-release-event", self._on_release)
        self.canvas.connect("motion-notify-event", self._on_motion)
        self.canvas.connect("scroll-event", self._on_scroll)
        self.canvas.connect("leave-notify-event", lambda *_a: self._on_leave())
        canvas_card.pack_start(self.canvas, True, True, 0)

        overlay = Gtk.Overlay()
        overlay.add(canvas_card)
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        controls.set_halign(Gtk.Align.END)
        controls.set_valign(Gtk.Align.END)
        controls.set_margin_end(8)
        controls.set_margin_bottom(8)
        for glyph, tip, fn in (
            ("\uf068", "Diminuir zoom", lambda: self._zoom_by(1 / 1.2)),
            ("\uf067", "Aumentar zoom", lambda: self._zoom_by(1.2)),
            ("\uf05b", "Recentralizar", self._recenter),
        ):
            b = Gtk.Button()
            b.add(icon(glyph))
            b.set_tooltip_text(tip)
            b.get_style_context().add_class("icon-btn")
            b.connect("clicked", lambda _b, f=fn: f())
            controls.pack_start(b, False, False, 0)
        overlay.add_overlay(controls)
        body.pack_start(overlay, True, True, 0)

        # Painel lateral com scroll interno para nunca expandir a janela
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side_scroll.set_propagate_natural_height(False)
        side_scroll.set_size_request(206, -1)
        side_scroll.get_style_context().add_class("cleo-scroll")

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side_scroll.add(side)
        body.pack_start(side_scroll, False, False, 0)

        self.detail_card = card(spacing=4)
        side.pack_start(self.detail_card, True, True, 0)

        legend = card(spacing=3)
        legend.pack_start(label("CATEGORIAS", "card-title"), False, False, 0)
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(2)
        flow.set_row_spacing(2)
        for cat, rgb in CAT_COLORS.items():
            row = Gtk.Box(spacing=4)
            dot = Gtk.DrawingArea()
            dot.set_size_request(8, 8)
            dot.set_valign(Gtk.Align.CENTER)
            dot.connect("draw", lambda _w, cr, c=rgb: self._draw_dot(cr, c))
            row.pack_start(dot, False, False, 0)
            row.pack_start(label(CAT_LABELS[cat], "muted"), False, False, 0)
            flow.add(row)
        legend.pack_start(flow, False, False, 0)
        side.pack_start(legend, False, False, 0)

        self._refresh_detail()

    @staticmethod
    def _draw_dot(cr: cairo.Context, rgb: tuple[float, float, float]) -> bool:
        cr.set_source_rgb(*rgb)
        cr.arc(4, 4, 3.5, 0, 2 * math.pi)
        cr.fill()
        return False

    # ---------------- dados ----------------

    @property
    def kg(self):  # noqa: ANN201
        return self.app.brain.llm.graph

    def badge(self) -> str:
        return str(len(self.kg.nodes))

    def get_subtitle(self) -> str:
        return f"{len(self.kg.nodes)} entidades · {len(self.kg.edges)} relações · role para zoom, arraste para mover"

    def on_show(self) -> None:
        super().on_show()
        self.refresh()

    def refresh(self) -> None:
        self._refresh_detail()
        self.canvas.queue_draw()

    def _refresh_detail(self) -> None:
        clear_box(self.detail_card)
        kg = self.kg
        if self.selected and self.selected in kg.nodes:
            node = kg.nodes[self.selected]
            self.detail_card.pack_start(label("ENTIDADE", "card-title"), False, False, 0)
            self.detail_card.pack_start(label(node.label, "page-title", ellipsize=True), False, False, 0)
            self.detail_card.pack_start(
                label(CAT_LABELS.get(node.category, node.category), "chip"), False, False, 2
            )
            rels = [e for e in kg.edges if e.source == node.id or e.target == node.id]
            self.detail_card.pack_start(label(f"{len(rels)} conexões", "muted"), False, False, 4)
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_propagate_natural_height(False)
            scroll.set_min_content_height(70)
            lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            for e in rels:
                other = kg.nodes.get(e.target if e.source == node.id else e.source)
                if not other:
                    continue
                arrow = "→" if e.source == node.id else "←"
                txt = f"{arrow} {e.relation.replace('_', ' ')}: {other.label}"
                r_row = Gtk.Box(spacing=4)
                r_row.pack_start(label(txt, "card-text", wrap=True), True, True, 0)
                b_del = Gtk.Button()
                b_del.add(icon("\uf00d"))
                b_del.set_tooltip_text("Remover esta conexão")
                b_del.get_style_context().add_class("icon-btn")
                b_del.connect(
                    "clicked",
                    lambda _b, s=e.source, r=e.relation, t=e.target: self._delete_relation(s, r, t),
                )
                r_row.pack_end(b_del, False, False, 0)
                lst.pack_start(r_row, False, False, 0)
            scroll.add(lst)
            self.detail_card.pack_start(scroll, True, True, 0)

            # Form rápido para adicionar conexão a partir desta entidade
            self._pack_add_relation_form(default_source=node.label)

            btn = Gtk.Button(label="esquecer entidade")
            btn.get_style_context().add_class("ghost-btn")
            btn.connect("clicked", lambda _b: self._forget(node.id))
            self.detail_card.pack_start(btn, False, False, 0)
        else:
            self.detail_card.pack_start(label("GRAFO", "card-title"), False, False, 0)
            self.detail_card.pack_start(label(str(len(kg.nodes)), "card-value"), False, False, 0)
            self.detail_card.pack_start(label("entidades conhecidas", "muted"), False, False, 0)
            self.detail_card.pack_start(label(str(len(kg.edges)), "card-value"), False, False, 6)
            self.detail_card.pack_start(label("relações", "muted"), False, False, 0)
            self.detail_card.pack_start(
                label("Clique em um nó para editar/remover conexões.", "muted", wrap=True),
                False,
                False,
                6,
            )
            self._pack_add_relation_form(default_source="Léo")
        self.detail_card.show_all()

    def _pack_add_relation_form(self, default_source: str = "Léo") -> None:
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        toggle_btn = Gtk.Button(label="+ nova conexão")
        toggle_btn.get_style_context().add_class("ghost-btn")
        wrap.pack_start(toggle_btn, False, False, 0)

        form_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        form_box.set_no_show_all(True)

        e_src = Gtk.Entry()
        e_src.set_text(default_source)
        e_src.set_width_chars(10)
        e_src.set_placeholder_text("Origem (ex: Léo)")
        e_src.get_style_context().add_class("cleo-chat-input")
        form_box.pack_start(e_src, False, False, 0)

        e_rel = Gtk.Entry()
        e_rel.set_width_chars(10)
        e_rel.set_placeholder_text("Relação (ex: usa, estuda)")
        e_rel.get_style_context().add_class("cleo-chat-input")
        form_box.pack_start(e_rel, False, False, 0)

        row_t = Gtk.Box(spacing=4)
        e_tgt = Gtk.Entry()
        e_tgt.set_width_chars(8)
        e_tgt.set_placeholder_text("Destino")
        e_tgt.get_style_context().add_class("cleo-chat-input")
        row_t.pack_start(e_tgt, True, True, 0)

        def _submit(*_a: object) -> None:
            s = e_src.get_text().strip() or "Léo"
            r = e_rel.get_text().strip() or "conhece"
            t = e_tgt.get_text().strip()
            if not t:
                return
            self.kg.add_relation(s, r, t, "person", "concept")
            self.kg.save()
            self.refresh()
            self.app.refresh_badges()

        e_tgt.connect("activate", _submit)
        btn_add = Gtk.Button()
        btn_add.add(icon("\uf067"))
        btn_add.set_tooltip_text("Adicionar conexão")
        btn_add.get_style_context().add_class("send-btn")
        btn_add.connect("clicked", _submit)
        row_t.pack_start(btn_add, False, False, 0)
        form_box.pack_start(row_t, False, False, 0)

        def _toggle(_b: Gtk.Button) -> None:
            if form_box.get_visible():
                form_box.hide()
                toggle_btn.set_label("+ nova conexão")
            else:
                form_box.set_no_show_all(False)
                form_box.show_all()
                form_box.set_no_show_all(True)
                toggle_btn.set_label("− fechar formulário")
                e_rel.grab_focus()

        toggle_btn.connect("clicked", _toggle)
        wrap.pack_start(form_box, False, False, 0)
        self.detail_card.pack_end(wrap, False, False, 2)

    def _delete_relation(self, source: str, relation: str, target: str) -> None:
        self.kg.remove_relation(source, relation, target)
        if self.selected and self.selected not in self.kg.nodes:
            self.selected = None
        self.refresh()
        self.app.refresh_badges()

    def _forget(self, node_id: str) -> None:
        self.kg.remove_node(node_id)
        self.selected = None
        self.refresh()
        self.app.refresh_badges()

    # ---------------- câmera ----------------

    def _zoom_by(self, f: float) -> None:
        self.zoom = max(0.4, min(self.zoom * f, 3.5))
        self.canvas.queue_draw()

    def _recenter(self) -> None:
        self.zoom, self.pan_x, self.pan_y = 1.4, 0.0, 0.0
        self.canvas.queue_draw()

    def _to_world(self, sx: float, sy: float) -> tuple[float, float]:
        w = float(self.canvas.get_allocated_width())
        h = float(self.canvas.get_allocated_height())
        return (sx - (w / 2.0 + self.pan_x)) / self.zoom, (sy - (h / 2.0 + self.pan_y)) / self.zoom

    def _hit(self, sx: float, sy: float) -> str | None:
        wx, wy = self._to_world(sx, sy)
        best, best_d = None, max(10.0 / self.zoom, 8.0)
        for nid, node in self.kg.nodes.items():
            d = math.hypot(node.x - wx, node.y - wy)
            if d <= best_d:
                best, best_d = nid, d
        return best

    def _on_press(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        self.last_x, self.last_y = event.x, event.y
        self._press_x, self._press_y = event.x, event.y
        if event.button == 1:
            hit = self._hit(event.x, event.y)
            if hit:
                self.selected = hit
                self.dragged = hit
                self.panning = False
            else:
                self.dragged = None
                self.panning = True
            self._refresh_detail()
            self.canvas.queue_draw()
            return True
        if event.button == 3:
            self.selected = None
            self._refresh_detail()
            self.canvas.queue_draw()
            self.panning = True
            return True
        return False

    def _on_release(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if (
            event.button == 1
            and self.dragged is None
            and self.selected is not None
            and math.hypot(event.x - self._press_x, event.y - self._press_y) < 6.0
        ):
            self.selected = None
            self._refresh_detail()
            self.canvas.queue_draw()
        self.dragged = None
        self.panning = False
        return True

    def _on_motion(self, _w: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        dx, dy = event.x - self.last_x, event.y - self.last_y
        self.last_x, self.last_y = event.x, event.y
        if self.dragged:
            node = self.kg.nodes.get(self.dragged)
            if node:
                node.x += dx / self.zoom
                node.y += dy / self.zoom
                node.vx = node.vy = 0.0
            return True
        if self.panning:
            self.pan_x += dx
            self.pan_y += dy
            return True
        self.hover = self._hit(event.x, event.y)
        return False

    def _on_scroll(self, _w: Gtk.Widget, event: Gdk.EventScroll) -> bool:
        if event.direction == Gdk.ScrollDirection.UP:
            f = 1.15
        elif event.direction == Gdk.ScrollDirection.DOWN:
            f = 1 / 1.15
        else:
            ok, _dx, dy = event.get_scroll_deltas()
            f = (1 / 1.08) if (ok and dy > 0) else 1.08
        new_zoom = max(0.4, min(self.zoom * f, 3.5))
        w = float(self.canvas.get_allocated_width())
        h = float(self.canvas.get_allocated_height())
        rel_x = event.x - (w / 2.0 + self.pan_x)
        rel_y = event.y - (h / 2.0 + self.pan_y)
        ratio = new_zoom / self.zoom
        self.pan_x -= rel_x * (ratio - 1.0)
        self.pan_y -= rel_y * (ratio - 1.0)
        self.zoom = new_zoom
        return True

    def _on_leave(self) -> None:
        self.dragged = None
        self.panning = False
        self.hover = None

    def tick(self, dt: float, frame: int) -> None:
        self.kg.step_simulation(dt=0.035, center_x=0.0, center_y=0.0)
        self.canvas.queue_draw()

    # ---------------- desenho ----------------

    def _draw(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        cx, cy = w / 2.0 + self.pan_x, h / 2.0 + self.pan_y
        z = self.zoom
        kg = self.kg
        sel = self.selected
        focus = sel or self.hover
        neighbors: set[str] = set()
        if focus:
            for e in kg.edges:
                if e.source == focus:
                    neighbors.add(e.target)
                elif e.target == focus:
                    neighbors.add(e.source)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        for e in kg.edges:
            n1, n2 = kg.nodes.get(e.source), kg.nodes.get(e.target)
            if not n1 or not n2:
                continue
            x1, y1, x2, y2 = cx + n1.x * z, cy + n1.y * z, cx + n2.x * z, cy + n2.y * z
            hi = focus is not None and (e.source == focus or e.target == focus)
            dim = focus is not None and not hi
            if hi:
                cr.set_line_width(1.8)
                cr.set_source_rgba(0.55, 0.75, 1.0, 0.9)
            else:
                cr.set_line_width(1.0)
                cr.set_source_rgba(0.55, 0.65, 0.85, 0.08 if dim else 0.26)
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.stroke()
            # seta
            ang = math.atan2(y2 - y1, x2 - x1)
            r_t = 6.0 * max(z, 0.7)
            ax, ay = x2 - math.cos(ang) * (r_t + 2), y2 - math.sin(ang) * (r_t + 2)
            cr.move_to(ax, ay)
            cr.line_to(ax - math.cos(ang - 0.4) * 6, ay - math.sin(ang - 0.4) * 6)
            cr.line_to(ax - math.cos(ang + 0.4) * 6, ay - math.sin(ang + 0.4) * 6)
            cr.close_path()
            cr.fill()
            if hi or (focus is None and z >= 2.6):
                rel_txt = e.relation.replace("_", " ")
                cr.set_font_size(max(8.5, 7.5 * min(z, 1.45)))
                ext = cr.text_extents(rel_txt)
                mx = (x1 + x2) / 2.0
                my = (y1 + y2) / 2.0
                pad_x, pad_y = 4.0, 2.0
                cr.set_source_rgba(0.067, 0.075, 0.106, 0.85)
                cr.rectangle(
                    mx - ext.width / 2.0 - pad_x,
                    my - ext.height / 2.0 - pad_y,
                    ext.width + pad_x * 2,
                    ext.height + pad_y * 2,
                )
                cr.fill()
                cr.set_source_rgba(0.88, 0.94, 1.0, 0.95 if hi else 0.55)
                cr.move_to(mx - ext.width / 2.0, my + ext.height / 2.0 - 1.0)
                cr.show_text(rel_txt)

        cr.set_font_size(max(9.0, 8.5 * min(z, 1.7)))
        for nid, node in kg.nodes.items():
            nx, ny = cx + node.x * z, cy + node.y * z
            core = nid in ("léo", "alicia")
            r = (7.5 if core else 5.0) * max(z, 0.7) * (1.0 + min(node.weight, 4.0) * 0.03)
            color = CAT_COLORS.get(node.category, CAT_COLORS["concept"])
            dim = focus is not None and nid != focus and nid not in neighbors
            alpha = 0.25 if dim else 0.95
            if nid == sel:
                cr.set_source_rgba(1, 1, 1, 0.30)
                cr.arc(nx, ny, r + 6, 0, 2 * math.pi)
                cr.fill()
            elif core and not dim:
                cr.set_source_rgba(*color, 0.25)
                cr.arc(nx, ny, r + 4, 0, 2 * math.pi)
                cr.fill()
            cr.set_source_rgba(*color, alpha)
            cr.arc(nx, ny, r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.96, 0.98, 1.0, 0.3 if dim else (1.0 if (core or nid == focus) else 0.78))
            cr.move_to(nx + r + 4, ny + 3.5)
            cr.show_text(node.label)
        return False
