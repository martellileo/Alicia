"""
Ponto de entrada da Alicia - Assistente de IA Local com Neurônios Artificiais.
Usa Wayland Layer-Shell (wlr-layer-shell) para integrar-se ao topo esquerdo
ao lado da menubar do Noctalia em todas as áreas de trabalho do Hyprland.
"""

from __future__ import annotations

import os
import signal

# Garante backend Wayland nativo para o protocolo wlr-layer-shell
os.environ["GDK_BACKEND"] = "wayland"

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from alicia.brain import ArtificialBrain  # noqa: E402
from alicia.ui.overlay_bar import AliciaOverlayBar  # noqa: E402


def main() -> int:
    brain = ArtificialBrain()
    overlay = AliciaOverlayBar(brain)
    overlay.connect("destroy", Gtk.main_quit)
    overlay.show_all()

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, Gtk.main_quit)
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
