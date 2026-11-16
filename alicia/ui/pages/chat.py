"""Página Conversa: balões de chat com auto-scroll e card de ação pendente."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from alicia.ui.character import draw_status_dots  # noqa: E402
from alicia.ui.pages.base import Page  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class ChatPage(Page):
    name = "chat"
    title = "Conversa"
    nav_icon = "\uf086"
    nav_label = "Conversa"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(6)
        self._scroll_until = 0.0
        self.message_count = 0

        # Card de ação pendente
        self.inline_action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.inline_action_box.get_style_context().add_class("card")
        self.inline_action_box.set_no_show_all(True)
        self.inline_action_lbl = Gtk.Label(label="")
        self.inline_action_lbl.set_xalign(0.0)
        self.inline_action_lbl.set_line_wrap(True)
        self.inline_action_lbl.get_style_context().add_class("popup-title")
        self.inline_action_box.pack_start(self.inline_action_lbl, False, False, 0)
        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        b_ok = Gtk.Button(label="confirmar")
        b_ok.get_style_context().add_class("popup-btn-confirm")
        b_ok.connect("clicked", lambda _b: app.confirm_pending_action())
        b_no = Gtk.Button(label="dispensar")
        b_no.get_style_context().add_class("popup-btn-dismiss")
        b_no.connect("clicked", lambda _b: app.dismiss_pending_action())
        btns.pack_start(b_ok, False, False, 0)
        btns.pack_start(b_no, False, False, 0)
        self.inline_action_box.pack_start(btns, False, False, 0)
        self.pack_start(self.inline_action_box, False, False, 0)

        self.scroll_win = Gtk.ScrolledWindow()
        self.scroll_win.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll_win.get_style_context().add_class("cleo-scroll")
        self.messages_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        self.messages_box.set_margin_end(8)
        self.messages_box.connect("size-allocate", lambda *_a: self._maybe_scroll())
        self.scroll_win.add(self.messages_box)
        vadj = self.scroll_win.get_vadjustment()
        if vadj is not None:
            vadj.connect("changed", lambda *_a: self._maybe_scroll())
        self.pack_start(self.scroll_win, True, True, 0)

        self.status_area = Gtk.DrawingArea()
        self.status_area.set_size_request(-1, 12)
        self.status_area.connect("draw", self._draw_status)
        self.pack_start(self.status_area, False, False, 0)

    def get_subtitle(self) -> str:
        if self.app.character.think_mix > 0.5:
            return "Alicia está pensando…"
        return f"{self.message_count} mensagens nesta sessão"

    def show_action(self, text: str) -> None:
        self.inline_action_lbl.set_text(text)
        self.inline_action_box.set_no_show_all(False)
        self.inline_action_box.show_all()

    def hide_action(self) -> None:
        self.inline_action_box.hide()

    def add_bubble(self, text: str, is_user: bool) -> None:
        self.message_count += 1
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl = Gtk.Label(label=text)
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl.set_max_width_chars(56)
        lbl.set_xalign(0.0)
        lbl.set_selectable(True)
        if is_user:
            lbl.get_style_context().add_class("bubble-question")
            row.pack_end(lbl, False, False, 0)
        else:
            lbl.get_style_context().add_class("bubble-response")
            row.pack_start(lbl, False, False, 0)
        self.messages_box.pack_start(row, False, False, 0)
        row.show_all()
        self.request_scroll()

    def request_scroll(self, duration: float = 0.4) -> None:
        self._scroll_until = time.monotonic() + duration
        GLib.idle_add(self._scroll_to_bottom)
        GLib.timeout_add(80, self._scroll_to_bottom)

    def _maybe_scroll(self) -> None:
        if time.monotonic() < self._scroll_until:
            self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> bool:
        adj = self.scroll_win.get_vadjustment()
        if adj is not None:
            adj.set_value(max(0.0, adj.get_upper() - adj.get_page_size()))
        return False

    def on_show(self) -> None:
        super().on_show()
        self.request_scroll(0.3)

    def tick(self, dt: float, frame: int) -> None:
        self.status_area.queue_draw()

    def _draw_status(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        h = float(widget.get_allocated_height())
        ch = self.app.character
        neutral = (0.58, 0.64, 0.74)
        color = tuple(n + (a - n) * ch.tint for n, a in zip(neutral, ch.accent))
        draw_status_dots(cr, 16.0, h / 2.0 + 1.0, 6.5, 2.0, ch.t, ch.think_mix, color)  # type: ignore[arg-type]
        return False
