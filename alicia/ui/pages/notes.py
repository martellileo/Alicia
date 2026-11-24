"""Página Notas: navegador de notas Markdown em ~/Documentos/AliciaNotas."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from alicia.services.notes import (  # noqa: E402
    clear_done_notes,
    delete_note,
    get_notes_dir,
    list_notes,
    read_note,
    toggle_note_done,
)
from alicia.ui.pages.base import Page, card, clear_box, icon, label  # noqa: E402
from alicia.ui.pages.chat import _md_to_pango  # noqa: E402

if TYPE_CHECKING:
    from alicia.ui.overlay_bar import AliciaOverlayBar


class NotesPage(Page):
    name = "notes"
    title = "Notas"
    nav_icon = "\uf249"
    nav_label = "Notas"

    def __init__(self, app: AliciaOverlayBar) -> None:
        super().__init__(app)
        self.set_spacing(8)
        self._notes: list[dict[str, Any]] = []
        self._selected_slug: str | None = None

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(root, True, True, 0)

        # --- Coluna Esquerda: Busca + Lista de Notas ---
        left_card = card(spacing=6)
        left_card.set_size_request(200, -1)

        search_row = Gtk.Box(spacing=6)
        self.search_entry = Gtk.Entry()
        self.search_entry.set_placeholder_text("Buscar notas…")
        self.search_entry.get_style_context().add_class("cleo-chat-input")
        self.search_entry.connect("changed", lambda _e: self._render_list())
        search_row.pack_start(self.search_entry, True, True, 0)
        left_card.pack_start(search_row, False, False, 0)

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_propagate_natural_width(False)
        list_scroll.set_propagate_natural_height(False)
        list_scroll.get_style_context().add_class("cleo-scroll")
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        list_scroll.add(self.list_box)
        left_card.pack_start(list_scroll, True, True, 0)

        foot = Gtk.Box(spacing=4)
        btn_ref = Gtk.Button(label="atualizar")
        btn_ref.get_style_context().add_class("ghost-btn")
        btn_ref.connect("clicked", lambda _b: self.refresh())
        foot.pack_start(btn_ref, True, True, 0)

        btn_dir = Gtk.Button(label="pasta")
        btn_dir.get_style_context().add_class("ghost-btn")
        btn_dir.connect("clicked", lambda _b: self._open_path(str(get_notes_dir())))
        foot.pack_start(btn_dir, True, True, 0)

        self.btn_clear_done = Gtk.Button(label="limpar feitas")
        self.btn_clear_done.get_style_context().add_class("ghost-btn")
        self.btn_clear_done.connect("clicked", lambda _b: self._clear_done())
        foot.pack_start(self.btn_clear_done, True, True, 0)
        left_card.pack_start(foot, False, False, 0)

        root.pack_start(left_card, False, False, 0)

        # --- Coluna Direita: Leitor da Nota ---
        right_card = card(spacing=8)

        head = Gtk.Box(spacing=8)
        head_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.note_title_lbl = label("Selecione uma nota", "card-value", ellipsize=True)
        self.note_meta_lbl = label("", "muted", ellipsize=True)
        head_info.pack_start(self.note_title_lbl, False, False, 0)
        head_info.pack_start(self.note_meta_lbl, False, False, 0)
        head.pack_start(head_info, True, True, 0)

        self.btn_open_file = Gtk.Button(label="abrir .md")
        self.btn_open_file.get_style_context().add_class("ghost-btn")
        self.btn_open_file.set_valign(Gtk.Align.CENTER)
        self.btn_open_file.connect("clicked", lambda _b: self._open_selected_file())
        head.pack_end(self.btn_open_file, False, False, 0)

        self.btn_del_note = Gtk.Button(label="apagar")
        self.btn_del_note.get_style_context().add_class("ghost-btn")
        self.btn_del_note.set_valign(Gtk.Align.CENTER)
        self.btn_del_note.connect("clicked", lambda _b: self._delete_selected())
        head.pack_end(self.btn_del_note, False, False, 0)

        self.btn_toggle_done = Gtk.Button(label="marcar feita")
        self.btn_toggle_done.get_style_context().add_class("ghost-btn")
        self.btn_toggle_done.set_valign(Gtk.Align.CENTER)
        self.btn_toggle_done.connect("clicked", lambda _b: self._toggle_selected_done())
        head.pack_end(self.btn_toggle_done, False, False, 0)
        right_card.pack_start(head, False, False, 0)

        body_scroll = Gtk.ScrolledWindow()
        body_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        body_scroll.set_propagate_natural_width(False)
        body_scroll.set_propagate_natural_height(False)
        body_scroll.get_style_context().add_class("cleo-scroll")

        self.body_lbl = Gtk.Label()
        self.body_lbl.set_xalign(0.0)
        self.body_lbl.set_yalign(0.0)
        self.body_lbl.set_line_wrap(True)
        self.body_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.body_lbl.set_max_width_chars(52)
        self.body_lbl.set_selectable(True)
        self.body_lbl.get_style_context().add_class("card-text")
        self.body_lbl.set_margin_end(6)
        body_scroll.add(self.body_lbl)
        right_card.pack_start(body_scroll, True, True, 0)

        root.pack_start(right_card, True, True, 0)
        self.refresh()

    def get_subtitle(self) -> str:
        total = len(self._notes)
        pending = sum(1 for n in self._notes if not n.get("done"))
        done = total - pending
        return f"{pending} pendente{'s' if pending != 1 else ''} · {done} feita{'s' if done != 1 else ''} em ~/Documentos/AliciaNotas"

    def badge(self) -> str:
        pending = sum(1 for n in self._notes if not n.get("done"))
        return str(pending) if pending else ""

    def on_show(self) -> None:
        super().on_show()
        self.refresh()

    def refresh(self) -> None:
        self._notes = list_notes(limit=50)
        if self._notes and (not self._selected_slug or not any(n["slug"] == self._selected_slug for n in self._notes)):
            self._selected_slug = self._notes[0]["slug"]
        elif not self._notes:
            self._selected_slug = None
        self._render_list()
        self._render_selected()

    def _render_list(self) -> None:
        clear_box(self.list_box)
        q = self.search_entry.get_text().strip().lower()
        filtered = [
            n for n in self._notes
            if not q or q in n["title"].lower() or q in n.get("tags", "").lower()
        ]
        if not filtered:
            msg = "Nenhuma nota salva ainda." if not self._notes else "Nenhuma nota corresponde à busca."
            self.list_box.pack_start(label(msg, "muted", wrap=True), False, False, 4)
        else:
            for item in filtered:
                btn = Gtk.Button()
                btn.get_style_context().add_class("agenda-row")
                if item["slug"] == self._selected_slug:
                    btn.get_style_context().add_class("nav-item-active")

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                prefix = "✓ " if item.get("done") else "• "
                title_cls = "muted" if item.get("done") else "card-text"
                col.pack_start(label(prefix + item["title"], title_cls, ellipsize=True, max_chars=20), False, False, 0)
                meta = item["tags"] or item["mtime"]
                col.pack_start(label(meta, "muted", ellipsize=True, max_chars=22), False, False, 0)
                btn.add(col)
                btn.connect("clicked", lambda _b, slug=item["slug"]: self._select_note(slug))
                self.list_box.pack_start(btn, False, False, 0)
        self.list_box.show_all()

    def _select_note(self, slug: str) -> None:
        self._selected_slug = slug
        self._render_list()
        self._render_selected()

    def _render_selected(self) -> None:
        item = next((n for n in self._notes if n["slug"] == self._selected_slug), None)
        if not item:
            self.note_title_lbl.set_text("Nenhuma nota selecionada")
            self.note_meta_lbl.set_text("Peça no chat: 'Alicia, salva uma nota sobre…'")
            self.body_lbl.set_text(
                "Suas notas em Markdown ficarão organizadas aqui para leitura rápida.\n\n"
                "Você pode pedir no chat para salvar resumos de PDFs, aulas ou tópicos do TCC."
            )
            self.btn_open_file.set_sensitive(False)
            self.btn_del_note.set_sensitive(False)
            self.btn_toggle_done.set_sensitive(False)
            self.btn_toggle_done.set_label("marcar feita")
            return

        is_done = bool(item.get("done"))
        self.note_title_lbl.set_text(("✓ " if is_done else "") + item["title"])
        meta_parts = [p for p in (item.get("tags"), f"Atualizado {item['mtime']}") if p]
        self.note_meta_lbl.set_text("  ·  ".join(meta_parts))
        self.btn_open_file.set_sensitive(True)
        self.btn_del_note.set_sensitive(True)
        self.btn_toggle_done.set_sensitive(True)
        ctx = self.btn_toggle_done.get_style_context()
        if is_done:
            self.btn_toggle_done.set_label("✓ feita")
            ctx.remove_class("ghost-btn")
            ctx.add_class("popup-btn-confirm")
        else:
            self.btn_toggle_done.set_label("marcar feita")
            ctx.remove_class("popup-btn-confirm")
            ctx.add_class("ghost-btn")

        raw = read_note(item["slug"], max_chars=12000) or ""
        # Remove a primeira linha (# Título) pois já está no cabeçalho
        lines = raw.splitlines()
        if lines and lines[0].startswith("# "):
            raw = "\n".join(lines[1:]).lstrip()
        try:
            self.body_lbl.set_markup(_md_to_pango(raw))
        except Exception:
            self.body_lbl.set_text(raw)

    def _open_selected_file(self) -> None:
        item = next((n for n in self._notes if n["slug"] == self._selected_slug), None)
        if item:
            self._open_path(item["path"])

    def _toggle_selected_done(self) -> None:
        if not self._selected_slug:
            return
        toggle_note_done(self._selected_slug)
        self.refresh()
        self.app.refresh_badges()
        if self.app.current_page_name == "notes":
            self.app.header_sub.set_text(self.get_subtitle())

    def _delete_selected(self) -> None:
        if not self._selected_slug:
            return
        delete_note(self._selected_slug)
        self._selected_slug = None
        self.refresh()
        self.app.refresh_badges()
        if self.app.current_page_name == "notes":
            self.app.header_sub.set_text(self.get_subtitle())

    def _clear_done(self) -> None:
        clear_done_notes()
        self.refresh()
        self.app.refresh_badges()
        if self.app.current_page_name == "notes":
            self.app.header_sub.set_text(self.get_subtitle())

    @staticmethod
    def _open_path(path: str) -> None:
        subprocess.Popen(
            ["xdg-open", path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
