"""Página Clima: condição atual, próximas horas e próximos 7 dias (Open-Meteo)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from alicia.services.system import weather_snapshot  # noqa: E402
from alicia.ui.pages.base import Page, card, clear_box, icon, label, run_async  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class WeatherPage(Page):
    name = "weather"
    title = "Clima"
    nav_icon = "\ue302"
    nav_label = "Clima"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.data: dict[str, Any] | None = None

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_width(False)
        scroll.set_propagate_natural_height(False)
        scroll.get_style_context().add_class("cleo-scroll")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_margin_end(4)
        scroll.add(content)
        self.pack_start(scroll, True, True, 0)

        top = Gtk.Box(spacing=10)
        content.pack_start(top, False, False, 0)

        self.now_card = card(spacing=16, orientation=Gtk.Orientation.HORIZONTAL)
        self.now_icon = icon("\ue312", "icon-xl", "accent")
        self.now_card.pack_start(self.now_icon, False, False, 6)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        col.set_valign(Gtk.Align.CENTER)
        self.temp_lbl = label("--°", "hero-greeting")
        self.desc_lbl = label("carregando…", "hero-sub")
        self.feels_lbl = label("", "muted")
        col.pack_start(self.temp_lbl, False, False, 0)
        col.pack_start(self.desc_lbl, False, False, 0)
        col.pack_start(self.feels_lbl, False, False, 0)
        self.now_card.pack_start(col, True, True, 0)
        top.pack_start(self.now_card, True, True, 0)

        self.details_card = card(spacing=4)
        self.details_card.set_size_request(200, -1)
        top.pack_start(self.details_card, False, False, 0)

        hourly_card = card(spacing=4)
        hourly_card.pack_start(label("PRÓXIMAS HORAS", "card-title"), False, False, 0)
        self.hourly_box = Gtk.Box(spacing=0)
        self.hourly_box.set_homogeneous(True)
        hourly_card.pack_start(self.hourly_box, False, False, 2)
        content.pack_start(hourly_card, False, False, 0)

        daily_card = card(spacing=2)
        daily_card.pack_start(label("PRÓXIMOS 7 DIAS", "card-title"), False, False, 0)
        self.daily_box = Gtk.Box(spacing=0)
        self.daily_box.set_homogeneous(True)
        daily_card.pack_start(self.daily_box, True, True, 2)
        content.pack_start(daily_card, True, True, 0)

    def get_subtitle(self) -> str:
        d = self.data
        return f"{d['city']} · Open-Meteo" if d else "Open-Meteo"

    def on_show(self) -> None:
        super().on_show()
        self.load()

    def load(self, force: bool = False) -> None:
        run_async(lambda: weather_snapshot(force), self.update)

    def update(self, data: dict[str, Any] | None) -> None:
        if not data:
            self.desc_lbl.set_text("sem conexão com o serviço de clima")
            return
        self.data = data
        self.now_icon.set_text(data["icon"])
        self.temp_lbl.set_text(f"{round(data['temp'])}°C")
        self.desc_lbl.set_text(data["desc"].capitalize())
        self.feels_lbl.set_text(f"sensação de {round(data['feels'])}°C  ·  {data['city']}")

        clear_box(self.details_card)
        today = data["daily"][0] if data["daily"] else {}
        for glyph, txt in (
            ("\ue373", f"Umidade {data['humidity']}%"),
            ("\ue34b", f"Vento {round(data['wind'])} km/h"),
            ("\ue371", f"Chuva {today.get('rain', 0)}%"),
            ("\ue34c", f"Nascer {today.get('sunrise', '')}"),
            ("\ue34d", f"Pôr do sol {today.get('sunset', '')}"),
        ):
            r = Gtk.Box(spacing=8)
            ic = icon(glyph, "accent")
            ic.set_width_chars(2)
            r.pack_start(ic, False, False, 0)
            r.pack_start(label(txt, "card-text"), False, False, 0)
            self.details_card.pack_start(r, False, False, 0)
        self.details_card.show_all()

        clear_box(self.hourly_box)
        for h in data["hourly"]:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.pack_start(label(h["hour"], "muted", xalign=0.5), False, False, 0)
            col.pack_start(icon(h["icon"], "icon-lg", "accent"), False, False, 2)
            col.pack_start(label(f"{round(h['temp'])}°", "card-text", xalign=0.5), False, False, 0)
            col.pack_start(label(f"{h['rain']}%" if h["rain"] else "", "muted", xalign=0.5), False, False, 0)
            self.hourly_box.pack_start(col, True, True, 0)
        self.hourly_box.show_all()

        clear_box(self.daily_box)
        for d in data["daily"]:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.set_valign(Gtk.Align.CENTER)
            col.pack_start(label(d["label"], "card-text", xalign=0.5), False, False, 0)
            col.pack_start(icon(d["icon"], "icon-lg", "accent"), False, False, 4)
            col.pack_start(label(f"{round(d['max'])}°", "card-text", xalign=0.5), False, False, 0)
            col.pack_start(label(f"{round(d['min'])}°", "muted", xalign=0.5), False, False, 0)
            col.pack_start(label(f"\ue371 {d['rain']}%", "muted", xalign=0.5), False, False, 0)
            self.daily_box.pack_start(col, True, True, 0)
        self.daily_box.show_all()
