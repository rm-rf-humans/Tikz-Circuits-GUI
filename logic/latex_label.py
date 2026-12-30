"""Draws labels containing LaTeX math ($...$) on the canvas, without needing a LaTeX install."""
import re
from functools import lru_cache

import ziamath
from PyQt5.QtCore import QByteArray
from PyQt5.QtSvg import QSvgRenderer

ziamath.config.svg2 = False  # Qt only reads SVG 1.x

MATH = re.compile(r'(?<!\\)\$[^$]+(?<!\\)\$')
MATH_PIECES = re.compile(f'({MATH.pattern})')  # split() gives text, math, text, ...


def escape_tex(text):
    """LaTeX source of a label: outside $math$, characters LaTeX would choke on are escaped. Commands stay."""
    pieces = MATH_PIECES.split(text)
    if len(re.findall(r'(?<!\\)\{', text)) != len(re.findall(r'(?<!\\)\}', text)):
        pieces[::2] = [re.sub(r'(?<!\\)([{}])', r'\\\1', piece) for piece in pieces[::2]]
    for n in range(0, len(pieces), 2):
        piece = re.sub(r'(?<!\\)([#%&_$])', r'\\\1', pieces[n])
        piece = re.sub(r'(?<!\\)\^', r'\\^{}', piece)
        pieces[n] = re.sub(r'(?<!\\)\\$', r'\\textbackslash{}', piece)  # would swallow the closing brace
    return "".join(pieces)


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
