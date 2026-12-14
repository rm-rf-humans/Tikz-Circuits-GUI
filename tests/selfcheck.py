"""Headless self-check for wiring, rotation, rulers, zoom and TikZ export: python tests/selfcheck.py"""
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt, QPointF
import logic.gates as g

app = QApplication(sys.argv)
win = g.LaTeXCircuitDesigner()
win.resize(1200, 800)
win.show()
app.processEvents()
c = win.canvas
mods = [Qt.NoModifier]
g.QApplication.keyboardModifiers = staticmethod(lambda: mods[0])


def click(scene_pt):
    c.handle_wire_click(c.mapFromScene(scene_pt))


def near(a, b, tol=0.6):
    return abs(a.x() - b.x()) < tol and abs(a.y() - b.y()) < tol


def wires():
    return [i for i in c.scene.items() if isinstance(i, g.WireItem)]


inp = g.make_component("INPUT", -300, 0, label="A")
and1 = g.make_component("AND", 0, 0, 3)
not1 = g.make_component("NOT", 150, 100)
dff = g.make_component("D FF", 300, 0)
for it in (inp, and1, not1, dff):
    c.scene.addItem(it)
c.set_tool("wire")

# INPUT -> AND input 1, straight
click(inp.output_points[0].get_scene_pos())
click(and1.input_points[0].get_scene_pos())
assert len(wires()) == 1, wires()

# AND output -> Shift+Ctrl vertical bend (output x=80 is off-grid: must not drift) -> NOT input
out = and1.output_points[0].get_scene_pos()
click(out)
mods[0] = Qt.ShiftModifier | Qt.ControlModifier
click(QPointF(out.x() + 3, out.y() + 101))
j = c.start_connection_point
assert isinstance(j, g.JunctionPoint)
assert j.get_scene_pos().x() == out.x(), ("drift", j.get_scene_pos(), out)
assert j.get_scene_pos().y() == 100, j.get_scene_pos()
mods[0] = Qt.NoModifier
click(not1.input_points[0].get_scene_pos())
assert not c.connecting and len(wires()) == 3

# Rotation keeps wires attached to the (moved) pins
pin = and1.output_points[0]
and1.rotate_gate()
assert and1.output_points[0] is pin and pin.connected_wires
assert pin.parentItem() is and1
w = pin.connected_wires[0]
assert near(w.start_connection.get_scene_pos(), pin.get_scene_pos())
and1.rotate_gate(); and1.rotate_gate(); and1.rotate_gate()
assert near(pin.get_scene_pos(), out), (pin.get_scene_pos(), out)

# Moving a gate: wire endpoint follows, bounding rect updated
and1.setPos(25, 25)
app.processEvents()
assert near(w.mapToScene(w.boundingRect().center()), (j.get_scene_pos() + pin.get_scene_pos()) / 2)
and1.setPos(0, 0)

# Multi-wiring: branch from the middle of an existing wire -> T junction, then to D FF's D input
seg = [x for x in wires() if j in (x.start_connection, x.end_connection) and x.end_connection is not j][0]
a, b = seg.start_connection.get_scene_pos(), seg.end_connection.get_scene_pos()
click((a + b) / 2)
t = c.start_connection_point
assert isinstance(t, g.JunctionPoint) and len(t.connected_wires) == 2
click(dff.input_points[0].get_scene_pos())
assert len(t.connected_wires) == 3 and not c.connecting

# Multi-wiring from a junction that already has wires (wires on top must not hide it)
before = len(j.connected_wires)
click(j.get_scene_pos())
assert c.start_connection_point is j
click(dff.input_points[1].get_scene_pos())
assert len(j.connected_wires) == before + 1

# Shorting two outputs through a junction is refused; a used input refuses a second wire
n_before = len(wires())
click(not1.output_points[0].get_scene_pos())
click(t.get_scene_pos())
assert len(wires()) == n_before, "output-output short allowed"
click(inp.output_points[0].get_scene_pos())
click(and1.input_points[0].get_scene_pos())
assert len(wires()) == n_before, "second wire into input allowed"
c.cancel_connection()

# Rulers / guides
hr, vr = c.ruler_manager.get_rulers()
hr.set_offset(-200); hr.set_scale(2)
assert hr.world_to_widget(hr.widget_to_world(37)) == 37 and hr.world_to_widget(-200) == 0
guide = c.ruler_manager.guide_manager.add_vertical_guide(100)
guide.setPos(30, 50)
assert guide.get_position() == 130 and guide.pos().y() == 0
c.ruler_manager.update_rulers()
assert guide.get_position() == 130
c.scene.removeItem(guide)
assert near(c.snap_position_to_grid(QPointF(128, 0)), QPointF(125, 0))

# Zoom
c.zoom(2)
assert abs(c.transform().m11() - 2) < 1e-9
c.zoom(10)  # clamped
assert abs(c.transform().m11() - 2) < 1e-9
c.reset_zoom()

# Text
txt = g.TextItem("$F = AB$", QPointF(0, -100))
c.scene.addItem(txt)

not1.rotate_gate(); dff.rotate_gate(); inp.rotate_gate(); inp.rotate_gate(); inp.rotate_gate()
code = c.get_all_tikz_code()
assert "logic gate inputs=nnn" in code and "\\fill" in code and "$F = AB$" in code
doc = c.generate_complete_document()
assert "\\begin{tikzpicture}" in doc.dumps()
win.new_circuit()
assert not c.scene.items()
print("selfcheck ok")
