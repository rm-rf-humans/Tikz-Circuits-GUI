"""Headless self-check, driven by real mouse and key events: python tests/selfcheck.py"""
import copy
import json
import os
import sys
import tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QMimeData, Qt, QEvent, QPoint, QPointF, QSettings
from PyQt5.QtGui import QCloseEvent, QMouseEvent
from PyQt5.QtTest import QTest
import logic.gates as g
import workspace as w
from logic.latex_label import escape_tex
from logic.pdf_export import latex_environment
from logic.router import route, segment_hits

app = QApplication(sys.argv)
settings_folder = tempfile.TemporaryDirectory()  # leave the user's preferences alone
QSettings.setDefaultFormat(QSettings.IniFormat)
w.theme.settings = lambda: QSettings(os.path.join(settings_folder.name, "test.ini"), QSettings.IniFormat)
win = w.LaTeXCircuitDesigner()
win.resize(1400, 900)
win.show()
app.processEvents()
c = win.canvas
vp = c.viewport()
c.set_gate_style("US")  # whatever the saved preference is
ask_to_save = win.confirm_discard
win.confirm_discard = lambda: True  # no dialogs, except where they are tested


def view(p):
    return c.mapFromScene(p if isinstance(p, QPointF) else QPointF(*p))


def send(kind, p, button=Qt.LeftButton, buttons=Qt.LeftButton):
    app.sendEvent(vp, QMouseEvent(kind, QPointF(view(p)), vp.mapToGlobal(view(p)), button, buttons, Qt.NoModifier))


def move(p, buttons=Qt.NoButton):
    send(QEvent.MouseMove, p, Qt.NoButton, buttons)


def click(p):
    move(p)
    send(QEvent.MouseButtonPress, p)
    send(QEvent.MouseButtonRelease, p, buttons=Qt.NoButton)


def double_click(p):
    click(p)
    send(QEvent.MouseButtonDblClick, p)
    send(QEvent.MouseButtonRelease, p, buttons=Qt.NoButton)


def drag(a, b):
    a, b = (p if isinstance(p, QPointF) else QPointF(*p) for p in (a, b))
    move(a)
    send(QEvent.MouseButtonPress, a)
    for t in (0.3, 0.6, 1):
        move(a + (b - a) * t, Qt.LeftButton)
    send(QEvent.MouseButtonRelease, b, buttons=Qt.NoButton)


def key(k, modifier=Qt.NoModifier):
    QTest.keyClick(c, k, modifier)


def place(kind, x, y):
    c.set_tool(kind)
    click((x, y))
    c.set_tool("select")
    return [i for i in c.scene.items() if isinstance(i, g.GateItem) and g.xy(i.pos()) == (x, y)][0]


def all_of(kind):
    return [i for i in c.scene.items() if isinstance(i, kind)]


def part(kind):
    return [i for i in all_of(g.GateItem) if i.gate_type == kind][0]


def check_wires():
    """Every wire is right-angled, ends on its pins and avoids every part."""
    for w in all_of(g.WireItem):
        assert w.points[0] == g.xy(w.start_connection.get_scene_pos()), w.points
        assert w.points[-1] == g.xy(w.end_connection.get_scene_pos()), w.points
        for p, q in zip(w.points, w.points[1:]):
            assert p[0] == q[0] or p[1] == q[1], ("diagonal", w.points)
            assert not any(segment_hits(p, q, r) for r in c.part_rects()), ("through a part", w.points)


# Every pin of every part is on the grid, in every rotation
for kind in g.COMPONENT_TYPES:
    for inputs in (2, 3, 4, 5):
        item = g.make_component(kind, 0, 0, inputs)
        for _ in range(4):
            for pin in item.input_points + item.output_points:
                x, y = g.xy(pin.get_scene_pos())
                assert x % g.GRID == 0 and y % g.GRID == 0, (kind, inputs, x, y)
            item.rotate_gate()

# Router: straight when possible, one centred jog otherwise, around parts, works off-grid
right, left = (1, 0), (-1, 0)
assert route((0, 0), (200, 0), right, left, [], [], [], 25) == [(0, 0), (200, 0)]
assert route((0, 0), (200, 50), right, left, [], [], [], 25) == [(0, 0), (100, 0), (100, 50), (200, 50)]
assert len(route((0, 0), (200, 0), right, left, [(75, -30, 125, 30)], [], [], 25)) > 2
assert route((3, 7), (103, 7), right, left, [], [], [], 25) == [(3, 7), (103, 7)]

