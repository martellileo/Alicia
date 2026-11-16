"""Infraestrutura comum das páginas do painel da Alicia."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


def run_async(fn: Callable[[], Any], callback: Callable[[Any], None]) -> None:
    """Executa `fn` numa thread e entrega o resultado em `callback` na thread do GTK."""

    def _worker() -> None:
        try:
            result = fn()
        except Exception:
            result = None
        GLib.idle_add(lambda: (callback(result), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


def icon(glyph: str, *classes: str) -> Gtk.Label:
    lbl = Gtk.Label(label=glyph)
    ctx = lbl.get_style_context()
    ctx.add_class("icon")
    for c in classes:
        ctx.add_class(c)
    return lbl


def label(
    text: str = "",
    *classes: str,
    xalign: float = 0.0,
    wrap: bool = False,
    ellipsize: bool = False,
    max_chars: int | None = None,
) -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.set_xalign(xalign)
    for c in classes:
        lbl.get_style_context().add_class(c)
    if wrap:
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if ellipsize:
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
    if max_chars:
        lbl.set_max_width_chars(max_chars)
    return lbl


def card(*extra_classes: str, spacing: int = 6, orientation: Gtk.Orientation = Gtk.Orientation.VERTICAL) -> Gtk.Box:
    box = Gtk.Box(orientation=orientation, spacing=spacing)
    box.get_style_context().add_class("card")
    for c in extra_classes:
        box.get_style_context().add_class(c)
    return box


def clickable(widget: Gtk.Widget, on_click: Callable[[], None]) -> Gtk.EventBox:
    """Envolve um widget num EventBox clicável."""
    ev = Gtk.EventBox()
    ev.set_visible_window(True)
    ev.set_above_child(False)
    ev.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
    ev.add(widget)
    ev.connect("button-press-event", lambda _w, e: (on_click(), True)[1] if e.button == 1 else False)
    return ev


def clear_box(box: Gtk.Container) -> None:
    for child in box.get_children():
        box.remove(child)
        child.destroy()


class Page(Gtk.Box):
    """Página base: título, subtítulo e ganchos de ciclo de vida."""

    name = "page"
    title = ""
    subtitle = ""
    nav_icon = ""
    nav_label = ""

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.app = app
        self.visible_now = False

    def get_subtitle(self) -> str:
        return self.subtitle

    def on_show(self) -> None:
        """Chamado quando a página fica visível."""
        self.visible_now = True

    def on_hide(self) -> None:
        self.visible_now = False

    def tick(self, dt: float, frame: int) -> None:
        """Chamado a cada frame (~30 fps) enquanto visível."""

    def badge(self) -> str:
        """Contador exibido na sidebar (string vazia = sem badge)."""
        return ""
