"""VPET design system — Freebuff/Buffy-inspired Snow & Midnight themes.

Light "Snow Cozy":  #F9FAF9 canvas, white elevated cards, charcoal text,
hairline borders, fresh sage primary.  Dark "Midnight Studio": deep
charcoal surfaces, same sage accent.  Applied app-wide so dialogs, the
Companion Hub, menus, HUD and toasts share one crisp visual language.
Colour-swatch buttons keep their own inline background (they *are* the
colour being picked).
"""
from __future__ import annotations

LIGHT = dict(
    bg="#F9FAF9", canvas="#F9FAF9", card="#FFFFFF", elevated="#FFFFFF",
    text="#181A19", sub="#6B726E", border="#E6EAE6", hairline="#E6EAE6",
    accent="#6DA34D", accent_hover="#7FAE62", accent_text="#FFFFFF",
    amber="#E8A33D", coral="#E8735A",
    button="#F1F4F1", button_hover="#E6EAE6", menu="#FFFFFF", sidebar="#F1F4F1",
)
DARK = dict(
    bg="#111315", canvas="#111315", card="#191C20", elevated="#1F2329",
    text="#F2F4F3", sub="#9AA39E", border="#262B31", hairline="#262B31",
    accent="#7BB659", accent_hover="#8FC46E", accent_text="#0E140B",
    amber="#E8A33D", coral="#FF8A70",
    button="#23282E", button_hover="#2C3238", menu="#191C20", sidebar="#16191D",
)

_FONT = 'font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;'


def _qss(c):
    return f"""
QDialog, QWidget {{ background: {c['bg']}; color: {c['text']}; {_FONT} font-size: 13px; }}
QWidget#hubSidebar {{ background: transparent; border-right: 1px solid {c['hairline']}; }}
QWidget#hubTitlebar {{ background: transparent; }}
QFrame#dioramaCard {{ background: transparent; }}
QFrame#hubCard {{ background: {c['card']}; border: 1px solid {c['hairline']}; border-radius: 18px; }}
QFrame#navIndicator {{ background: {c['accent']}; border-radius: 1px; }}
QPushButton#titleBtn {{ background: transparent; border: none; border-radius: 8px; padding: 5px; }}
QPushButton#titleBtn:hover {{ background: {c['button_hover']}; }}
QFrame#paletteCard {{ background: {c['card']}; border: 1px solid {c['hairline']}; border-radius: 16px; }}
QFrame#dioramaCard {{ background: {c['card']}; border: 1px solid {c['hairline']}; border-radius: 16px; }}
QFrame#card:hover {{ border: 1px solid {c['accent']}; }}
QFrame#card, QFrame#previewCard, QWidget#previewCard, QGroupBox {{
    background: {c['card']}; border: 1px solid {c['hairline']}; border-radius: 16px; }}
QGroupBox {{ margin-top: 16px; padding-top: 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px; color: {c['text']}; }}
QLabel#h1 {{ font-size: 19px; font-weight: 700; color: {c['text']}; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; color: {c['text']}; }}
QLabel#hint {{ color: {c['sub']}; font-size: 12px; }}
QLabel#badge {{ background: {c['button']}; border: 1px solid {c['hairline']};
    border-radius: 9px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QPushButton {{ background: {c['button']}; border: 1px solid {c['hairline']};
    border-radius: 11px; padding: 7px 13px; {_FONT} }}
QPushButton:hover {{ background: {c['button_hover']}; }}
QPushButton:pressed {{ background: {c['border']}; }}
QPushButton#primaryBtn {{ background: {c['accent']}; color: {c['accent_text']};
    border: none; font-weight: 600; border-radius: 11px; padding: 8px 14px; }}
QPushButton#primaryBtn:hover {{ background: {c['accent_hover']}; }}
QPushButton#navBtn {{ background: transparent; border: none; border-radius: 10px;
    padding: 9px 12px; text-align: left; font-size: 13px; }}
QPushButton#navBtn:hover {{ background: {c['button_hover']}; }}
QPushButton#navBtn:checked {{ background: {c['accent']}; color: {c['accent_text']}; font-weight: 600; }}
QPushButton#pillBtn {{ border-radius: 13px; padding: 5px 12px; font-size: 12px; }}
QPushButton#pillBtn:checked {{ background: {c['accent']}; color: {c['accent_text']}; border: none; }}
QComboBox, QLineEdit, QSpinBox {{ background: {c['card']}; border: 1px solid {c['hairline']};
    border-radius: 10px; padding: 6px 10px; selection-background-color: {c['accent']}; {_FONT} }}
QLineEdit#chatInput {{ border-radius: 14px; padding: 9px 14px; font-size: 13px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['hairline']};
    border-radius: 10px; padding: 4px; selection-background-color: {c['button_hover']}; }}
QSlider::groove:horizontal {{ height: 6px; background: {c['border']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -5px 0;
    background: {c['accent']}; border: 2px solid {c['card']}; border-radius: 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QCheckBox {{ spacing: 8px; }}
QProgressBar {{ background: {c['button']}; border: 1px solid {c['hairline']};
    border-radius: 8px; min-height: 14px; text-align: center; font-size: 11px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 7px; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border: none; padding: 3px 6px; }}
QMenu {{ background: {c['menu']}; color: {c['text']}; border: 1px solid {c['hairline']};
    border-radius: 12px; padding: 6px; {_FONT} }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c['button_hover']}; }}
QMenu::separator {{ height: 1px; background: {c['hairline']}; margin: 5px 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
"""


def app_qss(dark=False):
    return _qss(DARK if dark else LIGHT)


def menu_qss(dark=False):
    c = DARK if dark else LIGHT
    return f"""
QMenu {{ background: {c['menu']}; color: {c['text']}; border: 1px solid {c['hairline']};
  border-radius: 12px; padding: 6px; {_FONT} font-size: 13px; }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c['button_hover']}; }}
QMenu::item:disabled {{ color: {c['sub']}; }}
QMenu::separator {{ height: 1px; background: {c['hairline']}; margin: 5px 10px; }}
"""


def bubble_colors(dark=False):
    """(fill, border, text) for speech bubbles / toasts / HUD cards."""
    c = DARK if dark else LIGHT
    return c["card"], c["hairline"], c["text"]


def apply_theme(app, dark=False):
    app.setStyleSheet(app_qss(dark))
