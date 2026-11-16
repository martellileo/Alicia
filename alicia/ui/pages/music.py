"""Página Música: player MPRIS (capa, faixa, seek, play/pause, anterior/próxima, volume)."""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING, Any

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gtk  # noqa: E402

from alicia.services.media import fmt_time  # noqa: E402
from alicia.ui.pages.base import Page, card, icon, label, run_async  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar

ICON_PLAY = "\uf04b"
ICON_PAUSE = "\uf04c"
ICON_PREV = "\uf048"
ICON_NEXT = "\uf051"
ICON_VOL = "\uf028"
ICON_MUSIC = "\uf001"


class AlbumArt(Gtk.DrawingArea):
    """Capa com cantos arredondados (ou placeholder com nota musical)."""

    def __init__(self, size: int, radius: float = 14.0) -> None:
        super().__init__()
        self.size = size
        self.radius = radius
        self.pixbuf: GdkPixbuf.Pixbuf | None = None
        self.path: str | None = None
        self.set_size_request(size, size)
        self.connect("draw", self._draw)

    def set_path(self, path: str | None) -> None:
        if path == self.path:
            return
        self.path = path
        self.pixbuf = None
        if path:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(path)
                # recorte quadrado central
                s = min(pb.get_width(), pb.get_height())
                pb = pb.new_subpixbuf((pb.get_width() - s) // 2, (pb.get_height() - s) // 2, s, s)
                self.pixbuf = pb.scale_simple(self.size, self.size, GdkPixbuf.InterpType.BILINEAR)
            except Exception:
                self.pixbuf = None
        self.queue_draw()

    def _draw(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        s = min(w, h)
        x, y = (w - s) / 2, (h - s) / 2
        r = self.radius * s / self.size
        cr.new_sub_path()
        cr.arc(x + s - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + s - r, y + s - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + s - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.clip()
        if self.pixbuf is not None:
            scale = s / self.pixbuf.get_width()
            cr.save()
            cr.translate(x, y)
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
            cr.paint()
            cr.restore()
        else:
            grad = cairo.LinearGradient(x, y, x + s, y + s)
            grad.add_color_stop_rgb(0, 0.16, 0.22, 0.38)
            grad.add_color_stop_rgb(1, 0.09, 0.10, 0.16)
            cr.set_source(grad)
            cr.paint()
            cr.select_font_face("JetBrainsMono Nerd Font")
            cr.set_font_size(s * 0.32)
            ext = cr.text_extents(ICON_MUSIC)
            cr.set_source_rgba(0.58, 0.72, 0.98, 0.75)
            cr.move_to(x + s / 2 - ext.width / 2 - ext.x_bearing, y + s / 2 - ext.height / 2 - ext.y_bearing)
            cr.show_text(ICON_MUSIC)
        return False


def media_button(glyph: str, *classes: str, size_class: str = "") -> tuple[Gtk.Button, Gtk.Label]:
    b = Gtk.Button()
    ic = icon(glyph, *( [size_class] if size_class else []))
    b.add(ic)
    ctx = b.get_style_context()
    ctx.add_class("media-btn")
    for c in classes:
        ctx.add_class(c)
    return b, ic


class MusicPage(Page):
    name = "music"
    title = "Música"
    nav_icon = ICON_MUSIC
    nav_label = "Música"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.state: dict[str, Any] | None = None
        self._state_time = time.monotonic()
        self._seeking = False
        self._updating_scale = False
        self._vol_dragging = False

        main = card(spacing=22, orientation=Gtk.Orientation.HORIZONTAL)
        main.set_valign(Gtk.Align.FILL)
        self.pack_start(main, True, True, 0)

        self.art = AlbumArt(230)
        self.art.set_valign(Gtk.Align.CENTER)
        main.pack_start(self.art, False, False, 6)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_valign(Gtk.Align.CENTER)
        main.pack_start(right, True, True, 0)

        top = Gtk.Box(spacing=6)
        self.player_chip = label("", "chip")
        top.pack_start(self.player_chip, False, False, 0)
        self.player_combo = Gtk.ComboBoxText()
        self.player_combo.get_style_context().add_class("player-combo")
        self.player_combo.set_no_show_all(True)
        self.player_combo.connect("changed", self._on_player_changed)
        top.pack_end(self.player_combo, False, False, 0)
        right.pack_start(top, False, False, 0)

        self.title_lbl = label("Nada tocando", "np-title", wrap=True)
        self.title_lbl.set_lines(2)
        self.artist_lbl = label("Abra o Spotify, YouTube ou outro player", "np-artist", ellipsize=True)
        self.album_lbl = label("", "np-album", ellipsize=True)
        right.pack_start(self.title_lbl, False, False, 4)
        right.pack_start(self.artist_lbl, False, False, 0)
        right.pack_start(self.album_lbl, False, False, 0)

        # progresso
        self.progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.progress.set_draw_value(False)
        self.progress.get_style_context().add_class("slider")
        self.progress.connect("button-press-event", self._on_seek_press)
        self.progress.connect("button-release-event", self._on_seek_release)
        right.pack_start(self.progress, False, False, 10)

        times = Gtk.Box()
        self.pos_lbl = label("0:00", "muted")
        self.len_lbl = label("0:00", "muted", xalign=1.0)
        times.pack_start(self.pos_lbl, False, False, 0)
        times.pack_end(self.len_lbl, False, False, 0)
        right.pack_start(times, False, False, 0)

        controls = Gtk.Box(spacing=14)
        controls.set_halign(Gtk.Align.CENTER)
        self.btn_prev, _ = media_button(ICON_PREV)
        self.btn_play, self.play_icon = media_button(ICON_PLAY, "media-btn-main", size_class="icon-lg")
        self.btn_next, _ = media_button(ICON_NEXT)
        self.btn_prev.connect("clicked", lambda _b: self._action(self.app.media.previous))
        self.btn_play.connect("clicked", lambda _b: self._action(self.app.media.play_pause))
        self.btn_next.connect("clicked", lambda _b: self._action(self.app.media.next))
        for b in (self.btn_prev, self.btn_play, self.btn_next):
            b.set_valign(Gtk.Align.CENTER)
            controls.pack_start(b, False, False, 0)
        right.pack_start(controls, False, False, 8)

        vol = Gtk.Box(spacing=8)
        vol.pack_start(icon(ICON_VOL, "muted"), False, False, 0)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume.set_draw_value(False)
        self.volume.set_size_request(160, -1)
        self.volume.get_style_context().add_class("slider")
        self.volume.connect("button-press-event", lambda *_a: setattr(self, "_vol_dragging", True))
        self.volume.connect("button-release-event", self._on_volume_release)
        vol.pack_start(self.volume, False, False, 0)
        self.vol_lbl = label("", "muted")
        vol.pack_start(self.vol_lbl, False, False, 0)
        right.pack_start(vol, False, False, 0)

        self._set_controls_sensitive(False)

    # ---------------- estado ----------------

    def get_subtitle(self) -> str:
        if not self.app.media.available:
            return "playerctl não encontrado"
        st = self.state
        if not st:
            return "nenhum player ativo"
        return {"Playing": "tocando agora", "Paused": "pausado"}.get(st["status"], st["status"].lower())

    def _set_controls_sensitive(self, on: bool) -> None:
        for wdg in (self.btn_prev, self.btn_play, self.btn_next, self.progress, self.volume):
            wdg.set_sensitive(on)

    def update_state(self, state: dict[str, Any] | None, art_path: str | None, players: list[str]) -> None:
        self.state = dict(state) if state else None
        self._state_time = time.monotonic()
        self._update_player_combo(players, state["player"] if state else None)

        if not state:
            self.title_lbl.set_text("Nada tocando")
            self.artist_lbl.set_text("Abra o Spotify, YouTube ou outro player")
            self.album_lbl.set_text("")
            self.player_chip.set_text("sem player")
            self.play_icon.set_text(ICON_PLAY)
            self.art.set_path(None)
            self._set_scale(0, 1)
            self.pos_lbl.set_text("0:00")
            self.len_lbl.set_text("0:00")
            self._set_controls_sensitive(False)
            return

        self._set_controls_sensitive(True)
        self.title_lbl.set_text(state["title"])
        self.artist_lbl.set_text(state["artist"] or "Artista desconhecido")
        self.album_lbl.set_text(state["album"])
        self.player_chip.set_text(state["player"])
        self.play_icon.set_text(ICON_PAUSE if state["status"] == "Playing" else ICON_PLAY)
        self.art.set_path(art_path)
        self.progress.set_sensitive(state["length"] > 0)
        if state["volume"] >= 0 and not self._vol_dragging:
            self.volume.set_value(state["volume"] * 100)
            self.vol_lbl.set_text(f"{int(state['volume'] * 100)}%")
        self._refresh_progress()

    def _update_player_combo(self, players: list[str], current: str | None) -> None:
        if len(players) <= 1:
            self.player_combo.hide()
            return
        model_items = [row[0] for row in self.player_combo.get_model()] if self.player_combo.get_model() else []
        if model_items != players:
            self._updating_scale = True
            self.player_combo.remove_all()
            for p in players:
                self.player_combo.append_text(p)
            self._updating_scale = False
        if current:
            base = current.split(".")[0]
            for i, p in enumerate(players):
                if p.split(".")[0] == base and self.player_combo.get_active() != i:
                    self._updating_scale = True
                    self.player_combo.set_active(i)
                    self._updating_scale = False
                    break
        self.player_combo.show()

    def _on_player_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_scale:
            return
        txt = combo.get_active_text()
        if txt:
            self.app.media.preferred_player = txt
            self.app.poll_media_now()

    def _set_scale(self, value: float, upper: float) -> None:
        self._updating_scale = True
        adj = self.progress.get_adjustment()
        adj.set_upper(max(upper, 1.0))
        adj.set_value(value)
        self._updating_scale = False

    def _current_position(self) -> float:
        st = self.state
        if not st:
            return 0.0
        pos = st["position"]
        if st["status"] == "Playing":
            pos += time.monotonic() - self._state_time
        return min(pos, st["length"]) if st["length"] > 0 else pos

    def _refresh_progress(self) -> None:
        st = self.state
        if not st or self._seeking:
            return
        pos = self._current_position()
        self._set_scale(pos, st["length"])
        self.pos_lbl.set_text(fmt_time(pos))
        self.len_lbl.set_text(fmt_time(st["length"]) if st["length"] > 0 else "ao vivo")

    def tick(self, dt: float, frame: int) -> None:
        if frame % 8 == 0:
            self._refresh_progress()
        if self._seeking:
            self.pos_lbl.set_text(fmt_time(self.progress.get_value()))

    # ---------------- ações ----------------

    def _action(self, fn) -> None:  # noqa: ANN001
        if self.state and fn == self.app.media.play_pause:
            # feedback imediato
            playing = self.state["status"] == "Playing"
            self.state["position"] = self._current_position()
            self._state_time = time.monotonic()
            self.state["status"] = "Paused" if playing else "Playing"
            self.play_icon.set_text(ICON_PLAY if playing else ICON_PAUSE)
        run_async(fn, lambda _r: self.app.poll_media_now(delay_ms=250))

    def _on_seek_press(self, *_a: object) -> bool:
        self._seeking = True
        return False

    def _on_seek_release(self, *_a: object) -> bool:
        target = self.progress.get_value()
        self._seeking = False
        if self.state:
            self.state["position"] = target
            self._state_time = time.monotonic()
        run_async(lambda: self.app.media.seek_to(target), lambda _r: self.app.poll_media_now(delay_ms=300))
        return False

    def _on_volume_release(self, *_a: object) -> bool:
        v = self.volume.get_value() / 100.0
        self._vol_dragging = False
        self.vol_lbl.set_text(f"{int(v * 100)}%")
        run_async(lambda: self.app.media.set_volume(v), lambda _r: None)
        return False
