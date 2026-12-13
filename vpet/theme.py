"""VPet design system — Quiet Luxury: Alabaster Light & Obsidian Dark.

Alabaster Light: warm #FAF9F7 canvas, white elevated cards, 1px hairlines at
7% ink, crisp #161615 text, botanical sage accent used sparingly on primary
actions only.  Obsidian Dark: deep matte #0D0E10 canvas, #15171B cards,
7% white hairlines, off-white text, soft sage accent.

Applied app-wide (dialogs, Companion Hub, menus, HUD, toasts, palette) so the
whole product shares one calm visual language.  Labels are always transparent
— no grey rectangular strips behind text, ever.
"""
from __future__ import annotations

LIGHT = dict(
    bg="#FAF9F7", canvas="#FAF9F7", card="#FFFFFF", elevated="#FFFFFF",
    text="#161615", sub="#78756E",
    border="#ECEAE6", hairline="rgba(20,20,19,0.07)", hairline_solid="#ECEAE6",
    accent="#4F7D45", accent_hover="#5C8F50", accent_text="#FFFFFF",
    amber="#C08A3E", coral="#C4674F",
    button="#F3F1ED", button_hover="#EAE7E1", menu="#FFFFFF", sidebar="#FAF9F7",
    input="#FFFFFF", stage_top="#F4F2ED", stage_bottom="#EAE6DE",
    shadow="rgba(20,20,19,0.10)", ring_track="rgba(20,20,19,0.08)",
    overlay="rgba(255,255,255,0.96)", accent_soft="rgba(79,125,69,0.28)",
)

DARK = dict(
    bg="#0D0E10", canvas="#0D0E10", card="#15171B", elevated="#1A1D22",
    text="#F4F3EF", sub="#8A8D93",
    border="#23262B", hairline="rgba(255,255,255,0.07)", hairline_solid="#23262B",
    accent="#6FA563", accent_hover="#7FB672", accent_text="#0B120A",
    amber="#D0A45F", coral="#D98A73",
    button="#1B1E23", button_hover="#24282E", menu="#15171B", sidebar="#0D0E10",
    input="#121418", stage_top="#191C21", stage_bottom="#101215",
    shadow="rgba(0,0,0,0.45)", ring_track="rgba(255,255,255,0.09)",
    overlay="rgba(21,23,27,0.96)", accent_soft="rgba(111,165,99,0.32)",
)


def colors(dark=False):
    return DARK if dark else LIGHT


# Qt style sheets take only the first family (no fallback list), so use
# the platform UI face directly: crisp on Windows, no missing-glyph boxes.
_FONT = 'font-family: "Segoe UI";'


