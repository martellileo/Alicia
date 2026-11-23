"""Página Conversa: balões de chat com auto-scroll e card de ação pendente."""

from __future__ import annotations

import re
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


def _md_to_pango(text: str) -> str:
    """Converte Markdown básico (###, **, *, `) para Pango Markup seguro."""
    lines_out: list[str] = []
    for raw_line in text.splitlines():
        m_hdr = re.match(r"^#{1,4}\s+(.+)$", raw_line.strip())
        if m_hdr:
            esc = GLib.markup_escape_text(m_hdr.group(1).strip())
            esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
            lines_out.append(f"<b>{esc}</b>")
            continue
        esc = GLib.markup_escape_text(raw_line)
        esc = re.sub(r"`([^`]+)`", r"<tt>\1</tt>", esc)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", esc)
        lines_out.append(esc)
    return "\n".join(lines_out)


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

    def add_bubble(self, text: str, is_user: bool, allow_feedback: bool = True) -> None:
        self.message_count += 1
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl = Gtk.Label()
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl.set_max_width_chars(56)
        lbl.set_xalign(0.0)
        lbl.set_selectable(True)
        if is_user:
            lbl.set_text(text)
            lbl.get_style_context().add_class("bubble-question")
            row.pack_end(lbl, False, False, 0)
        else:
            try:
                lbl.set_markup(_md_to_pango(text))
            except Exception:
                lbl.set_text(text)
            lbl.get_style_context().add_class("bubble-response")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.pack_start(lbl, False, False, 0)
            if allow_feedback:
                pulse_snap = self.app.brain.snapshot_last_pulse()
                fb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                b_up = Gtk.Button(label="👍")
                b_up.set_tooltip_text(f"Gostei desse estilo ({pulse_snap.get('topic', 'geral')})")
                b_up.get_style_context().add_class("chat-fb-btn")

                b_dn = Gtk.Button(label="👎")
                b_dn.set_tooltip_text(f"Ajustar estilo/tamanho em {pulse_snap.get('topic', 'geral')}")
                b_dn.get_style_context().add_class("chat-fb-btn")

                status_lbl = Gtk.Label(label="")
                status_lbl.get_style_context().add_class("muted")

                def _vote(reward: float, chosen_btn: Gtk.Button, css_cls: str, anim: str, msg: str) -> None:
                    self.app.brain.apply_stimulus(reward, pulse_snapshot=pulse_snap)
                    self.app.character.trigger(anim)
                    self.app.sidebar.update_brain()
                    self.app.home_page.refresh_brain_summary()
                    self.app.mind_page.refresh()
                    chosen_btn.get_style_context().add_class(css_cls)
                    b_up.set_sensitive(False)
                    b_dn.set_sensitive(False)
                    status_lbl.set_text(msg)

                b_up.connect("clicked", lambda _b: _vote(0.9, b_up, "chat-fb-up", "cuddle", "reforçado"))
                b_dn.connect("clicked", lambda _b: _vote(-1.0, b_dn, "chat-fb-down", "bonk", "ajustado"))

                fb_row.pack_start(b_up, False, False, 0)
                fb_row.pack_start(b_dn, False, False, 0)
                fb_row.pack_start(status_lbl, False, False, 4)
                col.pack_start(fb_row, False, False, 0)
            row.pack_start(col, False, False, 0)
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
