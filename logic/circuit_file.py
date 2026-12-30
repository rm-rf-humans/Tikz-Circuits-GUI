"""Saved circuits: the canvas state (see CircuitCanvas.get_state) as JSON."""
import json
import math

from PyQt5.QtCore import QIODevice, QSaveFile

FORMAT = "tikz-circuit"
VERSION = 2  # 1, the first beta: no guides, no number of outputs
MAX_PINS = 32  # on one side of a gate or block
SUFFIX = ".circuit"


def save(path, state):
    data = json.dumps({"format": FORMAT, "version": VERSION, **state}, ensure_ascii=False, indent=1).encode()
    file = QSaveFile(path)  # replaces the old file only once everything is written
    if not (file.open(QIODevice.WriteOnly) and file.write(data) == len(data) and file.commit()):
        raise OSError(file.errorString())


def load(path, kinds, gates, styles):
    """The state in a file. Raises ValueError if it isn't a good one, so nothing unchecked reaches the canvas."""
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except (ValueError, RecursionError):
            data = None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("This is not a circuit file.")
    if data.get("version") not in (1, VERSION):
        raise ValueError("This circuit was saved by a newer version of the app.")
    try:
        if data["version"] == 1:
            data["guides"] = {"horizontal": [], "vertical": []}
            data["parts"] = [[*part, 1] for part in data["parts"]]
        for axis in ("horizontal", "vertical"):
            check_numbers(data["guides"][axis])
        check(data, kinds, gates, styles)
    except (KeyError, TypeError, ValueError):
        raise ValueError("This circuit file is damaged.") from None
    return {key: data[key] for key in ("style", "guides", "parts", "dots", "texts", "wires")}


def check_numbers(numbers):
    if not all(type(n) in (int, float) and math.isfinite(n) and abs(n) < 1e6 for n in numbers):
        raise ValueError


def check(data, kinds, gates, styles):
    """Raise some error unless every value is one the canvas can draw."""
    def need(ok):
        if not ok:
            raise ValueError

    def position(x, y):
        check_numbers((x, y))

    need(data["style"] in styles)
    for kind, x, y, angle, inputs, label, outputs in data["parts"]:
        position(x, y)
        need(kind in kinds and angle in (0, 90, 180, 270) and isinstance(label, str))
        need(all(type(n) is int for n in (angle, inputs, outputs)) and outputs in range(1, MAX_PINS + 1))
        need(inputs in range(1 if kind in gates or kind == "Block" else 0, MAX_PINS + 1))
    for x, y in data["dots"]:
        position(x, y)
    for text, x, y in data["texts"]:
        position(x, y)
        need(isinstance(text, str))
    for start, end, points in data["wires"]:
        need(len(points) > 1)
        for x, y in points:
            position(x, y)
        for where, n, pin in (start, end):
            need(where in ("in", "out", "dot") and n >= 0 and pin >= 0)  # too large is caught when it is looked up