def _qss(c):
    return f"""
QWidget {{ color: {c['text']}; {_FONT} font-size: 13px; }}
QDialog {{ background: {c['bg']}; }}
QDialog#companionHub {{ background: transparent; border: none; }}
QWidget#hubPage {{ background: transparent; }}
QLabel {{ background: transparent; border: none; padding: 0px; }}
QLabel#h1 {{ font-size: 22px; font-weight: 600; color: {c['text']}; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; color: {c['text']}; }}
QLabel#heroName {{ font-size: 22px; font-weight: 600; color: {c['text']}; }}
QLabel#hint {{ color: {c['sub']}; font-size: 12px; }}
QLabel#micro {{ color: {c['sub']}; font-size: 11px; }}
QLabel#badge {{ background: transparent; color: {c['sub']}; border: none;
    font-size: 11px; font-weight: 500; padding: 0px; }}
QLabel#brandWord {{ font-size: 14px; font-weight: 600; letter-spacing: 0.6px; }}
QFrame#hairline {{ background: {c['hairline']}; border: none; max-height: 1px; min-height: 1px; }}
QFrame#hubCard {{ background: {c['card']}; border: 1px solid {c['hairline']};
    border-radius: 20px; }}
QFrame#card, QFrame#previewCard, QWidget#previewCard {{
    background: {c['card']}; border: 1px solid {c['hairline']}; border-radius: 16px; }}
QFrame#card:hover {{ border: 1px solid {c['border']}; }}
QWidget#hubSidebar {{ background: transparent; border: none; }}
QWidget#hubTitlebar {{ background: transparent; }}
QFrame#navIndicator {{ background: {c['accent']}; border-radius: 1px; }}
QGroupBox {{ background: {c['card']}; border: 1px solid {c['hairline']};
    border-radius: 16px; margin-top: 16px; padding-top: 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px;
    color: {c['text']}; }}
QPushButton {{ background: transparent; color: {c['text']};
    border: 1px solid {c['hairline']}; border-radius: 10px; padding: 7px 14px;
    {_FONT} }}
QPushButton:hover {{ background: {c['button_hover']}; }}
QPushButton:pressed {{ background: {c['button']}; }}
QPushButton:disabled {{ color: {c['sub']}; }}
QPushButton#primaryBtn {{ background: {c['accent']}; color: {c['accent_text']};
    border: none; font-weight: 600; border-radius: 10px; padding: 8px 16px; }}
QPushButton#primaryBtn:hover {{ background: {c['accent_hover']}; }}
QPushButton#ghostBtn {{ background: transparent; border: 1px solid {c['hairline']};
    border-radius: 10px; padding: 7px 13px; color: {c['text']}; }}
QPushButton#ghostBtn:hover {{ background: {c['button_hover']}; }}
QPushButton#pillBtn {{ background: transparent; border: 1px solid {c['hairline']};
    border-radius: 13px; padding: 5px 12px; font-size: 12px; }}
QPushButton#pillBtn:hover {{ background: {c['button_hover']}; }}
QPushButton#pillBtn:checked {{ background: {c['button_hover']}; color: {c['text']};
    border: 1px solid {c['border']}; font-weight: 600; }}
QPushButton#chipBtn {{ background: transparent; border: 1px solid {c['hairline']};
    border-radius: 14px; padding: 5px 12px; font-size: 12px; color: {c['sub']}; }}
QPushButton#chipBtn:hover {{ background: {c['button_hover']}; color: {c['text']}; }}
QPushButton#linkBtn {{ background: transparent; border: none; color: {c['sub']};
    padding: 4px 2px; font-size: 12px; text-align: left; }}
QPushButton#linkBtn:hover {{ color: {c['text']}; }}
QPushButton#titleBtn {{ background: transparent; border: none; border-radius: 8px;
    padding: 5px; }}
QPushButton#titleBtn:hover {{ background: {c['button_hover']}; }}
QPushButton#navBtn {{ background: transparent; border: none; border-radius: 9px;
    padding: 9px 12px; text-align: left; font-size: 13px; color: {c['sub']}; }}
QPushButton#navBtn:hover {{ background: {c['button_hover']}; color: {c['text']}; }}
QPushButton#navBtn:checked {{ background: {c['button']}; color: {c['text']};
    font-weight: 600; }}
QComboBox, QLineEdit, QSpinBox {{ background: {c['input']};
    border: 1px solid {c['hairline']}; border-radius: 10px; padding: 6px 10px;
    color: {c['text']}; selection-background-color: {c['accent']};
    selection-color: {c['accent_text']}; {_FONT} }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['border']}; }}
QLineEdit#searchPill {{ border-radius: 15px; padding: 7px 14px;
    background: {c['card']}; }}
QLineEdit#chatInput {{ border-radius: 14px; padding: 10px 14px; font-size: 13px;
    background: {c['input']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['hairline']};
    border-radius: 10px; padding: 4px; selection-background-color: {c['button_hover']};
    color: {c['text']}; }}
QSlider::groove:horizontal {{ height: 3px; background: {c['hairline']};
    border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0;
    background: {c['text']}; border: 2px solid {c['card']}; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {c['accent_soft']}; border-radius: 2px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px;
    min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px;
    min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid {c['border']}; background: {c['input']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border: 1px solid {c['accent']}; }}
QProgressBar {{ background: {c['border']}; border: none; border-radius: 2px;
    min-height: 4px; max-height: 4px; text-align: center; font-size: 1px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 2px; }}
QListWidget {{ background: transparent; border: none; outline: none;
    color: {c['text']}; }}
QListWidget::item {{ border: none; padding: 4px 2px; }}
QListWidget::item:selected {{ background: {c['button_hover']}; border-radius: 6px; }}
QListWidget#chatList::item {{ padding: 6px 4px; }}
QListWidget#todoList {{ background: {c['input']}; border: 1px solid {c['hairline']};
    border-radius: 12px; padding: 6px; }}
QMenu {{ background: {c['menu']}; color: {c['text']}; border: 1px solid {c['hairline']};
    border-radius: 12px; padding: 6px; {_FONT} }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c['button_hover']}; }}
QMenu::separator {{ height: 1px; background: {c['hairline']}; margin: 5px 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
QToolTip {{ background: {c['card']}; color: {c['text']};
    border: 1px solid {c['hairline']}; padding: 5px 8px; border-radius: 8px; }}
"""


def app_qss(dark=False):
    return _qss(colors(dark))


def menu_qss(dark=False):
    c = colors(dark)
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
    c = colors(dark)
    return c["card"], c["border"], c["text"]


def apply_theme(app, dark=False):
    app.setStyleSheet(app_qss(dark))


def broadcast_theme(app, dark=False):
    """Live re-theme every top-level widget that supports theme_changed().

    Called after apply_theme() so custom paintEvent widgets (Hub, HUD,
    bubbles, palette, focus pill, toggles, rings) repaint with the new
    palette immediately — no restart, no stale dark surface.
    """
    if app is None:
        return
    for widget in app.topLevelWidgets():
        fn = getattr(widget, "theme_changed", None)
        if callable(fn):
            try:
                fn(bool(dark))
            except RuntimeError:
                pass  # widget already destroyed by Qt
            except Exception:
                import logging
                logging.getLogger(__name__).exception("theme_changed failed for %r", widget)