# Wire by dragging from pin to pin with the Select tool
a, b = place("INPUT", -300, -25), place("INPUT", -300, 100)
and1 = place("AND", -100, 0)
assert (a.label, b.label) == ("A", "B")
drag(a.output_points[0].get_scene_pos(), and1.input_points[0].get_scene_pos())
assert len(all_of(g.WireItem)) == 1 and not c.connecting
assert all_of(g.WireItem)[0].points == [(-300, -25), (-150, -25)]  # aligned pins: a straight wire

# ... or click, click; a near miss still catches the pin
click(b.output_points[0].get_scene_pos() + QPointF(4, 3))
assert c.connecting and c.preview_wire
move(and1.input_points[1].get_scene_pos() + QPointF(-7, 5))
assert c.preview_wire.end is and1.input_points[1]
click(and1.input_points[1].get_scene_pos() + QPointF(-7, 5))
assert len(all_of(g.WireItem)) == 2 and not c.connecting
check_wires()

# A refused target keeps the wire going, Esc drops it with its corners
out = and1.output_points[0]
before = c.get_state()
click(out.get_scene_pos())
click((0, 100))
assert len(all_of(g.JunctionPoint)) == 1
click(b.output_points[0].get_scene_pos())
assert c.connecting and "two outputs" in win.hint.text()
key(Qt.Key_Escape)
assert not c.connecting and c.get_state() == before

# Fan-out: the second wire shares the trunk and gets exactly one dot
and1 = part("AND")
n1, n2 = place("NOT", 150, 0), place("NOT", 150, 100)
drag(and1.output_points[0].get_scene_pos(), n1.input_points[0].get_scene_pos())
assert c.net_dots() == []
drag(and1.output_points[0].get_scene_pos(), n2.input_points[0].get_scene_pos())
assert len(c.net_dots()) == 1, c.net_dots()
check_wires()

# Dragging and rotating parts keeps wires attached, right-angled and clear of parts
drag(and1.pos(), and1.pos() + QPointF(30, 70))
assert g.xy(and1.pos()) == (-75, 75), and1.pos()
check_wires()
and1.setSelected(True)
for _ in range(4):
    key(Qt.Key_R)
    check_wires()
key(Qt.Key_Up)
assert g.xy(and1.pos()) == (-75, 50)
check_wires()

# A part dropped onto a wire makes the wire go around it
c.set_tool("select")
wire = [w for w in all_of(g.WireItem) if w.end_connection is n1.input_points[0]][0]
long_wire = place("INPUT", -300, 250), place("OUTPUT", 300, 250)
drag(long_wire[0].output_points[0].get_scene_pos(), long_wire[1].input_points[0].get_scene_pos())
place("OR", 0, 250)
check_wires()

# Branch: double-click a wire, then a pin; end a wire on a wire
win.new_circuit()
src, n1 = place("INPUT", -200, 0), place("NOT", 200, 0)
or1 = place("OR", 200, 150)
drag(src.output_points[0].get_scene_pos(), n1.input_points[0].get_scene_pos())
double_click((0, 0))
assert c.connecting, "double-click on a wire should branch"
click(or1.input_points[0].get_scene_pos())
assert not c.connecting and c.net_dots() == [(0, 0)], c.net_dots()
drag(or1.input_points[1].get_scene_pos(), (-100, 0))  # input pin onto the wire
assert all(p.connected_wires for p in or1.input_points)
check_wires()

# A branch dot: click starts a wire, drag moves it
dot = [j for j in all_of(g.JunctionPoint) if g.xy(j.pos()) == (0, 0)][0]
click(dot.pos())
assert c.connecting
key(Qt.Key_Escape)
drag(QPointF(0, 0), QPointF(0, -50))
assert g.xy(dot.pos()) == (0, -50) and not c.connecting
check_wires()

# Deleting a branch leaves no loose ends; undo and redo restore exactly
c.scene.clearSelection()
before = c.get_state()
branch = [w for w in all_of(g.WireItem) if w.end_connection is or1.input_points[0]][0]
branch.setSelected(True)
win.main_toolbar.delete_action.trigger()
after = c.get_state()
assert len(after["wires"]) < len(before["wires"])
assert all(len(j.connected_wires) >= 2 for j in all_of(g.JunctionPoint))
win.main_toolbar.undo_action.trigger()
assert c.get_state() == before
win.main_toolbar.redo_action.trigger()
assert c.get_state() == after

