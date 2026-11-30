"""Half-block previews of plots, for terminals without Kitty graphics.

The kernel renders the plot a second time, tiny (one pixel per half cell), and the
app turns that PNG into text: each cell is ``▀`` with the upper pixel as its
foreground color and the lower one as its background. ``decode_png`` reads the
PNGs ggrust writes (8-bit RGB or RGBA, not interlaced) with ``zlib`` only, so the
workspace needs no imaging library; it is meant for these small images, not for
full-size plots. This module does not talk to the kernel.
"""

from __future__ import annotations

import struct
import zlib

from rich.style import Style
from rich.text import Text

from ggrust._workspace.errors import PreviewError

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {2: 3, 6: 4}  # PNG color type: channels per pixel (RGB, RGBA)
MAX_PREVIEW_PIXELS = 1 << 20  # a larger image is refused (it would be slow to decode here)


def decode_png(data: bytes) -> tuple[int, int, list[bytes]]:
    """Decode an 8-bit RGB or RGBA PNG (not interlaced) into rows of RGBA bytes.

    Parameters
    ----------
    data : bytes
        The PNG file.

    Returns
    -------
    tuple of (int, int, list of bytes)
        Width, height and one ``width * 4`` byte row per pixel row (RGBA).

    Raises
    ------
    PreviewError
        When the data is not a PNG, uses a format these previews do not read
        (palette, grey, 16-bit, interlaced), is larger than ``MAX_PREVIEW_PIXELS``
        or is damaged.
    """
    if not data.startswith(_SIGNATURE):
        raise PreviewError("not a PNG file (the signature is missing)")
    position = len(_SIGNATURE)
    header: tuple[int, ...] | None = None
    compressed = bytearray()
    while position + 8 <= len(data):
        (length,) = struct.unpack(">I", data[position : position + 4])
        kind = data[position + 4 : position + 8]
        body = data[position + 8 : position + 8 + length]
        if len(body) != length:
            raise PreviewError("the PNG is cut short")
        position += 12 + length  # length, kind, body, CRC
        if kind == b"IHDR":
            if length != 13:
                raise PreviewError(f"the PNG's header chunk has {length} bytes, not 13")
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed += body
        elif kind == b"IEND":
            break
    if header is None:
        raise PreviewError("the PNG has no header chunk")
    width, height, depth, color, _, _, interlace = header
    if depth != 8 or color not in _CHANNELS or interlace:
        raise PreviewError(
            f"the PNG is {depth}-bit, color type {color}, interlace {interlace}; previews "
            "read 8-bit RGB or RGBA, not interlaced"
        )
    if width * height > MAX_PREVIEW_PIXELS:
        raise PreviewError(
            f"the PNG has {width}x{height} pixels; previews decode at most {MAX_PREVIEW_PIXELS:,}"
        )
    channels = _CHANNELS[color]
    stride = width * channels
    expected = height * (stride + 1)
    try:  # no more than the size says: a damaged stream cannot blow up memory
        raw = zlib.decompressobj().decompress(bytes(compressed), expected)
    except zlib.error as error:
        raise PreviewError(f"the PNG's image data is damaged: {error}") from error
    if len(raw) < height * (stride + 1):
        raise PreviewError("the PNG's image data is shorter than its size says")
    rows: list[bytes] = []
    previous = bytearray(stride)
    for number in range(height):
        start = number * (stride + 1)
        line = bytearray(raw[start + 1 : start + 1 + stride])
        _unfilter(raw[start], line, previous, channels)
        previous = line
        if channels == 3:
            rgba = bytearray(width * 4)
            rgba[0::4], rgba[1::4], rgba[2::4] = line[0::3], line[1::3], line[2::3]
            rgba[3::4] = b"\xff" * width
            rows.append(bytes(rgba))
        else:
            rows.append(bytes(line))
    return width, height, rows


def _unfilter(kind: int, line: bytearray, previous: bytearray, step: int) -> None:
    """Undo a PNG row filter in place (``previous`` is the row above, unfiltered)."""
    if kind == 0:
        return
    if kind == 1:
        for i in range(step, len(line)):
            line[i] = (line[i] + line[i - step]) & 0xFF
    elif kind == 2:
        for i in range(len(line)):
            line[i] = (line[i] + previous[i]) & 0xFF
    elif kind == 3:
        for i in range(len(line)):
            left = line[i - step] if i >= step else 0
            line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
    elif kind == 4:
        for i in range(len(line)):
            a = line[i - step] if i >= step else 0
            b = previous[i]
            c = previous[i - step] if i >= step else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            predictor = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            line[i] = (line[i] + predictor) & 0xFF
    else:
        raise PreviewError(f"the PNG uses row filter {kind}; PNG filters are 0 to 4")


def half_block_text(png: bytes, background: tuple[int, int, int] = (0, 0, 0)) -> Text:
    """Return ``png`` as half-block text: one cell per two pixels stacked.

    Transparent pixels are blended over ``background``; an odd last pixel row is
    drawn over the background.

    Parameters
    ----------
    png : bytes
        A small PNG (8-bit RGB or RGBA).
    background : tuple of (int, int, int), default=(0, 0, 0)
        The color behind transparent pixels.

    Returns
    -------
    Text
        ``ceil(height / 2)`` lines of ``width`` cells.

    Raises
    ------
    PreviewError
        As ``decode_png``.
    """
    width, height, rows = decode_png(png)
    text = Text(no_wrap=True, overflow="crop")
    styles: dict[tuple[int, int], Style] = {}
    blank = bytes(background) + b"\x00"
    for top in range(0, height, 2):
        upper = rows[top]
        lower = rows[top + 1] if top + 1 < height else blank * width
        if top:
            text.append("\n")
        cells: list[tuple[str, Style]] = []
        for x in range(0, width * 4, 4):
            color_top = _blend(upper[x : x + 4], background)
            color_bottom = _blend(lower[x : x + 4], background)
            key = (color_top, color_bottom)
            style = styles.get(key)
            if style is None:
                style = Style(color=f"#{color_top:06x}", bgcolor=f"#{color_bottom:06x}")
                styles[key] = style
            if cells and cells[-1][1] is style:
                cells[-1] = (cells[-1][0] + "▀", style)
            else:
                cells.append(("▀", style))
        for run, style in cells:
            text.append(run, style)
    return text


def _blend(pixel: bytes, background: tuple[int, int, int]) -> int:
    """Return an RGBA pixel blended over ``background``, as a ``0xRRGGBB`` integer."""
    alpha = pixel[3]
    if alpha == 255:
        return (pixel[0] << 16) | (pixel[1] << 8) | pixel[2]
    channels = [
        (value * alpha + base * (255 - alpha)) // 255
        for value, base in zip(pixel[:3], background, strict=True)
    ]
    return (channels[0] << 16) | (channels[1] << 8) | channels[2]
