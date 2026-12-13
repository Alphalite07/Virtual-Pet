"""Custom vector icon system: hand-authored 24×24 stroke SVGs rendered
via QSvgRenderer to cached QPixmaps at native size.  No OS emoji glyphs
in chrome UI — one consistent stroke weight, round caps/joins."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

# {c} = current color placeholder.  Stroke icons inherit stroke from the
# template; filled accents override locally.
_PATHS = {
    "chat": '<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5c-1.5 0-2.9-.4-4.1-1L3 20l1.1-5.2A8.5 8.5 0 1 1 21 11.5Z"/>'
            '<path d="M8.5 10.2h.01M12 10.2h.01M15.5 10.2h.01" stroke-width="2.6"/>',
    "paw": '<ellipse cx="12" cy="15.5" rx="4.6" ry="3.9" fill="{c}" stroke="none"/>'
           '<circle cx="5.2" cy="10.2" r="1.9" fill="{c}" stroke="none"/>'
           '<circle cx="9" cy="6.6" r="2.1" fill="{c}" stroke="none"/>'
           '<circle cx="13.6" cy="6.2" r="2.1" fill="{c}" stroke="none"/>'
           '<circle cx="17.6" cy="9.4" r="1.9" fill="{c}" stroke="none"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3.2 2"/>',
    "book": '<path d="M12 6.5C10.5 5 8.5 4.3 5 4.5v13c3.5-.2 5.5.5 7 2 1.5-1.5 3.5-2.2 7-2v-13c-3.5-.2-5.5.5-7 2Z"/>'
            '<path d="M12 6.5v13"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 1 1 0 17c1.2 0 2-.9 2-2 0-.7-.3-1.1-.3-1.8 0-1 .8-1.7 1.9-1.7H17a4.5 4.5 0 0 0 4.5-4.5C21.5 6.6 17.2 3.5 12 3.5Z"/>'
               '<circle cx="7.5" cy="10" r="1.1" fill="{c}" stroke="none"/>'
               '<circle cx="11" cy="7.5" r="1.1" fill="{c}" stroke="none"/>'
               '<circle cx="15.5" cy="9" r="1.1" fill="{c}" stroke="none"/>',
    "gear": '<circle cx="12" cy="12" r="3.2"/>'
            '<path d="M12 2.8v2.6M12 18.6v2.6M2.8 12h2.6M18.6 12h2.6M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M18.7 5.3l-1.8 1.8M7.1 16.9l-1.8 1.8"/>',
    "bowl": '<path d="M3.5 11h17a8.5 8.5 0 0 1-17 0Z"/>'
            '<path d="M8.5 7.5c-.8-1 .8-1.6 0-2.8M12.5 7.5c-.8-1 .8-1.6 0-2.8"/>',
    "ball": '<circle cx="12" cy="12" r="8.5"/>'
            '<path d="M12 3.5c3 3.4 3 8.6 0 17M4.2 8.5c5 1.6 10.6 1.6 15.6 0M4.2 15.5c5-1.6 10.6-1.6 15.6 0"/>',
    "laser": '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="1.6" fill="{c}" stroke="none"/>'
             '<path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3"/>',
    "sparkles": '<path d="M10 3.5l1.4 3.9L15.5 9l-4.1 1.6L10 14.5l-1.4-3.9L4.5 9l4.1-1.6Z"/>'
                '<path d="M17.5 13l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8Z"/>'
                '<path d="M18.5 3.5l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6Z"/>',
    "heart": '<path d="M12 20.2C6.4 16.4 3 13.2 3 9.3A4.6 4.6 0 0 1 12 6a4.6 4.6 0 0 1 9 3.3c0 3.9-3.4 7.1-9 10.9Z"/>',
    "moon": '<path d="M20 14.5A8.2 8.2 0 1 1 9.5 4 6.6 6.6 0 0 0 20 14.5Z"/>',
    "pencil": '<path d="M16.8 3.8a2 2 0 0 1 2.8 0l.6.6a2 2 0 0 1 0 2.8L8.5 19 4 20l1-4.5Z"/>'
              '<path d="M14.5 6l4 4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.8v2.2M12 19v2.2M2.8 12H5M19 12h2.2M5 5l1.6 1.6M17.4 17.4L19 19M19 5l-1.6 1.6M6.6 17.4L5 19"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.6 15.6L21 21"/>',
    "x": '<path d="M5.5 5.5l13 13M18.5 5.5l-13 13"/>',
    "minus": '<path d="M5 12h14"/>',
    "square": '<rect x="5.5" y="5.5" width="13" height="13" rx="2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "volume": '<path d="M4 9.8v4.4h3.2L12 18.8V5.2L7.2 9.8Z" fill="{c}" stroke="none"/>'
              '<path d="M15 9.2a4 4 0 0 1 0 5.6M17.8 6.8a7.5 7.5 0 0 1 0 10.4"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "play": '<path d="M8 5.2v13.6L18.5 12Z" fill="{c}" stroke="none"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}" stroke="none"/>',
    "tomato": '<circle cx="12" cy="13.5" r="7.5"/>'
              '<path d="M12 6c0-1.8 1.2-3 3-3.2-.3 1.8-1.2 2.8-3 3.2ZM12 6C10.6 4.6 8.8 4 7 4.2c.5 1.7 2.4 2.4 5 1.8Z"/>',
    "gift": '<rect x="4" y="10" width="16" height="10.5" rx="1.5"/>'
            '<path d="M12 10v10.5M3.5 7h17v3h-17Z"/>'
            '<path d="M12 7c-2.8 0-4.5-1.1-4.5-2.6C7.5 3 8.6 2.2 9.7 2.6 11.3 3.2 12 5.2 12 7Zm0 0c2.8 0 4.5-1.1 4.5-2.6 0-1.4-1.1-2.2-2.2-1.8C12.7 3.2 12 5.2 12 7Z"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20.5 3.5v4h-4"/>',
    "video": '<rect x="2.5" y="6" width="13" height="12" rx="3"/>'
             '<path d="M15.5 10.5l6-3.5v10l-6-3.5"/>',
    "smile": '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 14.2a4.6 4.6 0 0 0 7 0"/>'
             '<path d="M9 9.4h.01M15 9.4h.01" stroke-width="2.6"/>',
    "import": '<path d="M12 3.5v11M7.5 10.5L12 15l4.5-4.5"/>'
              '<path d="M4 18.5h16M4 21h16"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/>'
             '<circle cx="9" cy="10" r="1.8"/>'
             '<path d="M3.5 16.5l4.5-4.5 4 4 3-3 5.5 5.5"/>',
    "trash": '<path d="M4.5 6.5h15M9.5 6V4h5v2M6.5 6.5l1 13.5h9l1-13.5"/>'
             '<path d="M10 10.5v6M14 10.5v6"/>',
    "wand": '<path d="M5 19L15.5 8.5M15 4l.9 2.1L18 7l-2.1.9L15 10l-.9-2.1L12 7l2.1-.9Z"/>'
            '<path d="M19 13l.7 1.8L21.5 15.5l-1.8.7L19 18l-.7-1.8-1.8-.7 1.8-.7Z"/>',
    "home": '<path d="M4 10.5 12 3.5l8 7"/><path d="M6 9.8V20h12V9.8"/>'
            '<path d="M10 20v-5.5h4V20"/>',
    "check": '<path d="M4.5 12.5l5 5 10-11"/>',
    "window": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17"/>'
              '<path d="M12 9.5V19.5"/>',
    "power": '<path d="M12 3.5v8"/><path d="M6.2 6.4a7.5 7.5 0 1 0 11.6 0"/>',
    "keyboard": '<rect x="2.5" y="6.5" width="19" height="11" rx="2"/>'
                '<path d="M6 10h.01M9.5 10h.01M13 10h.01M16.5 10h.01M8 13.8h8"/>',
    "flame": '<path d="M12 3.2c3.4 36 6.4 4.6 6.4 9.6A6.4 6.4 0 0 1 5.6 13c0-2.4 1.4-3.8 2.6-5.2 0 1.9.8 3 1.8 3.4C10 8.3 10.6 5.4 12 3.2Z"/>',
    "drop": '<path d="M12 3.2c3.4 4.2 5.6 7 5.6 9.9a5.6 5.6 0 0 1-11.2 0c0-2.9 2.2-5.7 5.6-9.9Z"/>',
    "wave": '<path d="M2.5 9.5c2.4-3 4.8-3 7.2 0s4.8 3 7.2 0M2.5 14.5c2.4-3 4.8-3 7.2 0s4.8 3 7.2 0M2.5 19.5c2.4-3 4.8-3 7.2 0s4.8 3 7.2 0"/>',
    "music": '<circle cx="7" cy="17.5" r="3"/><circle cx="18" cy="15.5" r="3"/>'
             '<path d="M10 17.5V6.2l11-2v11.3"/>',
    "bed": '<path d="M3.5 18.5v-8h17v8"/><path d="M3.5 13.5h17M3.5 18.5v1.5M20.5 18.5v1.5"/>'
           '<path d="M6.5 10.5V8.2h11v2.3"/>',
    "box": '<path d="M3.5 8.5h17v11h-17Z"/><path d="M3.5 8.5 6 4.5h12l2.5 4"/>'
           '<path d="M12 8.5v11"/>',
    "chevron": '<path d="M8.5 5l7 7-7 7"/>',
    "send": '<path d="M20.5 3.5 4 10l6.5 2.6L13 20Z"/><path d="M10.5 12.6 20.5 3.5"/>',
    "dot": '<circle cx="12" cy="12" r="3.2" fill="{c}" stroke="none"/>',
    "leaf": '<path d="M4.5 19.5c0-8 5-15 15-15 0 10-7 15-15 15Z"/><path d="M4.5 19.5 14 10"/>',
    "cookie": '<circle cx="12" cy="12" r="8.6"/><circle cx="9" cy="9.5" r="1.2" fill="{c}" stroke="none"/>'
              '<circle cx="14.6" cy="8.4" r="1.1" fill="{c}" stroke="none"/>'
              '<circle cx="15.4" cy="14.2" r="1.2" fill="{c}" stroke="none"/>'
              '<circle cx="10.2" cy="15.4" r="1.1" fill="{c}" stroke="none"/>',
    "camera": '<path d="M3.5 8.5h3l1.6-2.5h7.8L17.5 8.5h3v11h-17Z"/><circle cx="12" cy="13.6" r="3.4"/>',
    "bone": '<path d="M7.2 16.8a2.4 2.4 0 1 1-1.8-4.1 2.4 2.4 0 0 1 1.8-4.1l8.8 8.8a2.4 2.4 0 0 1 1.8 4.1 2.4 2.4 0 0 1-1.8-4.1Z"/>',
    "mouse": '<rect x="8" y="3.5" width="8" height="13" rx="4"/><path d="M12 3.5v5"/>'
             '<path d="M8 11.5h8"/>',
}

_cache = {}


def icon_pixmap(name, size=20, color="#181A19"):
    if name not in _PATHS:
        raise KeyError(f"unknown icon {name!r}; known: {sorted(_PATHS)}")
    size = max(8, int(size))
    key = (name, size, color)
    if key in _cache:
        return _cache[key]
    from PyQt6.QtCore import QByteArray, Qt
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtSvg import QSvgRenderer
    body = _PATHS[name].replace("{c}", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
           f'fill="none" stroke="{color}" stroke-width="1.8" '
           f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    renderer.render(p)
    p.end()
    _cache[key] = pm
    return pm


def qicon(name, size=20, color="#181A19"):
    from PyQt6.QtGui import QIcon
    return QIcon(icon_pixmap(name, size, color))


def set_button_icon(button, name, size=18, color="#181A19"):
    button.setIcon(qicon(name, size, color))
    button.setIconSize(button.iconSize() if button.iconSize().width() else _sz(size))
    return button


def _sz(size):
    from PyQt6.QtCore import QSize
    return QSize(size, size)


def apply_icons(widget, mapping, color="#181A19"):
    """mapping: {attribute_name_or_widget: icon_name} — sets icons on
    buttons by attribute name or directly on widget instances."""
    for target, name in mapping.items():
        btn = widget if not isinstance(target, str) else getattr(widget, target, None)
        if btn is not None and hasattr(btn, "setIcon"):
            set_button_icon(btn, name, 18, color)