# Duplicate keeps the wiring between the copied parts
n_parts, n_wires = len(all_of(g.GateItem)), len(all_of(g.WireItem))
win.main_toolbar.select_all_action.trigger()
win.main_toolbar.duplicate_action.trigger()
assert len(all_of(g.GateItem)) == 2 * n_parts and len(all_of(g.WireItem)) == 2 * n_wires

# Double-click in empty space ends a wire there
win.new_circuit()
src = place("INPUT", 0, 0)
click(src.output_points[0].get_scene_pos())
double_click((100, 50))
assert not c.connecting and len(all_of(g.WireItem)) == 1

# Keys: parts, Shift variants, Esc, typing into a label
key(Qt.Key_A)
assert c.current_tool == "AND"
key(Qt.Key_A, Qt.ShiftModifier)
assert c.current_tool == "NAND"
key(Qt.Key_Escape)
assert c.current_tool == "select"
c.set_tool("text")
click((-200, -200))
label = all_of(g.TextItem)[0]
QTest.keyClicks(c, "Rag")
QTest.keyClick(c, Qt.Key_Backspace)
assert label.toPlainText() == "Ra" and label.scene(), label.toPlainText()
key(Qt.Key_Escape)
assert not label.is_editing()
assert c.history[c.history_index]["texts"][0][0] == "Ra"

# Any tool: dragging a part or label moves it and adds nothing
for tool in ("wire", "text", "NAND", "INPUT", "select"):
    win.new_circuit()
    mover, other = place("AND", 0, 0), place("OR", 200, 100)
    drag(mover.output_points[0].get_scene_pos(), other.input_points[0].get_scene_pos())
    c.set_tool(tool)
    drag((0, 0), (0, -75))
    assert g.xy(mover.pos()) == (0, -75) and c.current_tool == tool, (tool, mover.pos())
    assert len(all_of(g.GateItem)) == 2 and not all_of(g.TextItem), tool
    check_wires()
    win.main_toolbar.undo_action.trigger()
    assert g.xy(part("AND").pos()) == (0, 0), tool
c.set_tool("AND")
click((-200, -100))
click((-200, -100))  # again on the part just placed: selects it, no second one on top
assert len(all_of(g.GateItem)) == 3
win.new_circuit()
c.set_tool("text")
click((-200, -200))
label = all_of(g.TextItem)[0]
QTest.keyClicks(c, "Ra")
c.set_tool("AND")
start = label.sceneBoundingRect().center()
drag(start, start + QPointF(40, 30))
assert len(all_of(g.GateItem)) == 0 and label.pos() == QPointF(-160, -170), label.pos()
c.set_tool("select")

# Math labels: source while editing, rendered otherwise, exported as typed
win.new_circuit()
c.set_tool("text")
click((-200, -200))
label = all_of(g.TextItem)[0]
source = r"$F = \overline{A \lor B} \oplus C_{in}$"
QTest.keyClicks(c, source)
assert label.math() is None and label.toPlainText() == source
key(Qt.Key_Escape)
assert label.math() and "{" + source + "}" in c.get_all_tikz_code()
assert label.boundingRect().width() < 150  # the rendered formula, not the long source
double_click(label.sceneBoundingRect().center())
assert label.is_editing() and label.math() is None
key(Qt.Key_Escape)
for text, drawn in (("plain", False), (r"costs \$5 and \$6", False), (r"$\frac{a$", False), ("$x", False), ("", False),
                    (r"$\land \lor \lnot \neg \oplus \odot \bar{A} \frac{a}{b}$", True), ("two\n$x_1$ lines", True)):
    assert bool(g.render(text, 13, "#e6e6e6")) == drawn, text
pin = g.make_component("INPUT", 0, 0, label="$A_0$")
assert pin.math() and pin.width == 50
assert g.make_component("OUTPUT", 0, 0, label="a long plain name").width > 60
c.set_tool("select")

