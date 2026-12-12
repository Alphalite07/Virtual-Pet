"""GIF capture + seasonal flair helpers.

Pure-Python GIF89a encoder (per-frame local palettes, LZW) since this
Qt build ships no GIF writer.  Frames come from widget grabs (the pet's
live transparent window) scaled to <=320px wide.
"""
from __future__ import annotations
import logging, struct, time

logger = logging.getLogger(__name__)


def seasonal_kind_for_month(month):
    """Particle kind for seasonal ambient flair by calendar month."""
    m = int(month) % 12 or 12
    if m in (12, 1, 2):
        return "snow"
    if m in (3, 4, 5):
        return "petal"
    if m in (9, 10, 11):
        return "leaf"
    return "sparkle"


# ------------------------------------------------------------------ GIF writer
def _palette_and_indices(img):
    """Build a <=256-color palette from a QImage; return (palette_bytes,
    index_bytes, palette_size_pow2).  Alpha <128 maps to transparent idx 0."""
    w, h = img.width(), img.height()
    colors = {}
    pixels = []
    for y in range(h):
        for x in range(w):
            c = img.pixelColor(x, y)
            if c.alpha() < 128:
                pixels.append(-1)
                continue
            key = (c.red(), c.green(), c.blue())
            idx = colors.get(key)
            if idx is None:
                if len(colors) >= 255:
                    # palette full: bucket into a quantized slot (no new entry)
                    qk = (c.red() & 0xF8, c.green() & 0xF8, c.blue() & 0xF8)
                    idx = colors.get(qk)
                    if idx is None:
                        idx = 1 + ((qk[0] * 7 + qk[1] * 3 + qk[2]) % 255)
                else:
                    idx = len(colors) + 1
                    colors[key] = idx
            pixels.append(idx)
    palette = [(0, 0, 0)] + [c for c, _ in sorted(colors.items(), key=lambda kv: kv[1])]
    # pad to power of two >=2
    size = 2
    while size < len(palette):
        size *= 2
    palette += [(0, 0, 0)] * (size - len(palette))
    table_bits = max(1, size.bit_length() - 1)
    return palette, bytes(0 if p < 0 else p for p in pixels), table_bits


def _lzw_compress(indices, min_code_size):
    """GIF LZW compression.  Returns compressed bytes (without sub-block
    framing)."""
    clear = 1 << min_code_size
    eoi = clear + 1
    code_size = min_code_size + 1
    dictionary = {(i,): i for i in range(clear)}
    next_code = eoi + 1
    out_bits = []

    def emit(code, size):
        out_bits.append((code, size))

    emit(clear, code_size)
    if not indices:
        emit(eoi, code_size)
    else:
        w = (indices[0],)
        for k in indices[1:]:
            wk = w + (k,)
            if wk in dictionary:
                w = wk
            else:
                emit(dictionary[w], code_size)
                if next_code < 4096:
                    dictionary[wk] = next_code
                    next_code += 1
                    if next_code > (1 << code_size) and code_size < 12:
                        code_size += 1
                else:
                    emit(clear, code_size)
                    dictionary = {(i,): i for i in range(clear)}
                    next_code = eoi + 1
                    code_size = min_code_size + 1
                w = (k,)
        emit(dictionary[w], code_size)
        emit(eoi, code_size)
    # pack codes LSB-first
    out = bytearray()
    acc = 0
    acc_bits = 0
    for code, size in out_bits:
        acc |= code << acc_bits
        acc_bits += size
        while acc_bits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            acc_bits -= 8
    if acc_bits:
        out.append(acc & 0xFF)
    return bytes(out)


def encode_gif(frames, delay_cs=10):
    """frames: list of QImage (same size).  Returns GIF89a bytes."""
    if not frames:
        raise ValueError("no frames")
    w, h = frames[0].width(), frames[0].height()
    out = bytearray()
    out += b"GIF89a"
    out += struct.pack("<HHBB", w, h, 0x70, 0)  # no global palette, 8-bit bg
    out += b"\x00\x00\x00"  # background color packed (unused fields padded below)
    # fix logical screen descriptor: width(2) height(2) packed(1) bg(1) aspect(1)
    out = bytearray(out[:13])
    out += b"\x21\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    for img in frames:
        palette, indices, table_bits = _palette_and_indices(img)
        min_code = max(2, table_bits)
        out += b"\x21\xF9\x04\x04" + struct.pack("<H", delay_cs) + b"\x00\x00"  # GCE, transparent idx 0
        out += b"\x2C" + struct.pack("<HHHHB", 0, 0, w, h, 0x80 | (table_bits - 1))
        for (r, g, b) in palette:
            out += bytes((r, g, b))
        out.append(min_code)
        compressed = _lzw_compress(indices, min_code)
        for i in range(0, len(compressed), 255):
            block = compressed[i:i + 255]
            out.append(len(block))
            out += block
        out.append(0)
    out.append(0x3B)
    return bytes(out)


def capture_widget_frames(widget, count=30, interval_s=0.1, max_w=320):
    """Grab `count` frames from a live widget (transparent pets included).
    Returns list of QImage scaled to <=max_w wide."""
    from PyQt6.QtCore import Qt
    frames = []
    for _ in range(count):
        pm = widget.grab()
        if pm.width() > max_w:
            s = max_w / pm.width()
            pm = pm.scaled(max_w, max(1, int(pm.height() * s)),
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        frames.append(pm.toImage())
        if interval_s:
            time.sleep(interval_s)
    return frames


def save_widget_gif(widget, path, frames=30, interval_s=0.1, delay_cs=10):
    imgs = capture_widget_frames(widget, frames, interval_s)
    data = encode_gif(imgs, delay_cs)
    with open(path, "wb") as f:
        f.write(data)
    return path
