"""Draws labels containing LaTeX math ($...$) on the canvas, without needing a LaTeX install."""
import re
from functools import lru_cache

import ziamath
from PyQt5.QtCore import QByteArray
from PyQt5.QtSvg import QSvgRenderer

ziamath.config.svg2 = False  # Qt only reads SVG 1.x

MATH = re.compile(r'(?<!\\)\$[^$]+(?<!\\)\$')


@lru_cache(maxsize=256)
def render(text, size, color):
    """Renderer for `text` at `size` pixels, or None if it has no math or can't be drawn."""
    if not MATH.search(text):
        return None
    try:
        svg = ziamath.Text(text, size=size, color=color, halign="center").svg()
    except Exception:  # half-typed or unsupported LaTeX fails in many ways inside the parser
        return None
    # ziamath ignores the colour for overlines
    renderer = QSvgRenderer(QByteArray(svg.replace('fill="black"', f'fill="{color}"').encode()))
    return renderer if renderer.isValid() else None