# Gate styles: pins and wires stay, undo restores, new gates follow, the export uses the right shapes
win.new_circuit()
c.set_gate_style("US")
for n, kind in enumerate(g.GATE_TYPES):
    place(kind, -300 + 150 * (n % 4), 150 * (n // 4) - 100)
for a, b in (("AND", "OR"), ("OR", "NOT"), ("XOR", "XNOR")):
    drag(part(a).output_points[0].get_scene_pos(), part(b).input_points[0].get_scene_pos())
pins = {p: g.xy(p.get_scene_pos()) for i in all_of(g.GateItem) for p in i.input_points + i.output_points}
us_code = c.get_all_tikz_code()
for style in ("IEC", "CDH"):
    c.set_gate_style(style)
    assert all(g.xy(p.get_scene_pos()) == where for p, where in pins.items())
    check_wires()
    assert win.tool_panel.style_combo.currentData() == style
code = c.get_all_tikz_code()
assert "nand gate CDH" in code and "nor gate US" in code
win.main_toolbar.undo_action.trigger()
code = c.get_all_tikz_code()
assert c.gate_style == win.tool_panel.style_combo.currentData() == "IEC" and code.count("gate IEC, draw, logic") == 8 and "gate US" not in code
place("AND", 300, 200)
assert c.get_all_tikz_code().count("gate IEC") == 9
win.main_toolbar.undo_action.trigger()
win.main_toolbar.undo_action.trigger()
assert c.gate_style == "US" and c.get_all_tikz_code() == us_code

# Circuit parts: wired in any direction, several wires to a pin, restyled, exported as drawn
win.new_circuit()
QTest.keyClicks(win.tool_panel.value_edit, r"$10\,k\Omega$")
parts = [place(kind, -300 + 150 * (n % 5), -200 * (n // 5)) for n, kind in enumerate(g.CIRCUIT_TYPES)]
win.tool_panel.value_edit.clear()
c.new_label = ""
below = place("Resistor", -300, 150)
for end in ("input_points", "output_points"):  # left to left, right to right
    drag(getattr(parts[0], end)[0].get_scene_pos(), getattr(below, end)[0].get_scene_pos())
drag(parts[0].output_points[0].get_scene_pos(), parts[1].input_points[0].get_scene_pos())
assert len(all_of(g.WireItem)) == 3 and len(c.net_dots()) == 1, c.net_dots()
check_wires()
long_name = g.make_component("Resistor", 0, 0, label="a rather long value")
room = long_name.width
long_name.set_style("IEC")
assert long_name.width == room > 60
assert parts[0].math() and not below.label and place("INPUT", 0, 150).label == "A"
for item in parts:
    c.scene.clearSelection()
    item.setSelected(True)
    key(Qt.Key_R)
check_wires()
code = c.get_all_tikz_code()
assert code.count("k\\Omega") == 7 and ".. controls" in code
c.set_gate_style("IEC")
assert c.get_all_tikz_code() != code
check_wires()
saved = c.get_state()
c.load_state(saved)
assert c.get_state() == saved
c.set_gate_style("US")

# Properties: change what is selected, or set up the next part
win.new_circuit()
panel = win.tool_panel
inputs_box, outputs_box = panel.pin_boxes["input"], panel.pin_boxes["output"]
gate, feeds = place("AND", 0, 0), [place("INPUT", -200, y) for y in (-50, 0, 50, 100)]
assert not panel.x_box.isEnabled() and inputs_box.isEnabled() and not outputs_box.isEnabled()
gate.setSelected(True)
assert win.main_toolbar.title.text() == "AND"


def choose(combo, text):
    combo.setCurrentText(text)
    combo.activated.emit(combo.currentIndex())


inputs_box.setValue(4)
assert len(gate.input_points) == 4 and c.new_inputs == 2
for feed, pin in zip(feeds, gate.input_points):
    drag(feed.output_points[0].get_scene_pos(), pin.get_scene_pos())
assert len(all_of(g.WireItem)) == 4
check_wires()
c.scene.clearSelection()
gate.setSelected(True)
inputs_box.setValue(3)
assert len(gate.input_points) == 3 and len(all_of(g.WireItem)) == 3 and "inputs=nnn," in c.get_all_tikz_code()
check_wires()
win.main_toolbar.undo_action.trigger()
assert len(all_of(g.WireItem)) == 4 and part("AND").num_inputs == 4
part("AND").setSelected(True)
panel.x_box.setValue(2)
panel.y_box.setValue(1)
assert g.xy(part("AND").pos()) == (100, -50)
choose(panel.angle_combo, "90\u00b0")
assert part("AND").angle == 90
check_wires()
c.scene.clearSelection()
part("INPUT").setSelected(True)
panel.value_edit.selectAll()
QTest.keyClicks(panel.value_edit, "En")
QTest.keyClick(panel.value_edit, Qt.Key_Return)
assert part("INPUT").label == "En" and c.history[c.history_index] == c.get_state() and not c.new_label

assert not inputs_box.isEnabled() and not outputs_box.isEnabled()  # an input terminal has none

# Any number of inputs, and blocks with any number of outputs
win.new_circuit()
c.set_tool("AND")
inputs_box.setValue(12)
gate = place("AND", 0, 0)
assert len(gate.input_points) == 12 and "inputs=nnnnn," in c.get_all_tikz_code()
inputs_box.setValue(2)
key(Qt.Key_B)
assert c.current_tool == "Block" and outputs_box.isEnabled()
inputs_box.setValue(1)
outputs_box.setValue(3)
click((250, 0))
block = part("Block")
assert (len(block.input_points), len(block.output_points), block.label) == (1, 3, "Block")
gate2 = place("OR", 0, -250)
assert len(gate2.input_points) == 2  # the 1 was for blocks
c.new_inputs, c.new_outputs = 2, 1
out = place("OUTPUT", 450, 25)
drag(gate.output_points[0].get_scene_pos(), block.input_points[0].get_scene_pos())
drag(block.output_points[2].get_scene_pos(), out.input_points[0].get_scene_pos())
assert len(all_of(g.WireItem)) == 2
c.scene.clearSelection()
block.setSelected(True)
panel.value_edit.selectAll()
QTest.keyClicks(panel.value_edit, "a much longer name for ALU_1")
QTest.keyClick(panel.value_edit, Qt.Key_Return)
assert block.PIN_X > 50 and block.PIN_X % g.GRID == 0 and r"ALU\_1" in c.get_all_tikz_code()
check_wires()
before = c.get_state()
narrow = copy.deepcopy(before)  # as if saved where the name took less room
narrow["wires"] = [(a, b, [(x - 25, y) for x, y in points]) for a, b, points in narrow["wires"]]
c.load_state(narrow)
check_wires()
c.load_state(before)
assert c.get_state() == before
part("Block").setSelected(True)
outputs_box.setValue(2)
assert len(all_of(g.WireItem)) == 1 and len(part("Block").output_points) == 2
win.main_toolbar.undo_action.trigger()
assert len(all_of(g.WireItem)) == 2 and c.get_state() == before
win.main_toolbar.select_all_action.trigger()
inputs_box.setValue(3)
inputs_box.setValue(1)  # gates in a mixed selection keep their minimum of two
assert (part("Block").num_inputs, part("AND").num_inputs, part("OR").num_inputs) == (1, 2, 2)
check_wires()

# Copy, cut, paste; the clipboard may hold anything
win.new_circuit()
a, b = place("INPUT", -200, 0), place("NOT", 0, 0)
drag(a.output_points[0].get_scene_pos(), b.input_points[0].get_scene_pos())
win.main_toolbar.select_all_action.trigger()
win.main_toolbar.copy_action.trigger()
win.main_toolbar.paste_action.trigger()
win.main_toolbar.paste_action.trigger()
assert len(all_of(g.GateItem)) == 6 and len(all_of(g.WireItem)) == 3
assert len({g.xy(i.pos()) for i in all_of(g.GateItem)}) == 6
win.main_toolbar.cut_action.trigger()
assert len(all_of(g.GateItem)) == 4
for junk in (b"", b"[]", b"{}", b"\xff"):
    data = QMimeData()
    data.setData(g.CLIPBOARD_FORMAT, junk)
    app.clipboard().setMimeData(data)
    win.main_toolbar.paste_action.trigger()
    assert len(all_of(g.GateItem)) == 4 and "clipboard" in win.hint.text()

# Tools: Hand and Space move the view and never the circuit, Zoom zooms; every part has a button
before = c.get_state()
c.set_zoom(1)
c.centerOn(0, 0)
for start, stop in ((lambda: key(Qt.Key_H), lambda: key(Qt.Key_Escape)),
                    (lambda: QTest.keyPress(c, Qt.Key_Space), lambda: QTest.keyRelease(c, Qt.Key_Space))):
    start()
    old = c.horizontalScrollBar().value()
    middle = vp.rect().center()
    QTest.mousePress(vp, Qt.LeftButton, pos=middle)
    app.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(middle - QPoint(60, 0)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(vp, Qt.LeftButton, pos=middle - QPoint(60, 0))
    assert c.horizontalScrollBar().value() == old + 60
    stop()
    assert c.current_tool == "select" and c.dragMode() == c.RubberBandDrag and c.isInteractive()
key(Qt.Key_Z)
click((0, 0))
assert abs(c.transform().m11() - 1.25) < 1e-9 and "125%" in win.document_label.text()
key(Qt.Key_Escape)
win.main_toolbar.fit_action.trigger()
assert all(vp.rect().contains(c.mapFromScene(i.pos())) for i in all_of(g.GateItem))
c.set_zoom(1)
c.centerOn(0, 0)
assert c.get_state() == before
assert set(win.tool_strip.actions_by_tool) == set(w.TOOLS) | set(g.COMPONENT_TYPES)
win.tool_strip.actions_by_tool["NOR"].trigger()
assert c.current_tool == "NOR" and win.tool_strip.group_buttons[0].defaultAction().data() == "NOR"
c.set_tool("select")

# Labels: special characters are escaped, commands and math are not
for typed, tex in (("A_1", r"A\_1"), ("50% & #1", r"50\% \& \#1"), (r"a_b $x_1$ c_d", r"a\_b $x_1$ c\_d"),
                   (r"\textbf{x} 5\%", r"\textbf{x} 5\%"), ("cost $5", r"cost \$5"), ("x^2", r"x\^{}2"),
                   ("{", r"\{"), ("a\\", r"a\textbackslash{}"), (source, source)):
    assert escape_tex(typed) == tex, (typed, escape_tex(typed))

# Zoom (clamped), rulers and guides
c.zoom(2)
c.zoom(10)
assert abs(c.transform().m11() - 2) < 1e-9
c.set_zoom(1)
hr, _ = c.ruler_manager.get_rulers()
hr.set_offset(-200)
assert hr.world_to_widget(hr.widget_to_world(37)) == 37 and hr.world_to_widget(-200) == 0
c.clear_guides()
hr, vr = c.ruler_manager.get_rulers()
assert vr.height() > 200
c.centerOn(0, 0)
QTest.mouseClick(hr, Qt.LeftButton, pos=QPoint(80, 10))
QTest.mousePress(hr, Qt.LeftButton, pos=QPoint(80, 10))
QTest.mouseRelease(hr, Qt.LeftButton, pos=QPoint(80, hr.height() + 90))
guides = c.get_state()["guides"]
assert guides["vertical"] == [round(hr.widget_to_world(80), 2)] and guides["horizontal"] == [round(vr.widget_to_world(90), 2)]
win.main_toolbar.undo_action.trigger()
assert not c.get_state()["guides"]["horizontal"]
win.main_toolbar.clear_guides_action.trigger()
assert not c.get_state()["guides"]["vertical"]
guide = c.ruler_manager.guide_manager.add_vertical_guide(100)
guide.setPos(30, 50)
assert guide.get_position() == 130 and guide.pos().y() == 0
assert c.snap_position_to_grid(QPointF(128, 0)) == QPointF(130, 0)

# Dark and light mode: ink must contrast with the canvas, labels included, and the export stay the same
label = g.TextItem(source, QPointF(0, 250))
c.scene.addItem(label)
code = c.get_all_tikz_code()
for dark in (True, False):
    w.theme.apply(dark)
    app.processEvents()
    assert (g.shade(0).lightness() < 60) == dark and abs(g.shade(0).lightness() - g.shade(1).lightness()) > 150
    assert label.defaultTextColor() == g.shade(1)
    assert vp.grab().toImage().pixelColor(3, 3).lightness() < 100 if dark else True
assert c.get_all_tikz_code() == code

# Export
code = c.get_all_tikz_code()
assert "\\begin{tikzpicture}" in c.generate_complete_document().dumps() and source in code
win.new_circuit()
assert not c.get_state()["parts"] and not c.get_state()["wires"]
win.main_toolbar.undo_action.trigger()
assert c.get_state()["parts"] or c.get_state()["texts"], "New must be undoable"

# Save, open, unsaved changes. The dialogs are answered by the lambdas below.
win.confirm_discard = ask_to_save
answers, errors = [], []
w.QMessageBox.question = lambda *a: answers.pop(0)
w.QMessageBox.critical = lambda *a: errors.append(a[-1])
with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "my circuit.circuit")
    w.QFileDialog.getSaveFileName = lambda *a: (path, "")
    w.QFileDialog.getOpenFileName = lambda *a: (path, "")
    answers[:] = [w.QMessageBox.Discard]
    win.new_circuit()
    assert not win.is_modified() and not answers
    a, b = place("INPUT", -200, 0), place("NAND", 0, 0)
    b.setSelected(True)
    key(Qt.Key_R)
    drag(a.output_points[0].get_scene_pos(), b.input_points[1].get_scene_pos())
    place("MUX 4:1", 200, 0)
    c.scene.addItem(g.make_component("Block", 200, 200, 7, "$f_1$", 5))
    c.ruler_manager.add_horizontal_guide(210)
    c.scene.addItem(g.TextItem("≥ π\n" + source, QPointF(0, 250)))
    c.commit()
    saved = c.get_state()
    win.main_toolbar.save_action.trigger()
    assert not errors and not win.is_modified() and win.path == path and "my circuit" in win.windowTitle()

    key(Qt.Key_A, Qt.ControlModifier)
    win.main_toolbar.delete_action.trigger()
    assert win.is_modified() and win.isWindowModified()
    answers[:] = [w.QMessageBox.Cancel]
    win.new_circuit()
    assert win.path == path and win.is_modified()
    closing = QCloseEvent()
    answers[:] = [w.QMessageBox.Cancel]
    win.closeEvent(closing)
    assert not closing.isAccepted()
    answers[:] = [w.QMessageBox.Discard]
    win.main_toolbar.open_action.trigger()
    assert c.get_state() == saved and not win.is_modified() and not answers
    check_wires()

    # A bad file is refused and leaves the circuit alone
    with open(path, encoding="utf-8") as f:
        good = json.load(f)
    for where, bad in ((["format"], "other"), (["version"], 9), (["style"], []), (["wires"], None), (["guides"], []), (["guides", "vertical"], ["x"]), (["texts"], [1]),
                       (["parts", 0, 0], "NOPE"), (["parts", 0, 1], float("nan")), (["parts", 0, 1], "x"),
                       (["parts", 0, 3], 45), (["parts", 0, 4], 33), (["parts", 0, 4], 2.0), (["parts", 0, 6], 0), (["wires", 0, 1, 1], 7), (["wires", 0, 1, 2], 7), (["wires", 0, 2], [])):
        broken = target = copy.deepcopy(good)
        for step in where[:-1]:
            target = target[step]
        target[where[-1]] = bad
        with open(path, "w") as f:
            json.dump(broken, f)
        errors.clear()
        win.open_circuit()
        assert len(errors) == 1 and c.get_state() == saved, (where, bad, errors)
    good.update(version=1, parts=[p[:6] for p in good["parts"]])  # as saved by the first beta
    del good["guides"]
    with open(path, "w") as f:
        json.dump(good, f)
    win.open_circuit()
    assert c.get_state()["guides"] == {"horizontal": [], "vertical": []}
    saved = c.get_state()
    assert saved["parts"] and not win.is_modified()
    with open(path, "wb") as f:
        f.write(b"\xff\x00 not json")
    win.open_circuit()
    assert len(errors) == 2 and c.get_state() == saved

    errors.clear()
    assert not win.write_circuit(os.path.join(folder, "missing", "x.circuit")) and errors

# LaTeX runs with the user's own libraries, not those of the packaged Linux app
kept = dict(os.environ), getattr(sys, "frozen", False)
os.environ.update(LD_LIBRARY_PATH="/bundled", LD_LIBRARY_PATH_ORIG="/own")
sys.frozen = True
assert latex_environment()["LD_LIBRARY_PATH"] == "/own"
del os.environ["LD_LIBRARY_PATH_ORIG"]
assert "LD_LIBRARY_PATH" not in latex_environment()
sys.frozen = False
assert latex_environment()["LD_LIBRARY_PATH"] == "/bundled"
os.environ.clear()
os.environ.update(kept[0])
sys.frozen = kept[1]
print("selfcheck ok")
