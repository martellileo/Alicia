"""Página Meu PC: CPU, RAM, disco, temperatura, bateria, janela ativa e volume."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.services.system import set_system_volume, system_snapshot, toggle_system_mute  # noqa: E402
from alicia.ui.pages.base import Page, card, icon, label, run_async  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class Meter(Gtk.Box):
    def __init__(self, glyph: str, title: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.get_style_context().add_class("card")
        head = Gtk.Box(spacing=6)
        head.pack_start(icon(glyph, "accent"), False, False, 0)
        head.pack_start(label(title, "card-title"), False, False, 0)
        self.pack_start(head, False, False, 0)
        self.value = label("–", "card-value")
        self.pack_start(self.value, False, False, 0)
        self.bar = Gtk.ProgressBar()
        self.bar.get_style_context().add_class("meter")
        self.pack_start(self.bar, False, False, 2)
        self.sub = label("", "muted", ellipsize=True)
        self.pack_start(self.sub, False, False, 0)

    def set(self, frac: float | None, value: str, sub: str = "", warn: float = 0.7, bad: float = 0.9) -> None:
        self.value.set_text(value)
        self.sub.set_text(sub)
        ctx = self.bar.get_style_context()
        ctx.remove_class("meter-warn")
        ctx.remove_class("meter-bad")
        if frac is None:
            self.bar.set_fraction(0)
            return
        frac = max(0.0, min(1.0, frac))
        self.bar.set_fraction(frac)
        if frac >= bad:
            ctx.add_class("meter-bad")
        elif frac >= warn:
            ctx.add_class("meter-warn")


class PcPage(Page):
    name = "pc"
    title = "Meu PC"
    nav_icon = "\uf108"
    nav_label = "Meu PC"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.snap: dict[str, Any] | None = None
        self._busy = False
        self._vol_drag = False

        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        grid.set_column_homogeneous(True)
        self.m_cpu = Meter("\uf2db", "CPU")
        self.m_ram = Meter("\uf538", "MEMÓRIA")
        self.m_disk = Meter("\uf0a0", "DISCO (HOME)")
        self.m_temp = Meter("\ue350", "TEMPERATURA")
        self.m_bat = Meter("\uf240", "BATERIA")
        grid.attach(self.m_cpu, 0, 0, 1, 1)
        grid.attach(self.m_ram, 1, 0, 1, 1)
        grid.attach(self.m_disk, 2, 0, 1, 1)
        grid.attach(self.m_temp, 0, 1, 1, 1)
        grid.attach(self.m_bat, 1, 1, 1, 1)

        self.vol_card = card(spacing=6)
        vh = Gtk.Box(spacing=6)
        vh.pack_start(icon("\uf028", "accent"), False, False, 0)
        vh.pack_start(label("VOLUME DO SISTEMA", "card-title"), False, False, 0)
        self.vol_card.pack_start(vh, False, False, 0)
        self.vol_val = label("–", "card-value")
        self.vol_card.pack_start(self.vol_val, False, False, 0)
        vrow = Gtk.Box(spacing=6)
        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.get_style_context().add_class("slider")
        self.vol_scale.connect("button-press-event", lambda *_a: setattr(self, "_vol_drag", True))
        self.vol_scale.connect("button-release-event", self._on_vol_release)
        vrow.pack_start(self.vol_scale, True, True, 0)
        self.mute_btn = Gtk.Button()
        self.mute_icon = icon("\uf028")
        self.mute_btn.add(self.mute_icon)
        self.mute_btn.set_tooltip_text("Mudo")
        self.mute_btn.get_style_context().add_class("icon-btn")
        self.mute_btn.connect("clicked", lambda _b: run_async(toggle_system_mute, lambda _r: self.load()))
        vrow.pack_start(self.mute_btn, False, False, 0)
        self.vol_card.pack_start(vrow, False, False, 0)
        grid.attach(self.vol_card, 2, 1, 1, 1)
        self.pack_start(grid, False, False, 0)

        self.info_card = card(spacing=4)
        self.info_lbls: dict[str, Gtk.Label] = {}
        for key, glyph, title in (
            ("window", "\uf2d0", "Janela ativa"),
            ("workspace", "\uf009", "Workspace"),
            ("host", "\uf109", "Máquina"),
            ("uptime", "\uf017", "Ligado há"),
        ):
            r = Gtk.Box(spacing=8)
            ic = icon(glyph, "accent")
            ic.set_width_chars(2)
            r.pack_start(ic, False, False, 0)
            r.pack_start(label(title, "muted"), False, False, 0)
            v = label("–", "card-text", xalign=1.0, ellipsize=True)
            r.pack_end(v, True, True, 0)
            self.info_lbls[key] = v
            self.info_card.pack_start(r, False, False, 0)
        self.pack_start(self.info_card, True, True, 0)

    def get_subtitle(self) -> str:
        s = self.snap
        return f"{s['host']} · {s['os']}" if s else "lendo sensores…"

    def on_show(self) -> None:
        super().on_show()
        self.load()

    def tick(self, dt: float, frame: int) -> None:
        if frame % 75 == 0:  # ~2.5 s
            self.load()

    def load(self) -> None:
        if self._busy:
            return
        self._busy = True

        def _done(snap: dict[str, Any] | None) -> None:
            self._busy = False
            if snap:
                self.update(snap)

        run_async(system_snapshot, _done)

    def update(self, s: dict[str, Any]) -> None:
        self.snap = s
        self.m_cpu.set(s["cpu"] / 100, f"{s['cpu']:.0f}%", "uso total")
        self.m_ram.set(s["ram_pct"] / 100, f"{s['ram_pct']:.0f}%", f"{s['ram_used_gb']:.1f} / {s['ram_total_gb']:.1f} GB")
        self.m_disk.set(s["disk_pct"] / 100, f"{s['disk_pct']:.0f}%", f"{s['disk_free_gb']:.0f} GB livres")
        if s["cpu_temp"] is not None:
            self.m_temp.set(s["cpu_temp"] / 100, f"{s['cpu_temp']:.0f}°C", "sensor mais quente", warn=0.75, bad=0.88)
        else:
            self.m_temp.set(None, "–", "sem sensor")
        if s["battery"] is not None:
            st = "carregando" if s["charging"] else "na bateria"
            frac = s["battery"] / 100
            self.m_bat.set(frac, f"{s['battery']}%", st, warn=2.0, bad=2.0)
            if frac < 0.2 and not s["charging"]:
                self.m_bat.bar.get_style_context().add_class("meter-bad")
        else:
            self.m_bat.set(None, "–", "desktop / sem bateria")
        if s["volume"] is not None:
            self.vol_val.set_text("mudo" if s["muted"] else f"{s['volume']}%")
            self.mute_icon.set_text("\uf026" if s["muted"] else "\uf028")
            if not self._vol_drag:
                self.vol_scale.set_value(s["volume"])
        self.info_lbls["window"].set_text(s["window"] or "área de trabalho")
        self.info_lbls["workspace"].set_text(s["workspace"] or "–")
        self.info_lbls["host"].set_text(s["host"])
        self.info_lbls["uptime"].set_text(s["uptime"] or "–")

    def _on_vol_release(self, *_a: object) -> bool:
        v = int(self.vol_scale.get_value())
        self._vol_drag = False
        self.vol_val.set_text(f"{v}%")
        run_async(lambda: set_system_volume(v), lambda _r: None)
        return False
