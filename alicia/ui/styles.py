"""Folha de estilos GTK da Alicia (paleta grafite + azul do selo)."""

ICON_FONT = '"JetBrainsMono Nerd Font", "Symbols Nerd Font", "FantasqueSansM Nerd Font", monospace'

CSS_STYLES = (
    """
window#cleo-layer-window,
eventbox {
    background-color: transparent;
}

/* ---------- containers de estado ---------- */
.cleo-pill-collapsed {
    background-color: rgba(17, 19, 27, 0.95);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 13px;
    padding: 0;
}

.cleo-popup-alert {
    background-color: rgba(17, 19, 27, 0.97);
    border: 1px solid rgba(59, 130, 246, 0.55);
    border-radius: 16px;
    padding: 8px 11px 9px 6px;
}

.cleo-panel-expanded {
    background-color: rgba(15, 17, 24, 0.97);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 18px;
    padding: 0;
}

/* ---------- sidebar ---------- */
.sidebar {
    background-color: rgba(255, 255, 255, 0.025);
    border-right: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 18px 0 0 18px;
    padding: 12px 8px 10px 8px;
}

.sb-name {
    color: #f8fafc;
    font-weight: 800;
    font-size: 14px;
}

.sb-status {
    color: #94a3b8;
    font-size: 10px;
}

.sb-dop-label {
    color: #93b8fb;
    font-size: 9.5px;
    font-weight: 700;
}

progressbar.sb-dop trough {
    min-height: 4px;
    border-radius: 3px;
    background-color: rgba(255, 255, 255, 0.07);
    border: none;
}

progressbar.sb-dop progress {
    min-height: 4px;
    border-radius: 3px;
    background-color: #3b82f6;
    border: none;
}

.sb-section {
    color: rgba(148, 163, 184, 0.55);
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    margin: 8px 0 2px 10px;
}

button.nav-item {
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    border-radius: 10px;
    padding: 5px 10px;
    min-height: 26px;
}

button.nav-item:hover {
    background-color: rgba(255, 255, 255, 0.05);
}

button.nav-item .nav-icon {
    color: rgba(203, 213, 225, 0.55);
}

button.nav-item .nav-label {
    color: rgba(226, 232, 240, 0.70);
    font-size: 12px;
    font-weight: 600;
}

button.nav-item-active {
    background-color: rgba(59, 130, 246, 0.16);
}

button.nav-item-active .nav-icon,
button.nav-item-active .nav-label {
    color: #ffffff;
}

.nav-indicator {
    background-color: transparent;
    border-radius: 2px;
    min-width: 3px;
}

button.nav-item-active .nav-indicator {
    background-color: #3b82f6;
}

.nav-badge {
    color: #cbd5e1;
    background-color: rgba(255, 255, 255, 0.07);
    border-radius: 8px;
    padding: 0 6px;
    font-size: 9.5px;
    font-weight: 700;
}

.sb-now-playing {
    background-color: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-radius: 11px;
    padding: 6px 8px;
}

/* ---------- ícones (Nerd Font) ---------- */
.icon {
    font-family: """
    + ICON_FONT
    + """;
    font-size: 13px;
}

.icon-lg { font-size: 20px; }
.icon-xl { font-size: 38px; }

/* ---------- cabeçalho do conteúdo ---------- */
.content-area {
    padding: 14px 16px 12px 16px;
}

.page-title {
    color: #f8fafc;
    font-size: 18px;
    font-weight: 800;
}

.page-subtitle {
    color: #94a3b8;
    font-size: 11px;
}

button.icon-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    border-radius: 9px;
    padding: 3px 8px;
    color: #94a3b8;
    min-height: 24px;
    min-width: 24px;
}

button.icon-btn:hover {
    color: #f8fafc;
    background-color: rgba(255, 255, 255, 0.07);
}

button.close-btn:hover {
    color: #ffffff;
    background-color: rgba(239, 68, 68, 0.75);
}

/* ---------- cards ---------- */
.card {
    background-color: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 14px;
    padding: 12px 14px;
}

.card-clickable:hover {
    background-color: rgba(255, 255, 255, 0.055);
    border-color: rgba(59, 130, 246, 0.35);
}

.card-title {
    color: #94a3b8;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.6px;
}

.card-value {
    color: #f8fafc;
    font-size: 22px;
    font-weight: 800;
}

.card-text {
    color: #e2e8f0;
    font-size: 11.5px;
}

.muted {
    color: #94a3b8;
    font-size: 10.5px;
}

.accent { color: #93b8fb; }

.hero-greeting {
    color: #f8fafc;
    font-size: 20px;
    font-weight: 800;
}

.hero-sub {
    color: #cbd5e1;
    font-size: 12px;
}

/* ---------- barras de progresso / sliders ---------- */
progressbar.meter trough {
    min-height: 5px;
    border-radius: 3px;
    background-color: rgba(255, 255, 255, 0.07);
    border: none;
}

progressbar.meter progress {
    min-height: 5px;
    border-radius: 3px;
    background-color: #3b82f6;
    border: none;
}

progressbar.meter-warn progress { background-color: #f59e0b; }
progressbar.meter-bad progress { background-color: #ef4444; }

scale.slider trough {
    min-height: 4px;
    border-radius: 3px;
    background-color: rgba(255, 255, 255, 0.10);
    border: none;
}

scale.slider highlight {
    border-radius: 3px;
    background-color: #3b82f6;
    border: none;
}

scale.slider slider {
    min-width: 12px;
    min-height: 12px;
    margin: -5px;
    border-radius: 50%;
    background-image: none;
    background-color: #f8fafc;
    border: none;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.5);
}

/* ---------- player ---------- */
.np-title {
    color: #f8fafc;
    font-size: 17px;
    font-weight: 800;
}

.np-artist {
    color: #cbd5e1;
    font-size: 12.5px;
}

.np-album {
    color: #94a3b8;
    font-size: 11px;
}

.art-frame {
    background-color: rgba(255, 255, 255, 0.04);
    border-radius: 14px;
}

button.media-btn {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    border: none;
    box-shadow: none;
    border-radius: 50%;
    color: #e2e8f0;
    min-width: 38px;
    min-height: 38px;
    padding: 0;
}

button.media-btn:hover {
    background-color: rgba(255, 255, 255, 0.11);
}

button.media-btn-main {
    background-color: #3b82f6;
    color: #ffffff;
    min-width: 50px;
    min-height: 50px;
}

button.media-btn-main:hover {
    background-color: #5b97f8;
}

button.media-btn-sm {
    min-width: 26px;
    min-height: 26px;
}

/* ---------- agenda ---------- */
.day-header {
    color: #93b8fb;
    font-size: 11px;
    font-weight: 800;
    margin-top: 8px;
}

.agenda-row {
    background-color: rgba(255, 255, 255, 0.03);
    border-radius: 10px;
    padding: 6px 10px;
}

.agenda-row:hover {
    background-color: rgba(255, 255, 255, 0.055);
}

.agenda-time {
    color: #cbd5e1;
    font-size: 11px;
    font-weight: 700;
    font-family: monospace;
}

.agenda-title {
    color: #f1f5f9;
    font-size: 12px;
}

.agenda-title-done {
    color: #64748b;
    font-size: 12px;
}

.agenda-meta {
    color: #64748b;
    font-size: 10px;
}

.chip {
    color: #93b8fb;
    background-color: rgba(59, 130, 246, 0.14);
    border-radius: 7px;
    padding: 1px 7px;
    font-size: 9.5px;
    font-weight: 700;
}

checkbutton.task-check check {
    background-image: none;
    background-color: transparent;
    border: 1.5px solid rgba(148, 163, 184, 0.6);
    border-radius: 6px;
    min-width: 14px;
    min-height: 14px;
}

checkbutton.task-check check:checked {
    background-color: #3b82f6;
    border-color: #3b82f6;
    color: #ffffff;
}

calendar.mini-cal {
    background-color: transparent;
    color: #cbd5e1;
    border: none;
    padding: 2px;
    font-size: 11px;
}

calendar.mini-cal.header {
    color: #f8fafc;
    background-color: transparent;
    border: none;
}

calendar.mini-cal.button {
    color: #94a3b8;
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
}

calendar.mini-cal:selected {
    background-color: #3b82f6;
    color: #ffffff;
    border-radius: 6px;
}

calendar.mini-cal.highlight {
    color: #64748b;
    font-weight: 700;
}

calendar.mini-cal:indeterminate {
    color: rgba(148, 163, 184, 0.30);
}

/* ---------- chat ---------- */
.cleo-scroll {
    background-color: transparent;
    border: none;
}

.bubble-response {
    background-color: rgba(241, 244, 250, 0.96);
    color: #151821;
    border-radius: 13px 13px 13px 4px;
    padding: 7px 11px;
    font-size: 12px;
}

.bubble-question {
    background-color: #3b82f6;
    color: #ffffff;
    border-radius: 13px 13px 4px 13px;
    padding: 7px 11px;
    font-size: 12px;
}

button.chat-fb-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    color: #64748b;
    padding: 1px 5px;
    min-width: 20px;
    min-height: 18px;
    font-size: 11px;
    border-radius: 6px;
}

button.chat-fb-btn:hover {
    background-color: rgba(148, 163, 184, 0.14);
    color: #cbd5e1;
}

button.chat-fb-up {
    color: #34d399;
    background-color: rgba(52, 211, 153, 0.14);
}

button.chat-fb-down {
    color: #f87171;
    background-color: rgba(248, 113, 113, 0.14);
}

entry.cleo-chat-input {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    color: #f8fafc;
    caret-color: #93b8fb;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 7px 12px;
    font-size: 12px;
    box-shadow: none;
}

entry.cleo-chat-input:focus {
    border-color: rgba(59, 130, 246, 0.75);
    background-color: rgba(255, 255, 255, 0.07);
}

button.send-btn {
    background-image: none;
    background-color: #3b82f6;
    color: #ffffff;
    border: none;
    box-shadow: none;
    border-radius: 11px;
    min-width: 34px;
    min-height: 32px;
    padding: 0 8px;
}

button.send-btn:hover { background-color: #5b97f8; }

/* ---------- pop-up de ação ---------- */
.popup-title {
    color: #93b8fb;
    font-weight: 700;
    font-size: 11px;
}

.popup-desc {
    color: #e2e8f0;
    font-size: 11px;
}

button.popup-btn-confirm {
    background-image: none;
    background-color: #3b82f6;
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 10.5px;
    font-weight: 600;
    box-shadow: none;
}

button.popup-btn-confirm:hover { background-color: #5b97f8; }

button.popup-btn-dismiss {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    color: #94a3b8;
    border: none;
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 10.5px;
    box-shadow: none;
}

button.popup-btn-dismiss:hover {
    color: #f8fafc;
    background-color: rgba(255, 255, 255, 0.10);
}

button.ghost-btn {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    color: #cbd5e1;
    border: none;
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 11px;
    box-shadow: none;
}

button.ghost-btn:hover {
    color: #ffffff;
    background-color: rgba(255, 255, 255, 0.10);
}

.neuron-stat-text {
    color: #cbd5e1;
    font-size: 11px;
}

combobox.player-combo button {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    color: #cbd5e1;
    border: none;
    border-radius: 8px;
    box-shadow: none;
    padding: 1px 8px;
    font-size: 10.5px;
}
"""
).encode("utf-8")
