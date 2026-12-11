"""Cozy QSS theme for VPet dialogs/menus (light cream / dark cocoa).

Applied at the QApplication level so the Pet Creator, tray menu, pet
context menus and message boxes all share one handcrafted look instead
of raw default Qt widgets.  Colour swatch buttons keep their own inline
background (they *are* the colour being picked).
"""
from __future__ import annotations

LIGHT = dict(
    bg="#fff8ee", card="#ffffff", text="#4a3a2c", sub="#8a6f4d",
    border="#ecd9bd", accent="#ffb45e", accent_hover="#ff9d3d",
    button="#ffe9c9", button_hover="#ffdca6", menu="#fffdf8",
)
DARK = dict(
    bg="#2c2320", card="#3a2e29", text="#f2e6d5", sub="#c8a882",
    border="#5a4636", accent="#ffb45e", accent_hover="#ffc47e",
    button="#4d3828", button_hover="#63452e", menu="#332922",
)


def app_qss(dark=False):
    c = DARK if dark else LIGHT
    return f"""
QDialog, QWidget {{ background: {c['bg']}; color: {c['text']};
    font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 13px; }}
QGroupBox {{ background: {c['card']}; border: 1px solid {c['border']};
    border-radius: 14px; margin-top: 16px; padding-top: 10px; font-weight: bold; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px;
    color: {c['text']}; }}
QFrame#previewCard, QWidget#previewCard {{ background: {c['card']};
    border: 1px solid {c['border']}; border-radius: 16px; }}
QPushButton {{ background: {c['button']}; border: 1px solid {c['border']};
    border-radius: 10px; padding: 6px 12px; }}
QPushButton:hover {{ background: {c['button_hover']}; }}
QPushButton:pressed {{ background: {c['accent']}; }}
QPushButton#primaryBtn {{ background: {c['accent']}; color: #4a2c08; font-weight: bold; }}
QPushButton#primaryBtn:hover {{ background: {c['accent_hover']}; }}
QComboBox, QLineEdit {{ background: {c['card']}; border: 1px solid {c['border']};
    border-radius: 9px; padding: 5px 9px; selection-background-color: {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['border']};
    border-radius: 9px; padding: 4px; selection-background-color: {c['button_hover']}; }}
QSlider::groove:horizontal {{ height: 6px; background: {c['border']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -5px 0;
    background: {c['accent']}; border: 2px solid {c['card']}; border-radius: 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QLabel#hint {{ color: {c['sub']}; }}
QMenu {{ background: {c['menu']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c['button_hover']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
QCheckBox {{ spacing: 8px; }}
"""


def menu_qss(dark=False):
    c = DARK if dark else LIGHT
    return f"""
QMenu {{ background: {c['menu']}; color: {c['text']}; border: 1px solid {c['border']};
  border-radius: 12px; padding: 6px; font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 13px; }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c['button_hover']}; }}
QMenu::item:disabled {{ color: {c['sub']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 10px; }}
"""


def apply_theme(app, dark=False):
    app.setStyleSheet(app_qss(dark))
