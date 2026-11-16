"""Widget reutilizável da Alicia com interações (clique = bonk, esfregar = cuddle)."""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class AvatarWidget(Gtk.DrawingArea):
    def __init__(self, app: AliciaOverlayBar, compact: bool = False, show_badge: bool = True) -> None:
        super().__init__()
        self.app = app
        self.compact = compact
        self.show_badge = show_badge
        self._body = (0.0, 0.0, 0.0, 0.0)
        self._press_x = 0.0
        self._press_y = 0.0
        self._cuddle_distance = 0.0
        self._last_motion_x: float | None = None
        self._last_cuddle_time = 0.0

        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("button-release-event", self._on_release)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("leave-notify-event", self._on_leave)

    def _on_draw(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        self._body = self.app.character.render(cr, 0.0, 0.0, w, h, compact=self.compact, show_badge=self.show_badge)
        return False

    def _in_body(self, x: float, y: float, pad: float = 4.0) -> bool:
        bx, by, bw, bh = self._body
        return bx - pad <= x <= bx + bw + pad and by - pad <= y <= by + bh + pad

    def _on_leave(self, *_a: object) -> bool:
        self.app.character.clear_look()
        self._last_motion_x = None
        self._cuddle_distance = 0.0
        return False

    def _on_press(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self._press_x, self._press_y = event.x, event.y
            self._cuddle_distance = 0.0
        return True

    def _on_release(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            dist = math.hypot(event.x - self._press_x, event.y - self._press_y)
            if dist < 12.0 and self._cuddle_distance < 40.0 and self._in_body(event.x, event.y):
                bx, _by, bw, _bh = self._body
                rel = ((event.x - bx) / bw - 0.5) if bw > 0 else 0.0
                self.app.apply_stimulus(-1.0, "bonk", rel)
        return True

    def _on_motion(self, _w: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        bx, by, bw, bh = self._body
        if bw <= 0:
            return False
        cx, cy = bx + bw / 2.0, by + bh / 2.0
        self.app.character.look_at((event.x - cx) / (bw * 0.9), (event.y - cy) / (bh * 0.9))
        if self._in_body(event.x, event.y):
            if self._last_motion_x is not None:
                dx = event.x - self._last_motion_x
                self._cuddle_distance += abs(dx)
                self.app.character.pet_stroke(dx / max(bw, 1.0))
                now = time.monotonic()
                threshold = 115.0 * (bw / 90.0 if self.compact else 1.0)
                if self._cuddle_distance >= max(40.0, threshold) and (now - self._last_cuddle_time) > 1.2:
                    self._last_cuddle_time = now
                    self._cuddle_distance = 0.0
                    self.app.apply_stimulus(1.0, "cuddle")
            self._last_motion_x = event.x
        else:
            self._last_motion_x = None
        return False
