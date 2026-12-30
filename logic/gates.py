import json
import sys
import os
import re
import math
from PyQt5.QtWidgets import (QApplication, QMainWindow, QVBoxLayout, QHBoxLayout,
                             QWidget, QToolBar, QAction, QGraphicsView, QGraphicsScene,
                             QGraphicsItem, QGraphicsRectItem, QGraphicsTextItem,
                             QToolBox, QPushButton, QLabel, QSpinBox, QLineEdit,
                             QTextEdit, QSplitter, QFileDialog, QMessageBox, QGroupBox,
                             QFormLayout, QComboBox, QGraphicsEllipseItem, QGraphicsPolygonItem,
                             QGraphicsPathItem, QGridLayout, QFrame, QInputDialog)
from PyQt5.QtCore import Qt, QEvent, QMimeData, QRect, QRectF, QPointF, pyqtSignal, QTimer, QLineF
from PyQt5.QtGui import QPen, QBrush, QColor, QFont, QPainter, QPixmap, QPolygonF, QPainterPath, QPainterPathStroker, QTransform, QFontInfo, QFontMetricsF
from pylatex import Document, Command, NoEscape


import theme
from theme import shade
from rulers import GuideLine, RulerManager
from toolbar.app_toolbar import HorizontalActionsToolbar
from logic import circuit_file
from logic.router import route, segment_hits
from logic.latex_label import escape_tex, render
from logic.pdf_export import compile_pdf

PX_PER_CM = 50  # scene pixels per TikZ centimetre
PT_PER_CM = 28.4528

GATE_TYPES = ["AND", "OR", "NOT", "NAND", "NOR", "XOR", "XNOR", "BUF"]
TERMINAL_TYPES = ["INPUT", "OUTPUT"]
# Style -> name in the panel. All gates of a circuit share one style; pins are the same in each.
GATE_STYLES = {"US": "US", "IEC": "IEC (EU)", "CDH": "CDH"}
IEC_SYMBOLS = {"AND": "&", "NAND": "&", "OR": "\u22651", "NOR": "\u22651", "XOR": "=1", "XNOR": "=1", "NOT": "1", "BUF": "1"}
TIKZ_LIBRARIES = "positioning, shapes.gates.logic.US, shapes.gates.logic.IEC, calc"
# Block name -> (left/input pin labels, right/output pin labels). "CLK" is drawn as a clock triangle.
BLOCK_SPECS = {
    "D FF": (["D", "CLK"], ["Q", "Q'"]),
    "T FF": (["T", "CLK"], ["Q", "Q'"]),
    "JK FF": (["J", "CLK", "K"], ["Q", "Q'"]),
    "SR FF": (["S", "CLK", "R"], ["Q", "Q'"]),
    "MUX 2:1": (["I0", "I1", "S"], ["Y"]),
    "MUX 4:1": (["I0", "I1", "I2", "I3", "S0", "S1"], ["Y"]),
    "DEC 2:4": (["A1", "A0"], ["Y0", "Y1", "Y2", "Y3"]),
    "Half Adder": (["A", "B"], ["S", "C"]),
    "Full Adder": (["A", "B", "Cin"], ["S", "Cout"]),
}
CIRCUIT_TYPES = ["Resistor", "Capacitor", "Inductor", "VoltageSource", "CurrentSource", "Diode", "Ground"]
COMPONENT_TYPES = GATE_TYPES + TERMINAL_TYPES + list(BLOCK_SPECS) + CIRCUIT_TYPES

GRID = 25  # pins sit on multiples of this around a part's origin, so snapped parts always line up

# Key -> (part, part with Shift)
COMPONENT_KEYS = {
    Qt.Key_A: ("AND", "NAND"),
    Qt.Key_O: ("OR", "NOR"),
    Qt.Key_X: ("XOR", "XNOR"),
    Qt.Key_N: ("NOT", "BUF"),
    Qt.Key_I: ("INPUT", "OUTPUT"),
    Qt.Key_F: ("D FF", "JK FF"),
    Qt.Key_M: ("MUX 2:1", "MUX 4:1"),
}

TOOL_KEYS = {Qt.Key_V: "select", Qt.Key_W: "wire", Qt.Key_T: "text", Qt.Key_H: "hand", Qt.Key_Z: "zoom"}

# TikZ "X gate US" input-to-output length = minimum width + this offset (pt), measured with pdflatex.
TIKZ_GATE_LENGTH_OFFSET_PT = {"and": 0.4, "or": -4.16, "xor": 2.22, "nand": 4.6,
                              "nor": 0.01, "xnor": 6.39, "not": 4.6, "buffer": 0.9}
TIKZ_TRIANGLE_SLOPE = 0.878  # triangles grow by this much per unit of minimum width, other gates by 1
CLIPBOARD_FORMAT = "application/x-tikz-circuit"


def tikz_point(p):
    """Scene point -> TikZ coordinate (cm, y axis up)."""
    return f"({p.x() / PX_PER_CM + 0.0:.2f}, {-p.y() / PX_PER_CM + 0.0:.2f})"  # + 0.0 avoids "-0.00"


def tikz_angle(angle):
    """Qt rotates clockwise (y down), TikZ counter-clockwise."""
    return (-angle) % 360


def xy(p):
    """QPointF -> plain (x, y), without the rounding noise of rotations."""
    return round(p.x(), 2) + 0.0, round(p.y(), 2) + 0.0


def polyline(points):
    return QPolygonF([QPointF(x, y) for x, y in points])


def unit(a, b):
    """Direction of the axis-aligned segment a-b."""
    return (b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1])


def on_segment(p, a, b):
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def snap_dragged(item, pos):
    """Grid-snap an item that is being moved. Groups skip the guides so they keep their shape."""
    if not item.scene():
        return pos
    return item.scene().views()[0].snap_position_to_grid(pos, len(item.scene().selectedItems()) <= 1)


def shortcut_hint(component_type):
    """' (Shift+A)' for parts that have a key, else ''."""
    for key, parts in COMPONENT_KEYS.items():
        if component_type in parts:
            return f" ({'Shift+' if parts.index(component_type) else ''}{chr(key)})"
    return ""


def tikz_label(label):
    return r"$\overline{Q}$" if label == "Q'" else label


def make_component(component_type, x, y, inputs=2, label=""):
    """Create the canvas item for a tool-panel component name."""
    if component_type in TERMINAL_TYPES:
        return TerminalItem(component_type, x, y, label)
    if component_type in CIRCUIT_TYPES:
        return CircuitPartItem(component_type, x, y, label)
    if component_type in BLOCK_SPECS:
        return BlockItem(component_type, x, y)
    return GateItem(component_type, x, y, 1 if component_type in ("NOT", "BUF") else inputs)


class CircuitCanvas(QGraphicsView):
    """Enhanced canvas with better connection handling"""

    message = pyqtSignal(str)       # hint or problem for the status bar
    tool_changed = pyqtSignal(str)
    style_changed = pyqtSignal(str)
    changed = pyqtSignal()          # the circuit, by an edit or by undo
    zoomed = pyqtSignal(float)
    CURSORS = {"select": Qt.ArrowCursor, "text": Qt.IBeamCursor, "zoom": Qt.PointingHandCursor}

    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)  # owned by the view, so it outlives the scrollbars during teardown
        # Wires change geometry whenever their endpoints move; a BSP index goes stale and breaks hit-testing.
        self.scene.setItemIndexMethod(QGraphicsScene.NoIndex)
        self.setScene(self.scene)

        # Set up the view
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

        # Drawing state
        self.current_tool = "select"
        self.connecting = False
        self.start_connection_point = None
        self.preview_wire = None
        self.wire_has_corners = False  # corners placed since the current wire was started
        self.hot_point = None          # highlighted pin/junction under the mouse
        self.press_pos = None          # where the left button went down, to tell clicks from drags
        self.pressed_junction = None
        self.tool_panel = None  # set by the main window; supplies input count / label for new parts
        self.context_menu = None       # set by the main window
        self.right_click_used = False  # it cancelled a tool or removed a guide, so no menu
        self.pastes = 0

        # Set scene size
        self.scene.setSceneRect(-2500, -2500, 5000, 5000)

        # Enable mouse tracking for preview wire
        self.setMouseTracking(True)

        self.grid_size = GRID
        self.snap_to_grid_enabled = True  # Renamed to avoid conflict
        self.show_grid = True

        self.ruler_manager = RulerManager(self)
        self.rulers_enabled = True

        self.gate_style = "US"
        self.loading = False
        self.history = [self.get_state()]
        self.history_index = 0

    def drawBackground(self, painter, rect):
        """Draw grid background"""
        if self.show_grid:
            painter.setPen(QPen(shade(0.2), 0.5))

            # Draw vertical lines
            left = int(rect.left()) - (int(rect.left()) % self.grid_size)
            top = int(rect.top()) - (int(rect.top()) % self.grid_size)

            lines = []
            x = left
            while x < rect.right():
                lines.append(QLineF(x, rect.top(), x, rect.bottom()))
                x += self.grid_size

            # Draw horizontal lines
            y = top
            while y < rect.bottom():
                lines.append(QLineF(rect.left(), y, rect.right(), y))
                y += self.grid_size

            painter.drawLines(lines)

        super().drawBackground(painter, rect)

    def snap_position_to_grid(self, pos, to_guides=True):
        # First snap to grid if enabled
        if self.snap_to_grid_enabled:
            x = round(pos.x() / self.grid_size) * self.grid_size
            y = round(pos.y() / self.grid_size) * self.grid_size
            pos = QPointF(x, y)

        # Then snap to guides if enabled and ruler_manager exists
        if to_guides and hasattr(self, 'ruler_manager') and self.ruler_manager:
            pos = self.ruler_manager.get_snap_position(pos)

        return pos

    def set_tool(self, tool):
        """Set the current drawing tool"""
        self.cancel_connection()
        self.scene.setFocusItem(None)  # finish editing a label
        self.current_tool = tool
        self.pan(tool == "hand")
        self.setFocus()  # single-key shortcuts work right after clicking a tool button
        self.tool_changed.emit(tool)
        self.show_hint()

    def pan(self, on):
        """Drag the view instead of the circuit: Hand tool, or Space held down."""
        self.setInteractive(not on)
        self.setDragMode(QGraphicsView.ScrollHandDrag if on else
                         QGraphicsView.RubberBandDrag if self.current_tool == "select" else QGraphicsView.NoDrag)
        if not on:
            self.viewport().setCursor(self.CURSORS.get(self.current_tool, Qt.CrossCursor))

    def show_hint(self):
        if self.connecting:
            hint = "Click a pin or wire to connect  |  click empty space to add a corner  |  double-click to end here  |  Esc to cancel"
        elif self.current_tool == "select":
            hint = "Drag from any pin to draw a wire  |  double-click a wire to branch from it  |  R rotates, arrow keys nudge"
        elif self.current_tool == "hand":
            hint = "Drag to move the view  |  hold Space to do this with any tool  |  Esc to stop"
        elif self.current_tool == "zoom":
            hint = "Click to zoom in  |  Alt-click to zoom out  |  Esc to stop"
        elif self.current_tool == "wire":
            hint = "Click a pin or a wire to start  |  drag a part to move it  |  Esc to stop"
        elif self.current_tool == "text":
            hint = r"Click to place text  |  math goes between $ signs, e.g. $\overline{A} \oplus B$  |  Esc to stop"
        else:
            hint = f"Click to place: {self.current_tool}  |  drag a part to move it  |  Esc to stop"
        self.message.emit(hint)

    # --- finding things under the mouse -------------------------------------------------

    def point_near(self, view_pos, radius):
        """Closest pin or junction within `radius` screen pixels."""
        pos = self.mapToScene(view_pos)
        r = radius / self.transform().m11()
        found = [(QLineF(pos, i.get_scene_pos()).length(), n, i)
                 for n, i in enumerate(self.scene.items(QRectF(pos.x() - r, pos.y() - r, 2 * r, 2 * r)))
                 if isinstance(i, WirePoint)]
        distance, _, point = min(found, default=(None, 0, None))
        return point if point and distance <= r else None

    def on_movable(self, view_pos):
        """On a part or label, and not on one of its pins?"""
        return isinstance(self.itemAt(view_pos), (GateItem, TextItem)) and not self.point_near(view_pos, 8)

    def wire_near(self, view_pos):
        r = 5
        for item in self.items(QRect(view_pos.x() - r, view_pos.y() - r, 2 * r + 1, 2 * r + 1)):
            if isinstance(item, WireItem):
                return item
        return None

    def set_hot_point(self, point):
        """Highlight the pin the mouse would grab: green, or red if the wire can't go there."""
        if self.hot_point:
            self.hot_point.set_highlight(None)
        self.hot_point = point
        if point:
            start = self.start_connection_point
            refused = point is not start and self.connection_error(start, point) if self.connecting else False
            point.set_highlight(QColor(255, 90, 90) if refused else QColor(100, 255, 100))

    # --- drawing wires ------------------------------------------------------------------

    def begin_wire(self, point=None, wire=None, scene_pos=None):
        """Start a wire at a pin/junction, or branch off the middle of `wire`."""
        if isinstance(point, ConnectionPoint) and point.role == 'input' and point.connected_wires:
            self.message.emit("This input already has a wire. Delete that wire first, or branch from it.")
            return
        self.commit()  # what Esc goes back to
        if wire:
            point = self.split_wire(wire, scene_pos)
        self.start_connection_point = point
        self.connecting = True
        self.wire_has_corners = False
        self.preview_wire = PreviewWire(point.get_scene_pos())
        self.scene.addItem(self.preview_wire)
        self.show_hint()

    def stop_preview(self):
        if self.preview_wire:
            self.scene.removeItem(self.preview_wire)
            self.preview_wire = None
        self.connecting = False
        self.start_connection_point = None
        self.set_hot_point(None)

    def finish_wire(self):
        self.stop_preview()
        self.commit()
        self.show_hint()

    def cancel_connection(self):
        """Drop the wire being drawn, including corners already placed"""
        if self.connecting:
            self.stop_preview()
            if self.get_state() != self.history[self.history_index]:
                self.load_state(self.history[self.history_index])
            self.show_hint()

    def handle_wire_click(self, view_pos, dropped=False):
        """One click while wiring. `dropped`: the end of a drag, which only ever connects."""
        scene_pos = self.mapToScene(view_pos)
        point = self.point_near(view_pos, 12)
        wire = None if point else self.wire_near(view_pos)

        if not self.connecting:
            if point or wire:
                self.begin_wire(point, wire, scene_pos)
            return

        start = self.start_connection_point
        if point is start:
            if not dropped:
                self.finish_wire()
            return
        if wire and wire.start_connection not in self.net(start):
            if self.would_short(start, wire.start_connection):
                self.message.emit("Can't connect: that would join two outputs together.")
                return
            point = self.split_wire(wire, scene_pos)  # T-junction onto an existing wire
        if point:
            error = self.connection_error(start, point)
            if error:
                self.message.emit(f"Can't connect: {error}.")
                return  # keep the wire going so another pin can be picked
            self.scene.addItem(WireItem(start, point))
            self.finish_wire()
            return
        if dropped:
            return  # released over nothing: the wire keeps following the mouse

        corner = self.snap_position_to_grid(scene_pos)
        if corner == start.get_scene_pos():
            return
        junction = JunctionPoint(corner.x(), corner.y())
        self.scene.addItem(junction)
        self.scene.addItem(WireItem(start, junction))
        self.start_connection_point = junction
        self.wire_has_corners = True
        self.update_preview(view_pos)

    def update_preview(self, view_pos):
        point = self.point_near(view_pos, 12)
        end = point or self.snap_position_to_grid(self.mapToScene(view_pos))
        if end != self.preview_wire.end:
            self.preview_wire.set_route(end, self.find_route(self.start_connection_point, end))

    def split_wire(self, wire, scene_pos):
        """Insert a junction into `wire` at its point closest to scene_pos and return it."""
        points = wire.points
        snapped = self.snap_position_to_grid(scene_pos)
        best = None
        for k, (a, b) in enumerate(zip(points, points[1:])):
            # segments are axis-aligned, so clamping each coordinate projects onto them
            x = min(max(scene_pos.x(), min(a[0], b[0])), max(a[0], b[0]))
            y = min(max(scene_pos.y(), min(a[1], b[1])), max(a[1], b[1]))
            distance = math.hypot(scene_pos.x() - x, scene_pos.y() - y)
            if best is None or distance < best[0]:
                # along the segment prefer a grid position
                x = min(max(snapped.x(), min(a[0], b[0])), max(a[0], b[0]))
                y = min(max(snapped.y(), min(a[1], b[1])), max(a[1], b[1]))
                best = (distance, k, (x, y))
        _, k, p = best

        junction = JunctionPoint(*p)
        self.scene.addItem(junction)
        end = wire.end_connection
        end.remove_wire(wire)
        wire.end_connection = junction
        junction.add_wire(wire)
        # both halves keep the path that was there
        wire.set_points(points[:k + 1] + [p])
        self.scene.addItem(WireItem(junction, end, [p] + points[k + 1:]))
        return junction

    def find_route(self, start, end, wire=None):
        """Path from a pin/junction to another one, or to a free scene position."""
        own_net = self.net(start)
        own, other = [], []
        # At a pin, wires share the trunk. At a junction the user chose the spot: leave the trunk right there.
        trunk = [w for p in (start, end) if isinstance(p, JunctionPoint) for w in p.connected_wires]
        for item in self.scene.items():
            # wires still waiting for their own route are skipped, they will route around this one
            if isinstance(item, WireItem) and item is not wire and item.cached_points:
                (own if item.start_connection in own_net and item not in trunk else other).append(item.cached_points)
        is_point = isinstance(end, WirePoint)
        return route(xy(start.get_scene_pos()), xy(end.get_scene_pos() if is_point else end),
                     start.direction(), end.direction() if is_point else None,
                     self.part_rects(), own, other, self.grid_size)

    def part_rects(self):
        return [item.obstacle() for item in self.scene.items() if isinstance(item, GateItem)]

    # --- mouse and keyboard ---------------------------------------------------------------

    def mousePressEvent(self, event):
        pos = event.pos()
        self.press_pos = self.pressed_junction = None
        self.right_click_used = event.button() == Qt.RightButton and (
            self.connecting or self.current_tool != "select" or isinstance(self.itemAt(pos), GuideLine))
        if self.right_click_used and (self.connecting or self.current_tool != "select"):
            self.escape()
            return
        if self.dragMode() == QGraphicsView.ScrollHandDrag:
            super().mousePressEvent(event)
            return
        if self.current_tool == "zoom" and event.button() == Qt.LeftButton:
            self.zoom(0.8 if event.modifiers() & Qt.AltModifier else 1.25)
            return
        if event.button() == Qt.LeftButton:
            if not self.connecting and self.on_movable(pos):
                super().mousePressEvent(event)  # any tool: pressing a part or label selects and moves it
                return
            if self.connecting or self.current_tool == "wire":
                was_connecting = self.connecting
                self.handle_wire_click(pos)
                if self.connecting and not was_connecting:
                    self.press_pos = pos
                return
            point = self.point_near(pos, 8)
            if isinstance(point, ConnectionPoint):  # any tool: pressing a pin starts a wire
                self.begin_wire(point)
                self.press_pos = pos
                return
            if self.current_tool == "select":
                self.pressed_junction = point  # click = wire from it, drag = move it
                self.press_pos = pos
            elif self.current_tool == "text":
                text = TextItem("Text", self.mapToScene(pos))
                self.scene.addItem(text)
                text.start_editing()
                return
            elif self.current_tool in COMPONENT_TYPES:
                self.place_component(self.mapToScene(pos))
                return
        if self.current_tool == "select":
            super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        if self.right_click_used or not self.context_menu:
            return
        item = self.itemAt(event.pos())
        while item and not item.flags() & QGraphicsItem.ItemIsSelectable:
            item = item.parentItem()
        if item and not item.isSelected():
            self.scene.clearSelection()
            item.setSelected(True)
        self.context_menu.popup(event.globalPos())

    def mouseReleaseEvent(self, event):
        if self.dragMode() == QGraphicsView.ScrollHandDrag:
            super().mouseReleaseEvent(event)
            return
        dragged = self.press_pos is not None and \
            (event.pos() - self.press_pos).manhattanLength() >= QApplication.startDragDistance()
        junction, self.press_pos, self.pressed_junction = self.pressed_junction, None, None
        if self.connecting:
            if dragged:
                self.handle_wire_click(event.pos(), dropped=True)
            return
        super().mouseReleaseEvent(event)
        if junction and not dragged and junction.scene() and not event.modifiers():
            self.begin_wire(junction)
        else:
            self.commit()

    def mouseDoubleClickEvent(self, event):
        if self.dragMode() == QGraphicsView.ScrollHandDrag or self.current_tool == "zoom":
            self.mousePressEvent(event)  # just another click
            return
        if self.connecting:
            if self.wire_has_corners:
                self.finish_wire()
            return
        if event.button() != Qt.LeftButton or self.point_near(event.pos(), 8):
            return
        if self.current_tool != "select" and not self.on_movable(event.pos()):
            return  # the second press of a double-click must not place a second part
        wire = self.wire_near(event.pos())
        if wire and self.current_tool == "select":
            self.begin_wire(wire=wire, scene_pos=self.mapToScene(event.pos()))
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        if self.connecting:
            self.update_preview(event.pos())
        if self.current_tool not in ("hand", "zoom") and (not event.buttons() or self.connecting):
            point = self.point_near(event.pos(), 12 if self.connecting else 8)
            if point is not self.hot_point:
                self.set_hot_point(point)
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        """Handle key presses"""
        focus = self.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            if event.key() == Qt.Key_Escape:
                focus.clearFocus()
            else:
                super().keyPressEvent(event)  # typing into a text label
            return

        key = event.key()
        shift = bool(event.modifiers() & Qt.ShiftModifier)
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if event.modifiers() & Qt.ControlModifier:
            if key in (Qt.Key_Plus, Qt.Key_Equal):
                self.zoom(1.25)
            elif key == Qt.Key_Minus:
                self.zoom(0.8)
            elif key == Qt.Key_0:
                self.reset_zoom()
            else:
                super().keyPressEvent(event)
        elif key == Qt.Key_Escape:
            self.escape()
        elif key == Qt.Key_Space:
            if not event.isAutoRepeat():
                self.pan(True)
        elif key in COMPONENT_KEYS:
            self.set_tool(COMPONENT_KEYS[key][shift])
        elif key in TOOL_KEYS:
            self.set_tool(TOOL_KEYS[key])
        elif key == Qt.Key_R:
            self.toggle_rulers() if shift else self.rotate_selected()
        elif key == Qt.Key_G:
            self.toggle_grid_display()
        elif key in arrows and self.scene.selectedItems():
            self.nudge_selected(*arrows[key])
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self.pan(self.current_tool == "hand")
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.pan(self.current_tool == "hand")  # Space may be released elsewhere
        super().focusOutEvent(event)

    def escape(self):
        """Back out one step: the wire being drawn, then the tool, then the selection."""
        if self.connecting:
            self.cancel_connection()
        elif self.current_tool != "select":
            self.set_tool("select")
        else:
            self.scene.clearSelection()

    def label_edited(self, text):
        if "$" in text and not render(text, 13, shade(1).name()):
            self.message.emit("Can't preview this LaTeX here. It is still exported as typed.")
        self.commit()

    # --- editing --------------------------------------------------------------------------

    def place_component(self, scene_pos):
        pos = self.snap_position_to_grid(scene_pos)
        inputs, label = 2, ""
        if self.tool_panel:
            inputs = int(self.tool_panel.inputs_combo.currentText())
            label = self.tool_panel.value_edit.text().strip()
        if self.current_tool in TERMINAL_TYPES and not label:
            label = self.next_terminal_label(self.current_tool)
        part = make_component(self.current_tool, pos.x(), pos.y(), inputs, label)
        part.set_style(self.gate_style)
        self.scene.addItem(part)

    def set_gate_style(self, style):
        """Redraw all gates in another style; wires stay attached."""
        self.cancel_connection()
        self.gate_style = style
        for item in self.scene.items():
            if isinstance(item, GateItem):
                item.set_style(style)
        self.style_changed.emit(style)
        self.commit()

    def next_terminal_label(self, terminal_type):
        """First unused label: A, B, C... for inputs, F, F1, F2... for outputs."""
        used = {i.label for i in self.scene.items() if isinstance(i, GateItem) and i.gate_type in TERMINAL_TYPES}
        names = [chr(c) for c in range(ord("A"), ord("Z") + 1) if chr(c) != "F"] if terminal_type == "INPUT" else ["F"]
        prefix = "X" if terminal_type == "INPUT" else "F"
        n = 1
        while names[0] in used:
            names.pop(0)
            if not names:
                names.append(f"{prefix}{n}")
                n += 1
        return names[0]

    def rotate_selected(self):
        parts = [i for i in self.scene.selectedItems() if isinstance(i, GateItem)]
        for part in parts:
            part.rotate_gate()
        if parts:
            self.commit()
        else:
            self.message.emit("Select a part first, then press R to rotate it.")

    def copy_selected(self):
        """Selection to the clipboard. Returns whether there was any."""
        state = self.get_state(self.scene.selectedItems())
        if not any(state.values()):
            return False
        data = QMimeData()
        data.setData(CLIPBOARD_FORMAT, json.dumps({"style": self.gate_style, **state}).encode())
        QApplication.clipboard().setMimeData(data)
        self.pastes = 0
        return True

    def paste(self):
        try:
            state = json.loads(bytes(QApplication.clipboard().mimeData().data(CLIPBOARD_FORMAT)))
            circuit_file.check(state, COMPONENT_TYPES, GATE_TYPES, GATE_STYLES)
        except (KeyError, TypeError, ValueError):
            self.message.emit("There are no circuit parts on the clipboard.")
            return
        self.cancel_connection()
        self.scene.clearSelection()
        self.pastes += 1  # each one a bit further, so they don't pile up
        self.add_state(state, offset=2 * self.grid_size * self.pastes, select=True)
        self.commit()

    def nudge_selected(self, dx, dy):
        for item in self.scene.selectedItems():
            if isinstance(item, (GateItem, JunctionPoint, TextItem)):
                item.setPos(item.pos() + QPointF(dx, dy) * self.grid_size)
        self.commit()

    def select_all(self):
        for item in self.scene.items():
            if isinstance(item, (GateItem, WireItem, JunctionPoint, TextItem)):
                item.setSelected(True)

    def duplicate_selected(self):
        state = self.get_state(self.scene.selectedItems())
        if any(state.values()):
            self.scene.clearSelection()
            self.add_state(state, offset=2 * self.grid_size, select=True)
            self.commit()

    def delete_selected(self):
        self.cancel_connection()
        for item in self.scene.selectedItems():
            if item.scene() is None:
                continue  # already went together with something else
            if isinstance(item, WireItem):
                self.remove_wire(item)
                continue
            points = [item] if isinstance(item, JunctionPoint) else \
                item.input_points + item.output_points if isinstance(item, GateItem) else []
            for point in points:
                for wire in list(point.connected_wires):
                    if wire.scene():
                        self.remove_wire(wire)
            if item.scene():
                self.scene.removeItem(item)
        self.commit()

    def remove_wire(self, wire):
        """Remove a wire and whatever it leaves dangling, up to the next pin or branch."""
        self.scene.removeItem(wire)
        for point in (wire.start_connection, wire.end_connection):
            point.remove_wire(wire)
        for point in (wire.start_connection, wire.end_connection):
            if isinstance(point, JunctionPoint) and point.scene():
                if len(point.connected_wires) == 1:
                    self.remove_wire(point.connected_wires[0])
                elif not point.connected_wires:
                    self.set_hot_point(None)
                    self.scene.removeItem(point)

    # --- undo history ---------------------------------------------------------------------

    def get_state(self, items=None):
        """Plain-data copy of the circuit (or of `items`), see add_state."""
        everything = self.scene.items(Qt.AscendingOrder)
        chosen = everything if items is None else [i for i in everything if i in items]
        parts = [i for i in chosen if isinstance(i, GateItem)]
        dots = [i for i in chosen if isinstance(i, JunctionPoint)]
        refs = {dot: ("dot", n, 0) for n, dot in enumerate(dots)}
        for n, part in enumerate(parts):
            refs.update({p: ("in", n, p.index) for p in part.input_points})
            refs.update({p: ("out", n, p.index) for p in part.output_points})
        state = {} if items is not None else {
            "style": self.gate_style,
            "guides": {k: [round(p, 2) for p in v] for k, v in self.ruler_manager.get_guide_positions().items()}}
        return {
            **state,
            "parts": [(p.gate_type, *xy(p.pos()), p.angle, p.num_inputs, getattr(p, "label", "")) for p in parts],
            "dots": [xy(d.pos()) for d in dots],
            "texts": [(t.toPlainText(), *xy(t.pos())) for t in chosen if isinstance(t, TextItem)],
            "wires": [(refs[w.start_connection], refs[w.end_connection], tuple(w.points)) for w in chosen
                      if isinstance(w, WireItem) and w.start_connection in refs and w.end_connection in refs],
        }

    def add_state(self, state, offset=0, select=False):
        """Add everything in `state` to the canvas."""
        parts, dots, added = [], [], []
        for kind, x, y, angle, inputs, label in state["parts"]:
            part = make_component(kind, x + offset, y + offset, inputs, label)
            part.set_style(self.gate_style)
            for _ in range(angle // 90):
                part.rotate_gate()
            parts.append(part)
        for x, y in state["dots"]:
            dots.append(JunctionPoint(x + offset, y + offset))
        added = parts + dots + [TextItem(t, QPointF(x + offset, y + offset)) for t, x, y in state["texts"]]

        def find(ref):
            kind, n, index = ref
            return dots[n] if kind == "dot" else \
                (parts[n].input_points if kind == "in" else parts[n].output_points)[index]
        for start, end, points in state["wires"]:
            added.append(WireItem(find(start), find(end), [(x + offset, y + offset) for x, y in points]))
        for item in added:
            self.scene.addItem(item)
            item.setSelected(select)

    def load_state(self, state):
        """Replace the circuit and the guides."""
        self.set_hot_point(None)
        self.loading = True  # removing a focused text must not record history
        for item in self.scene.items():
            if isinstance(item, (GateItem, WireItem, JunctionPoint, TextItem)):
                self.scene.removeItem(item)
        self.clear_guides()
        for y in state["guides"]["horizontal"]:
            self.ruler_manager.add_horizontal_guide(y)
        for x in state["guides"]["vertical"]:
            self.ruler_manager.add_vertical_guide(x)
        self.gate_style = state["style"]
        self.style_changed.emit(self.gate_style)
        self.add_state(state)
        self.loading = False
        self.changed.emit()

    def commit(self):
        """Record the circuit in the undo history if it changed."""
        if self.loading or self.connecting:
            return
        rects = self.part_rects()
        for wire in self.scene.items():
            if isinstance(wire, WireItem) and any(
                    segment_hits(p, q, r) for p, q in zip(wire.points, wire.points[1:]) for r in rects):
                wire.update_position()  # a part was dropped on it: go around
        state = self.get_state()
        if state != self.history[self.history_index]:
            # shortcut: 200 full snapshots, store diffs if circuits reach thousands of parts
            self.history = self.history[:self.history_index + 1][-199:] + [state]
            self.history_index = len(self.history) - 1
            self.changed.emit()

    def undo(self):
        self.step_history(-1)

    def redo(self):
        self.step_history(1)

    def step_history(self, step):
        if self.connecting:
            self.cancel_connection()
            return
        self.commit()
        if 0 <= self.history_index + step < len(self.history):
            self.history_index += step
            self.load_state(self.history[self.history_index])
        else:
            self.message.emit("Nothing to undo." if step < 0 else "Nothing to redo.")

    def toggle_rulers(self):
        if hasattr(self, 'ruler_manager') and self.ruler_manager:
            self.ruler_manager.toggle_rulers()

    def clear_guides(self):
        if hasattr(self, 'ruler_manager') and self.ruler_manager:
            self.ruler_manager.clear_guides()

    def set_guide_snap_enabled(self, enabled):
        if hasattr(self, 'ruler_manager') and self.ruler_manager:
            self.ruler_manager.set_guide_snap_enabled(enabled)

    def toggle_grid_display(self):
        """Toggle grid display on/off"""
        self.show_grid = not self.show_grid
        self.viewport().update()

    def set_grid_size(self, size):
        """Set grid size"""
        self.grid_size = max(5, size)
        self.viewport().update()

    def zoom(self, factor):
        """Zoom by factor, limited to 20%..500%."""
        scale = self.transform().m11() * factor
        if 0.2 <= scale <= 5:
            self.set_zoom(scale)

    def set_zoom(self, scale):
        scale = min(max(scale, 0.2), 5)
        self.setTransform(QTransform.fromScale(scale, scale))
        self.ruler_manager.update_rulers()
        self.zoomed.emit(scale)

    def fit_zoom(self):
        """Show the whole circuit."""
        area = QRectF()
        for item in self.scene.items():
            if isinstance(item, (GateItem, WireItem, TextItem)):
                area |= item.sceneBoundingRect()
        if area.isEmpty():
            self.set_zoom(1)
            self.centerOn(0, 0)
            return
        view = self.viewport().size()
        self.set_zoom(min(view.width() / area.width(), view.height() / area.height(), 2.2) * 0.9)
        self.centerOn(area.center())

    def reset_zoom(self):
        self.set_zoom(1)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.NativeGesture and event.gestureType() == Qt.ZoomNativeGesture:
            self.zoom(1 + event.value())  # trackpad pinch
            return True
        return super().viewportEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:  # labels keep their own colour, all else is painted fresh
            for item in self.scene.items():
                if isinstance(item, TextItem):
                    item.setDefaultTextColor(shade(1))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.ruler_manager.update_rulers()

    def net(self, point):
        """Every pin and junction electrically connected to point, itself included."""
        seen, stack = {point}, [point]
        while stack:
            for wire in stack.pop().connected_wires:
                for q in (wire.start_connection, wire.end_connection):
                    if q not in seen:
                        seen.add(q)
                        stack.append(q)
        return seen

    def would_short(self, point1, point2):
        """Would joining these two nets tie two output pins together?"""
        pins = self.net(point1) | self.net(point2)
        return sum(isinstance(p, ConnectionPoint) and p.role == 'output' for p in pins) > 1

    def connection_error(self, point1, point2):
        """Why these two points can't be wired together, or "" if they can."""
        # An input pin takes exactly one wire, whether it comes from a pin or a junction
        for p in (point1, point2):
            if isinstance(p, ConnectionPoint) and p.role == 'input' and p.connected_wires:
                return "that input already has a wire"
        if point2 in self.net(point1):
            return "those are already connected"
        if isinstance(point1, ConnectionPoint) and isinstance(point2, ConnectionPoint):
            if point1.role and point1.role == point2.role:
                return f"both pins are {point1.role}s"
        if self.would_short(point1, point2):
            return "that would join two outputs together"
        return ""

    def net_dots(self):
        """Positions where 3+ wire directions of one net meet: the only places that get a dot."""
        dots, done = [], set()
        wires = [i for i in self.scene.items() if isinstance(i, WireItem)]
        for first in wires:
            if first.start_connection in done:
                continue
            net = self.net(first.start_connection)
            done |= net
            segments = [s for w in wires if w.start_connection in net for s in zip(w.points, w.points[1:]) if s[0] != s[1]]
            arms = {p: set() for s in segments for p in s}
            for pin in net:
                if pin.direction():  # the pin's own lead counts as an arm
                    arms.setdefault(xy(pin.get_scene_pos()), set()).add((-pin.direction()[0], -pin.direction()[1]))
            for p, directions in arms.items():
                for a, b in segments:
                    if on_segment(p, a, b):
                        directions.update(unit(p, q) for q in (a, b) if q != p)
            dots += [p for p, directions in arms.items() if len(directions) >= 3]
        return dots

    def drawForeground(self, painter, rect):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(shade(1)))
        for x, y in self.net_dots():
            painter.drawEllipse(QPointF(x, y), 4, 4)

    def component_ids(self, components):
        """TikZ node names: type name, numbered when the type is used more than once."""
        ids = {}
        for i, comp in enumerate(components):
            slug = re.sub(r'[^a-z0-9]', '', comp.gate_type.lower())
            same_type = sum(c.gate_type == comp.gate_type for c in components)
            ids[comp] = f"{slug}{i+1}" if same_type > 1 else slug
        return ids

    def get_tikz_lines(self):
        """The tikzpicture environment for everything on the canvas."""
        items = self.scene.items()
        components = [i for i in items if isinstance(i, GateItem)]
        wires = [i for i in items if isinstance(i, WireItem)]
        dots = self.net_dots()
        texts = [i for i in items if isinstance(i, TextItem)]

        lines = ["\\begin{tikzpicture}[line cap=round, line join=round]"]
        if components:
            lines.append("    % Components")
            ids = self.component_ids(components)
            lines += [comp.get_tikz_code(ids[comp]) for comp in components]
        if dots:
            lines += ["    ", "    % Junctions"]
            lines += [f"    \\fill {tikz_point(QPointF(x, y))} circle (1.5pt);" for x, y in dots]
        if wires:
            lines += ["    ", "    % Connections"]
            lines += [wire.get_tikz_code() for wire in wires]
        if texts:
            lines += ["    ", "    % Text"]
            lines += [text.get_tikz_code() for text in texts]
        lines.append("\\end{tikzpicture}")
        return lines

    def get_all_tikz_code(self):
        """Generate TikZ code for all items in the scene"""
        tikz_code = []
        tikz_code.append("\\documentclass[tikz, border=15pt]{standalone}")
        tikz_code.append(f"\\usetikzlibrary{{{TIKZ_LIBRARIES}}}")
        tikz_code.append("\\usepackage{amsmath}")
        tikz_code.append("\\begin{document}")
        tikz_code += self.get_tikz_lines()
        tikz_code.append("\\end{document}")
        return "\n".join(tikz_code)

    def generate_complete_document(self):
        """Generate a complete LaTeX document with the circuit"""
        doc = Document(documentclass='standalone',
                      document_options=['tikz', 'border=15pt'])

        # Add required packages and libraries
        doc.packages.append(Command('usetikzlibrary', TIKZ_LIBRARIES))
        doc.packages.append(Command('usepackage', 'amsmath'))
        doc.append(NoEscape("\n".join(self.get_tikz_lines())))
        return doc

class WirePoint(QGraphicsEllipseItem):
    """Something a wire can end on: a pin of a part, or a junction."""

    def __init__(self, radius):
        super().__init__(-radius, -radius, 2 * radius, 2 * radius)
        self.connected_wires = []
        self.highlight = None

    def set_highlight(self, color):
        """Enlarge and colour the point while the mouse would grab it; None to reset."""
        self.highlight = color
        self.setScale(2 if color else 1)
        self.update()

    def paint(self, painter, option, widget):
        painter.setPen(QPen(QColor(255, 0, 0) if self.isSelected() else shade(0.6), 1))
        painter.setBrush(QBrush(self.highlight or shade(0.2)))
        painter.drawEllipse(self.rect())

    def get_scene_pos(self):
        return self.mapToScene(QPointF(0, 0))

    def direction(self):
        """Unit vector a wire leaves in, None if any will do."""
        return None

    def add_wire(self, wire):
        """Add a wire connected to this point"""
        self.connected_wires.append(wire)

    def remove_wire(self, wire):
        """Remove a wire from this point"""
        if wire in self.connected_wires:
            self.connected_wires.remove(wire)

    def update_connected_wires(self):
        """Let all wires connected to this point find a new route"""
        for wire in self.connected_wires:
            wire.update_position()


class JunctionPoint(WirePoint):
    """Corner, branch or loose end of a wire. The black dot of a branch is drawn by the canvas."""

    def __init__(self, x, y):
        super().__init__(4)
        self.setPos(x, y)
        self.setZValue(1)  # above its wires, or they would take the mouse press
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)

    def paint(self, painter, option, widget):
        # a plain corner is just part of the wire until you point at it
        if len(self.connected_wires) < 2 or self.highlight or self.isSelected():
            super().paint(painter, option, widget)

    def itemChange(self, change, value):
        """Handle item changes (like position changes)"""
        if change == QGraphicsItem.ItemPositionChange:
            value = snap_dragged(self, value)
        elif change == QGraphicsItem.ItemPositionHasChanged:
            self.update_connected_wires()
        return super().itemChange(change, value)


class ConnectionPoint(WirePoint):
    """Visual connection point for gate inputs/outputs"""

    def __init__(self, parent_gate, point_type, index, x, y):
        super().__init__(3)
        self.parent_gate = parent_gate
        self.point_type = point_type  # 'input' (left side) or 'output' (right side)
        self.role = point_type if parent_gate.digital else ""  # circuit parts have no direction: wire them freely
        self.index = index
        self.setPos(x, y)
        self.setParentItem(parent_gate)

    def direction(self):
        out = self.parent_gate.get_rotation_transform().map(QPointF(*self.parent_gate.FACING[self.point_type]))
        return round(out.x()), round(out.y())


class GateItem(QGraphicsItem):
    """Custom graphics item for logic gates with proper shapes.

    The origin is the centre of the part; pins lie on grid multiples around it, in every rotation.
    """

    PIN_X = 2 * GRID  # distance of the pins from the centre
    style = "US"
    FACING = {'input': (-1, 0), 'output': (1, 0)}  # which way wires leave the pins, unrotated
    digital = True  # pins are inputs and outputs, with rules about what may be joined

    def __init__(self, gate_type, x, y, inputs=2):
        super().__init__()
        self.gate_type = gate_type
        self.num_inputs = inputs
        self.setPos(x, y)

        # Make it movable and selectable
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)

        # Item dimensions
        self.width, self.height = self.size()
        self.angle = 0 # Angle for rotation

        # Connection points
        self.input_points = []
        self.output_points = []

        self.create_connection_points()

    def size(self):
        if self.style == "IEC":
            return 50, max(50, max(abs(p.y()) for _, p in self.pin_layout()) * 2 + 30)
        return (40, 39) if self.gate_type in ("NOT", "BUF") else (80, 60)

    def set_style(self, style):
        self.prepareGeometryChange()
        self.style = style
        self.width, self.height = self.size()
        self.update()

    def pin_layout(self):
        """Unrotated (type, local position) of every pin: inputs first, then outputs."""
        # symmetric rows; an even count leaves the middle row free
        half = self.num_inputs // 2
        rows = [r for r in range(-half, half + 1) if r or self.num_inputs % 2]
        return [('input', QPointF(-self.PIN_X, r * GRID)) for r in rows] + [('output', QPointF(self.PIN_X, 0))]

    def body_rect(self):
        return QRectF(-self.width / 2, -self.height / 2, self.width, self.height)

    def tip_x(self):
        """Where the drawn shape ends on the output side, negation circle included."""
        if self.style == "IEC":
            return 32.4 if self.gate_type in ("NAND", "NOR", "XNOR", "NOT") else 25
        return {"NAND": 45, "NOR": 45, "XNOR": 45, "NOT": 27, "BUF": 20}.get(self.gate_type, 40)

    def leads(self):
        """Lines joining the pins to the body, drawn underneath it."""
        back, half = -self.width / 2, self.height / 2
        if self.style != "IEC" and self.gate_type in ("XOR", "XNOR"):
            back, half = back - 6, half - 3  # corner of the extra arc
        for kind, p in self.pin_layout():
            if kind == 'output':
                yield QPointF(self.tip_x(), 0), p
            elif self.style == "IEC":
                yield p, QPointF(back, p.y())
            elif abs(p.y()) > half:
                yield p, QPointF(back, p.y())  # outer inputs of wide gates meet the extended back edge
                yield QPointF(back, p.y()), QPointF(back, half if p.y() > 0 else -half)
            else:
                yield p, QPointF(-10 if p.y() == 0 else -26, p.y())  # ends hidden under curved backs too

    def obstacle(self):
        """Scene rect (l, t, r, b) that wires have to go around: body and pins."""
        points = [p for _, p in self.pin_layout()]
        r = self.body_rect()
        box = QPolygonF(points + [r.topLeft(), r.bottomRight()]).boundingRect()
        box = self.mapRectToScene(self.get_rotation_transform().mapRect(box))
        return (*xy(box.topLeft()), *xy(box.bottomRight()))

    def rotate_gate(self):
        self.prepareGeometryChange() # Notify before the bounding rect changes
        self.angle = (self.angle + 90) % 360
        self.place_pins()  # move the existing pins so their wires stay attached
        self.update_connected_wires()
        self.update()

    def get_rotation_transform(self):
        """Get the rotation transform used for this gate"""
        return QTransform().rotate(self.angle)

    def local_to_scene(self, p):
        """Unrotated local point -> scene point."""
        return self.mapToScene(self.get_rotation_transform().map(p))

    def create_connection_points(self):
        """Create input and output connection points"""
        for kind, _ in self.pin_layout():
            points = self.input_points if kind == 'input' else self.output_points
            points.append(ConnectionPoint(self, kind, len(points), 0, 0))
        self.place_pins()

    def place_pins(self):
        """Position the pins for the current rotation."""
        transform = self.get_rotation_transform()
        for point, (_, pos) in zip(self.input_points + self.output_points, self.pin_layout()):
            point.setPos(transform.map(pos))

    def boundingRect(self):
        r = self.body_rect()
        points = [p for _, p in self.pin_layout()] + [r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()]
        # Padding covers pens, negation bubbles and the selection outline
        return self.get_rotation_transform().map(QPolygonF(points)).boundingRect().adjusted(-8, -8, 8, 8)

    def paint(self, painter, option, widget):
        painter.setRenderHint(QPainter.Antialiasing)

        pen = QPen(shade(1), 2)
        if self.isSelected():
            pen.setColor(QColor(255, 0, 0)) # Highlight selected item
        painter.setPen(pen)
        painter.setBrush(QBrush(shade(0))) # Gate body color

        painter.save() # Save painter state
        painter.setTransform(self.get_rotation_transform(), True)
        self.draw_shape(painter)
        painter.restore() # Restore painter state (removes rotation for other items)

    def draw_shape(self, painter):
        for a, b in self.leads():
            painter.drawLine(a, b)
        if self.style == "IEC":
            body = self.body_rect()
            painter.drawRect(body)
            painter.setFont(QFont("Arial", 11))
            painter.drawText(body.adjusted(0, 3, 0, 0), Qt.AlignHCenter | Qt.AlignTop, IEC_SYMBOLS[self.gate_type])
            if self.tip_x() > body.right():
                r = (self.tip_x() - body.right()) / 2
                painter.drawEllipse(QPointF(body.right() + r, 0), r, r)
            return
        painter.translate(-self.width / 2, 0)  # the shapes below are drawn from x = 0 to width
        if self.gate_type == "AND":
            self.draw_and_gate(painter)
        elif self.gate_type == "OR":
            self.draw_or_gate(painter)
        elif self.gate_type == "NOT":
            self.draw_not_gate(painter)
        elif self.gate_type == "BUF":
            self.draw_buffer_gate(painter)
        elif self.gate_type == "NAND":
            self.draw_and_gate(painter)
            self.draw_negation_circle(painter, self.width, 0) # Circle at output
        elif self.gate_type == "NOR":
            self.draw_or_gate(painter)
            self.draw_negation_circle(painter, self.width, 0) # Circle at output
        elif self.gate_type == "XOR":
            self.draw_xor_gate(painter)
        elif self.gate_type == "XNOR":
            self.draw_xor_gate(painter)
            self.draw_negation_circle(painter, self.width, 0) # Circle at output

    def draw_and_gate(self, painter):
        """Draw AND gate shape"""
        path = QPainterPath()
        path.moveTo(0, -self.height/2)
        if self.style == "CDH":  # pointed
            path.lineTo(self.width * 0.4, -self.height/2)
            path.quadTo(self.width * 0.78, -self.height/2, self.width, 0)
            path.quadTo(self.width * 0.78, self.height/2, self.width * 0.4, self.height/2)
            path.lineTo(0, self.height/2)
            path.closeSubpath()
            painter.drawPath(path)
            return
        path.lineTo(self.width - self.height/2, -self.height/2)
        path.arcTo(self.width - self.height, -self.height/2, self.height, self.height, 90, -180)
        path.lineTo(0, self.height/2)
        path.closeSubpath()
        painter.drawPath(path)

    def draw_or_gate(self, painter):
        """Draw OR gate shape"""
        path = QPainterPath()
        path.moveTo(0, -self.height/2)
        path.quadTo(self.width/4, -self.height/4, self.width/4, 0) # Inner curve control point 1
        path.quadTo(self.width/4, self.height/4, 0, self.height/2)  # Inner curve control point 2

        path.quadTo(self.width * 0.6, self.height/2 * 0.7, self.width, 0) # Top outer curve
        path.quadTo(self.width * 0.6, -self.height/2 * 0.7, 0, -self.height/2) # Bottom outer curve
        painter.drawPath(path)

    def draw_xor_gate(self, painter):
        """Draw XOR gate shape"""
        self.draw_or_gate(painter) # Draw OR shape first

        painter.save()
        extra_arc_path = QPainterPath()

        arc_x_offset = -8
        extra_arc_path.moveTo(arc_x_offset, -self.height/2)
        extra_arc_path.quadTo(arc_x_offset + self.width/8, -self.height/4, arc_x_offset + self.width/8, 0)
        extra_arc_path.quadTo(arc_x_offset + self.width/8, self.height/4, arc_x_offset, self.height/2)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(extra_arc_path)
        painter.restore()

    def draw_not_gate(self, painter):
        """Draw NOT gate shape (triangle with circle)"""
        self.draw_buffer_gate(painter)
        painter.drawEllipse(QPointF(self.width + 3.5, 0), 3.5, 3.5)

    def draw_buffer_gate(self, painter):
        """Draw buffer shape (triangle, no circle)"""
        painter.drawPolygon(QPolygonF([
            QPointF(0, -self.height/2),
            QPointF(0, self.height/2),
            QPointF(self.width, 0)
        ]))

    def draw_negation_circle(self, painter, x, y):

        circle_radius = 5
        painter.drawEllipse(QPointF(x, y), circle_radius, circle_radius)

    def itemChange(self, change, value):
        """Handle item changes (like position changes)"""
        if change == QGraphicsItem.ItemPositionChange:
            value = snap_dragged(self, value)
        elif change == QGraphicsItem.ItemPositionHasChanged:
            self.update_connected_wires()
        return super().itemChange(change, value)

    def update_connected_wires(self):
        """Update all wires connected to this gate"""
        for point in self.input_points + self.output_points:
            point.update_connected_wires()

    def get_tikz_code(self, gate_id):
        """Generate TikZ code for this gate.

        Placed by its output anchor and stretched to the size of the canvas shape, over the pin leads.
        """
        name = "buffer" if self.gate_type == "BUF" else self.gate_type.lower()
        if self.style == "IEC":
            shape = "IEC"
            fill = ""  # a fill would paint over the symbol
            size = f"minimum width={self.width / PX_PER_CM:.2f}cm, minimum height={self.height / PX_PER_CM:.2f}cm"
        else:
            fill = "fill=white, "  # hides the lead ends under the body
            shape = "CDH" if self.style == "CDH" and name in ("and", "nand") else "US"
            length_cm = (self.width / 2 + self.tip_x()) / PX_PER_CM - TIKZ_GATE_LENGTH_OFFSET_PT[name] / PT_PER_CM
            if name in ("not", "buffer"):
                length_cm /= TIKZ_TRIANGLE_SLOPE
            size = f"minimum width={length_cm:.2f}cm"
        rotation_spec = f", rotate={tikz_angle(self.angle)}" if self.angle else ""
        lines = [f"    \\draw {tikz_point(self.local_to_scene(a))} -- {tikz_point(self.local_to_scene(b))};"
                 for a, b in self.leads()]
        lines.append(f"    \\node[{name} gate {shape}, draw, {fill}logic gate inputs={'n' * self.num_inputs}, "
                     f"{size}, anchor=output{rotation_spec}] ({gate_id}) "
                     f"at {tikz_point(self.local_to_scene(QPointF(self.tip_x(), 0)))} {{}};")
        return "\n".join(lines)


class BlockItem(GateItem):
    """Rectangular digital block: flip-flops, multiplexers, decoders, adders."""

    def set_style(self, style):
        pass  # looks the same in every style

    def __init__(self, block_type, x, y):
        super().__init__(block_type, x, y, len(BLOCK_SPECS[block_type][0]))

    def side_pins(self, count, x):
        # two pins straddle the middle row, more are consecutive rows
        rows = [-1, 1] if count == 2 else range(-((count - 1) // 2), count // 2 + 1)
        return [QPointF(x, r * GRID) for r in rows]

    def pin_layout(self):
        left, right = BLOCK_SPECS[self.gate_type]
        return ([('input', p) for p in self.side_pins(len(left), -self.PIN_X)] +
                [('output', p) for p in self.side_pins(len(right), self.PIN_X)])

    def body_rect(self):
        ys = [p.y() for _, p in self.pin_layout()]
        return QRectF(-self.width / 2, min(ys) - GRID, self.width, max(ys) - min(ys) + 2 * GRID)

    def labeled_pins(self):
        """(pin position, body edge point, label, is_input) for every pin."""
        left, right = BLOCK_SPECS[self.gate_type]
        for (kind, p), label in zip(self.pin_layout(), left + right):
            edge_x = self.width / 2 * (-1 if kind == 'input' else 1)
            yield p, QPointF(edge_x, p.y()), label, kind == 'input'

    def clock_triangle(self, edge):
        return [QPointF(edge.x(), edge.y() - 6), QPointF(edge.x() + 8, edge.y()), QPointF(edge.x(), edge.y() + 6)]

    def draw_shape(self, painter):
        painter.drawRect(self.body_rect())
        painter.setFont(QFont("Arial", 8))
        r = self.body_rect()
        painter.drawText(QRectF(r.left(), r.top() + 1, r.width(), 14), Qt.AlignHCenter | Qt.AlignTop, self.gate_type)
        for p, edge, label, is_input in self.labeled_pins():
            painter.drawLine(p, edge)
            if label == "CLK":
                painter.drawPolyline(QPolygonF(self.clock_triangle(edge)))
            elif is_input:
                painter.drawText(QRectF(edge.x() + 4, p.y() - 8, self.width / 2 - 4, 16), Qt.AlignLeft | Qt.AlignVCenter, label)
            else:
                painter.drawText(QRectF(0, p.y() - 8, self.width / 2 - 4, 16), Qt.AlignRight | Qt.AlignVCenter, label)

    def get_tikz_code(self, block_id):
        rot = tikz_angle(self.angle)
        r = self.body_rect()
        lines = [f"    \\node[draw, minimum width={r.width() / PX_PER_CM:.2f}cm, "
                 f"minimum height={r.height() / PX_PER_CM:.2f}cm, rotate={rot}] ({block_id}) "
                 f"at {tikz_point(self.local_to_scene(r.center()))} {{}};",
                 f"    \\node[font=\\scriptsize, anchor=north, rotate={rot}] at "
                 f"{tikz_point(self.local_to_scene(QPointF(r.center().x(), r.top())))} {{{self.gate_type}}};"]
        for p, edge, label, is_input in self.labeled_pins():
            lines.append(f"    \\draw {tikz_point(self.local_to_scene(p))} -- {tikz_point(self.local_to_scene(edge))};")
            if label == "CLK":
                lines.append("    \\draw " + " -- ".join(tikz_point(self.local_to_scene(q)) for q in self.clock_triangle(edge)) + ";")
            else:
                anchor, dx = ("west", 3) if is_input else ("east", -3)
                lines.append(f"    \\node[font=\\scriptsize, anchor={anchor}, rotate={rot}] at "
                             f"{tikz_point(self.local_to_scene(edge + QPointF(dx, 0)))} {{{tikz_label(label)}}};")
        return "\n".join(lines)


class TerminalItem(GateItem):
    """Labelled circuit input (one output pin) or output (one input pin). Double-click to rename."""

    def __init__(self, terminal_type, x, y, label):
        super().__init__(terminal_type, x, y, 0 if terminal_type == "INPUT" else 1)
        self.set_label(label)

    FONT = ("Arial", 9)

    def set_style(self, style):
        pass  # looks the same in every style

    def math(self):
        """Renderer if the label contains LaTeX math, else None"""
        return render(self.label, QFontInfo(QFont(*self.FONT)).pixelSize(), shade(1).name())

    def set_label(self, label):
        self.prepareGeometryChange()
        self.label = label
        math = self.math()
        text = math.viewBoxF() if math else QFontMetricsF(QFont(*self.FONT)).boundingRect(label)
        self.width, self.height = max(50, text.width() + 24), max(20, text.height())
        self.update()

    def size(self):
        return 50, 20

    def pin_layout(self):
        if self.gate_type == "INPUT":
            return [('output', QPointF(0, 0))]
        return [('input', QPointF(0, 0))]

    def body_rect(self):
        return QRectF(-self.width if self.gate_type == "INPUT" else 0, -self.height / 2, self.width, self.height)

    def lead(self):
        """Wire stub (from, to) and the label anchor point/alignment, in local coordinates."""
        if self.gate_type == "INPUT":
            return QPointF(-20, 0), QPointF(0, 0)
        return QPointF(0, 0), QPointF(20, 0)

    def draw_shape(self, painter):
        a, b = self.lead()
        painter.drawLine(a, b)
        is_input = self.gate_type == "INPUT"
        math = self.math()
        if math:
            size = math.viewBoxF().size()
            math.render(painter, QRectF(QPointF(-22 - size.width() if is_input else 22, -size.height() / 2), size))
            return
        painter.setFont(QFont(*self.FONT))
        room = QRectF(-self.width if is_input else 22, -10, self.width - 22, 20)
        painter.drawText(room, (Qt.AlignRight if is_input else Qt.AlignLeft) | Qt.AlignVCenter, self.label)

    def mouseDoubleClickEvent(self, event):
        text, ok = QInputDialog.getText(None, "Rename", "Label:", text=self.label)
        if ok:
            self.set_label(text)
            self.scene().views()[0].label_edited(text)

    def get_tikz_code(self, terminal_id):
        a, b = self.lead()
        rot = tikz_angle(self.angle)
        if self.gate_type == "INPUT":
            anchor, at = "east", a
        else:
            anchor, at = "west", b
        return (f"    \\draw {tikz_point(self.local_to_scene(a))} -- {tikz_point(self.local_to_scene(b))};\n"
                f"    \\node[anchor={anchor}, rotate={rot}] ({terminal_id}) at "
                f"{tikz_point(self.local_to_scene(at))} {{{escape_tex(self.label)}}};")


class CircuitPartItem(TerminalItem):
    """Two-pin circuit part with an optional value above it. Double-click to change the value."""

    digital = False

    def __init__(self, kind, x, y, label):
        if kind == "Ground":
            self.FACING = {'input': (0, -1)}
        super().__init__(kind, x, y, label)
    def set_style(self, style):
        self.prepareGeometryChange()  # width and height are those of the label, so they stay
        self.style = style
        self.update()

    def pin_layout(self):
        if self.gate_type == "Ground":
            return [('input', QPointF(0, 0))]
        return [('input', QPointF(-self.PIN_X, 0)), ('output', QPointF(self.PIN_X, 0))]

    def symbol(self):
        """Everything but the label; canvas and export both draw this."""
        path = QPainterPath()
        if self.gate_type == "Ground":
            path.lineTo(0, 15)
            for y, half in ((15, 14), (20, 9), (25, 4)):
                path.moveTo(-half, y)
                path.lineTo(half, y)
            return path
        iec = self.style == "IEC"
        edge = {"Resistor": 25, "Capacitor": 4, "Inductor": 24, "Diode": 10}.get(self.gate_type, 20)
        through = iec and self.gate_type == "VoltageSource"  # the IEC symbol is a circle on the wire
        for x in (-edge, edge):
            path.moveTo(math.copysign(self.PIN_X, x), 0)
            path.lineTo(0 if through else x, 0)
        if self.gate_type == "Resistor" and iec:
            path.addRect(-25, -9, 50, 18)
        elif self.gate_type == "Resistor":
            path.moveTo(-25, 0)
            for n in range(6):
                path.lineTo(-25 + 25 / 6 * (2 * n + 1), 9 if n % 2 else -9)
            path.lineTo(25, 0)
        elif self.gate_type == "Capacitor":
            for x in (-edge, edge):
                path.moveTo(x, -15)
                path.lineTo(x, 15)
        elif self.gate_type == "Diode":
            path.addPolygon(polyline([(-10, -11), (-10, 11), (10, 0), (-10, -11)]))
            path.moveTo(10, -11)
            path.lineTo(10, 11)
        elif self.gate_type == "Inductor":
            path.moveTo(-24, 0)
            for n in range(4):
                path.arcTo(QRectF(-24 + 12 * n, -6, 12, 12), 180, -180)
        else:
            path.addEllipse(QPointF(0, 0), edge, edge)
            if self.gate_type == "VoltageSource" and not iec:
                lines = [(-14, 0, -6, 0), (6, 0, 14, 0), (10, -4, 10, 4)]  # minus, plus
            elif self.gate_type == "CurrentSource":
                lines = [(0, -20, 0, 20)] if iec else [(-12, 0, 12, 0), (6, -5, 12, 0), (6, 5, 12, 0)]
            else:
                lines = []
            for x1, y1, x2, y2 in lines:
                path.moveTo(x1, y1)
                path.lineTo(x2, y2)
        return path

    def body_rect(self):
        return self.symbol().boundingRect()

    def label_rect(self):
        body = self.body_rect()
        y = body.bottom() + 2 if self.gate_type == "Ground" else body.top() - self.height - 2
        return QRectF(-self.width / 2, y, self.width, self.height)

    def boundingRect(self):
        return super().boundingRect() | self.get_rotation_transform().mapRect(self.label_rect())

    def draw_shape(self, painter):
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self.symbol())
        room = self.label_rect()
        math_label = self.math()
        if math_label:
            size = math_label.viewBoxF().size()
            math_label.render(painter, QRectF(room.center() - QPointF(size.width(), size.height()) / 2, size))
        else:
            painter.setFont(QFont(*self.FONT))
            painter.drawText(room, Qt.AlignCenter, self.label)

    def get_tikz_code(self, part_id):
        path, strokes = self.symbol(), []
        points = [tikz_point(self.local_to_scene(QPointF(path.elementAt(n)))) for n in range(path.elementCount())]
        for n, point in enumerate(points):
            kind = path.elementAt(n).type
            if kind == QPainterPath.MoveToElement:
                strokes.append(point)
            elif kind == QPainterPath.LineToElement:
                strokes[-1] += f" -- {point}"
            elif kind == QPainterPath.CurveToElement:
                strokes[-1] += f" .. controls {point} and {points[n + 1]} .. {points[n + 2]}"
        lines = [f"    % {part_id}"] + [f"    \\draw {stroke};" for stroke in strokes]
        if self.label:
            body = self.body_rect()
            anchor, y = ("north", body.bottom()) if self.gate_type == "Ground" else ("south", body.top())
            lines.append(f"    \\node[anchor={anchor}, rotate={tikz_angle(self.angle)}] at "
                         f"{tikz_point(self.local_to_scene(QPointF(0, y)))} {{{escape_tex(self.label)}}};")
        return "\n".join(lines)


class TextItem(QGraphicsTextItem):
    """Free text label, $math$ included. Double-click to edit the source; exported as a TikZ node."""

    MARGIN = 4

    def __init__(self, text, pos):
        super().__init__(text)
        self.setDefaultTextColor(shade(1))
        self.setPos(pos)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

    def is_editing(self):
        return bool(self.textInteractionFlags() & Qt.TextEditorInteraction)

    def math(self):
        """Renderer if the label is to be shown as LaTeX math, else None"""
        if self.is_editing():
            return None
        return render(self.toPlainText(), QFontInfo(self.font()).pixelSize(), shade(1).name())

    def boundingRect(self):
        math = self.math()
        if not math:
            return super().boundingRect()
        size = math.viewBoxF().size()
        return QRectF(0, 0, size.width() + 2 * self.MARGIN, size.height() + 2 * self.MARGIN)

    def shape(self):
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def paint(self, painter, option, widget):
        math = self.math()
        if not math:
            super().paint(painter, option, widget)
            return
        m = self.MARGIN
        math.render(painter, self.boundingRect().adjusted(m, m, -m, -m))
        if self.isSelected():
            painter.setPen(QPen(QColor(255, 0, 0), 1, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.boundingRect().adjusted(1, 1, -1, -1))

    def start_editing(self):
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus()
        cursor = self.textCursor()
        cursor.select(cursor.Document)
        self.setTextCursor(cursor)

    def mouseDoubleClickEvent(self, event):
        self.start_editing()
        super().mouseDoubleClickEvent(event)

    def focusOutEvent(self, event):
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        super().focusOutEvent(event)
        if self.scene():
            self.scene().views()[0].label_edited(self.toPlainText())

    def get_tikz_code(self):
        text = escape_tex(self.toPlainText()).replace("\n", r" \\ ")
        return f"    \\node[align=center] at {tikz_point(self.mapToScene(self.boundingRect().center()))} {{{text}}};"


class WireItem(QGraphicsItem):
    """Right-angle wire between two points; finds its own route whenever an end moves"""

    def __init__(self, start_point, end_point, points=None):
        super().__init__()
        self.start_connection = start_point
        self.end_connection = end_point
        self.cached_points = points and [tuple(p) for p in points]
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

        # Wire appearance
        self.wire_width = 2
        self.selected_width = 3

        # Register with connection points
        start_point.add_wire(self)
        end_point.add_wire(self)

    @property
    def points(self):
        """Corner points in scene coordinates, routed on first use after a change."""
        if self.cached_points is None:
            if not self.scene():
                return [xy(self.start_connection.get_scene_pos()), xy(self.end_connection.get_scene_pos())]
            self.cached_points = self.scene().views()[0].find_route(self.start_connection, self.end_connection, self)
        return self.cached_points

    def set_points(self, points):
        self.prepareGeometryChange()
        self.cached_points = points
        self.update()

    def update_position(self):
        """Forget the route; it is found again when next needed"""
        if self.cached_points is not None:
            self.set_points(None)

    def boundingRect(self):
        padding = 5
        return polyline(self.points).boundingRect().adjusted(-padding, -padding, padding, padding)

    def paint(self, painter, option, widget):
        # Set pen based on selection state
        width = self.selected_width if self.isSelected() else self.wire_width
        painter.setPen(QPen(QColor(255, 0, 0) if self.isSelected() else shade(1), width))
        painter.drawPolyline(polyline(self.points))

    def shape(self):
        """Define the shape for better mouse interaction"""
        stroker = QPainterPathStroker()
        stroker.setWidth(max(10, self.wire_width + 5)) # Make selection area a bit wider than the wire
        path = QPainterPath()
        path.addPolygon(polyline(self.points))
        return stroker.createStroke(path)

    def get_tikz_code(self):
        """Generate TikZ code for this wire (exact canvas coordinates)"""
        return "    \\draw " + " -- ".join(tikz_point(QPointF(*p)) for p in self.points) + ";"


class PreviewWire(QGraphicsItem):
    """Dashed wire shown while connecting, along the route the real one will take"""

    def __init__(self, start_pos):
        super().__init__()
        self.end = None  # the pin or position the route was made for
        self.points = [xy(start_pos)]
        self.setZValue(-1)  # Draw behind other items

    def set_route(self, end, points):
        self.prepareGeometryChange()
        self.end = end
        self.points = points
        self.update()

    def boundingRect(self):
        return polyline(self.points).boundingRect().adjusted(-2, -2, 2, 2)

    def paint(self, painter, option, widget):
        painter.setPen(QPen(shade(0.6), 2, Qt.DashLine))
        painter.drawPolyline(polyline(self.points))


class CanvasWithRulers(QWidget):
    """Widget that combines canvas with rulers"""

    def __init__(self, circuit_canvas):
        super().__init__()
        self.canvas = circuit_canvas
        # Add scene property to satisfy RulerManager requirements
        self.scene = circuit_canvas.scene
        self.setup_ui()

    def setup_ui(self):
        """Set up the UI with rulers and canvas"""
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Get rulers from the canvas's ruler manager
        h_ruler, v_ruler = self.canvas.ruler_manager.get_rulers()

        # Create corner widget (top-left corner)
        self.corner = corner = QFrame()
        corner.setFixedSize(25, 25)

        # Add widgets to grid layout
        layout.addWidget(corner, 0, 0)          # Top-left corner
        layout.addWidget(h_ruler, 0, 1)         # Horizontal ruler (top)
        layout.addWidget(v_ruler, 1, 0)         # Vertical ruler (left)
        layout.addWidget(self.canvas, 1, 1)     # Canvas (main area)

        # Make sure the canvas takes up remaining space
        layout.setRowStretch(1, 1)
        layout.setColumnStretch(1, 1)

        # Connect ruler updates to canvas view changes
        self.canvas.ruler_manager.rulers_toggled.connect(self.on_rulers_toggled)

    def on_rulers_toggled(self, visible):
        self.corner.setVisible(visible)

class ToolPanel(QWidget):
    """Tool panel with gate selection and properties, now using QToolBox."""

    tool_selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setup_ui()

    def setup_ui(self):
        # Main layout for the ToolPanel
        main_layout = QVBoxLayout(self)

        # Create the QToolBox
        self.tool_box = QToolBox()
        main_layout.addWidget(self.tool_box)

        gates_page = QWidget()
        gates_layout = QVBoxLayout(gates_page)

        for gate in GATE_TYPES:
            btn = QPushButton(gate)
            btn.setToolTip(gate + shortcut_hint(gate))
            btn.clicked.connect(lambda checked, g=gate: self.tool_selected.emit(g))
            gates_layout.addWidget(btn)

        gates_layout.addStretch()
        self.tool_box.addItem(gates_page, "Logic Gates")

        digital_page = QWidget()
        digital_layout = QVBoxLayout(digital_page)
        for component in TERMINAL_TYPES + list(BLOCK_SPECS):
            btn = QPushButton(component)
            btn.setToolTip(component + shortcut_hint(component))
            btn.clicked.connect(lambda checked, c=component: self.tool_selected.emit(c))
            digital_layout.addWidget(btn)
        digital_layout.addStretch()
        self.tool_box.addItem(digital_page, "Digital Parts")

        circuits_page = QWidget()
        circuits_layout = QVBoxLayout(circuits_page)

        for component in CIRCUIT_TYPES:
            btn = QPushButton(component)
            btn.setToolTip(component + ". Type its value below first, or double-click the part later")
            btn.clicked.connect(lambda checked, c=component: self.tool_selected.emit(c))
            circuits_layout.addWidget(btn)

        circuits_layout.addStretch()
        self.tool_box.addItem(circuits_page, "Circuit Parts")

        props_group = QGroupBox("Properties")
        props_layout = QFormLayout()

        self.inputs_combo = QComboBox()
        self.inputs_combo.addItems(["2", "3", "4", "5"])
        props_layout.addRow("Inputs:", self.inputs_combo)

        self.style_combo = QComboBox()
        for style, title in GATE_STYLES.items():
            self.style_combo.addItem(title, style)
        self.style_combo.setToolTip("Symbols for the whole circuit. CDH is the US set with a pointed AND/NAND.")
        props_layout.addRow("Style:", self.style_combo)

        self.value_edit = QLineEdit()
        props_layout.addRow("Value:", self.value_edit)


        props_group.setLayout(props_layout)
        main_layout.addWidget(props_group)

        main_layout.addStretch()
        # self.setLayout(main_layout)



class CodeViewer(QWidget):
    """Panel to view and edit generated TikZ code"""

    def __init__(self):
        super().__init__()
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout()

        # Label
        label = QLabel("Generated TikZ Code:")
        layout.addWidget(label)

        # Text editor
        self.text_edit = QTextEdit()
        self.text_edit.setFont(QFont("Courier", 10))
        layout.addWidget(self.text_edit)

        # Buttons
        btn_layout = QHBoxLayout()

        update_btn = QPushButton("Update Code")
        update_btn.clicked.connect(lambda: self.update_code_requested())  # looked up late: the main window replaces it
        btn_layout.addWidget(update_btn)

        copy_btn = QPushButton("Copy")
        copy_btn.clicked.connect(self.copy_to_clipboard)
        btn_layout.addWidget(copy_btn)

        export_pdf_btn = QPushButton("Export PDF")
        export_pdf_btn.clicked.connect(lambda: self.export_pdf_requested())
        btn_layout.addWidget(export_pdf_btn)

        layout.addLayout(btn_layout)
        self.setLayout(layout)

    def update_code_requested(self):
        """Signal to update the code from the canvas"""
        pass  # Will be connected to main window

    def export_pdf_requested(self):
        """Signal to export PDF from the canvas"""
        pass  # Will be connected to main window

    def copy_to_clipboard(self):
        """Copy code to clipboard"""
        QApplication.clipboard().setText(self.text_edit.toPlainText())

    def set_code(self, code):
        """Set the displayed code"""
        self.text_edit.setText(code)


class LaTeXCircuitDesigner(QMainWindow):
    """Main application window"""

    FILE_FILTER = f"Circuits (*{circuit_file.SUFFIX});;All Files (*)"

    def __init__(self):
        super().__init__()
        dark = theme.start_dark()
        theme.apply(dark)
        self.shown_code = None
        self.path = None  # file of the open circuit
        self.main_toolbar = HorizontalActionsToolbar(self)
        self.setup_ui()
        self.setup_menu()
        self.setup_connections()
        self.set_file(None)
        self.main_toolbar.dark_action.setChecked(dark)

    def set_dark(self, dark):
        theme.apply(dark)
        theme.settings().setValue("dark", dark)

    def setup_ui(self):
        self.setGeometry(100, 100, 1200, 800)

        self.addToolBar(self.main_toolbar)

        # Central widget with splitter
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout()
        splitter = QSplitter(Qt.Horizontal)

        # Tool panel
        self.tool_panel = ToolPanel()
        self.tool_panel.setMaximumWidth(200)
        splitter.addWidget(self.tool_panel)

        # Canvas
        self.canvas = CircuitCanvas()
        self.canvas_with_rulers = CanvasWithRulers(self.canvas)
        splitter.addWidget(self.canvas_with_rulers)

        # Code viewer
        self.code_viewer = CodeViewer()
        self.code_viewer.setMaximumWidth(350)
        splitter.addWidget(self.code_viewer)

        # Set splitter proportions
        splitter.setSizes([200, 650, 350])

        main_layout.addWidget(splitter)
        central_widget.setLayout(main_layout)

        # Auto-update code periodically
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.update_code)
        self.update_timer.start(1000)

    def setup_menu(self):
            menubar = self.menuBar()

            file_menu = menubar.addMenu('File')
            file_menu.addAction(self.main_toolbar.new_action)
            file_menu.addAction(self.main_toolbar.open_action)
            file_menu.addAction(self.main_toolbar.save_action)
            file_menu.addAction(self.main_toolbar.save_as_action)
            file_menu.addSeparator()
            file_menu.addAction(self.main_toolbar.export_tikz_action)
            file_menu.addAction(self.main_toolbar.export_pdf_action)
            file_menu.addAction(self.main_toolbar.export_tex_action)

            edit_menu = menubar.addMenu('Edit')
            edit_menu.addAction(self.main_toolbar.undo_action)
            edit_menu.addAction(self.main_toolbar.redo_action)
            edit_menu.addSeparator()
            edit_menu.addAction(self.main_toolbar.select_all_action)
            edit_menu.addAction(self.main_toolbar.duplicate_action)
            edit_menu.addAction(self.main_toolbar.delete_action)
            if hasattr(self.main_toolbar, 'rotate_action'): # Add rotate action to menu
                edit_menu.addAction(self.main_toolbar.rotate_action)


    def setup_connections(self):
        """Setup signal connections"""
        self.tool_panel.tool_selected.connect(self.canvas.set_tool)
        self.canvas.tool_panel = self.tool_panel
        self.canvas.message.connect(self.statusBar().showMessage)
        self.canvas.tool_changed.connect(self.main_toolbar.show_tool)
        combo = self.tool_panel.style_combo
        self.canvas.style_changed.connect(lambda style: combo.setCurrentIndex(combo.findData(style)))
        combo.activated.connect(lambda: self.choose_gate_style(combo.currentData()))
        saved = theme.settings().value("gate_style", "US")
        self.canvas.set_gate_style(saved if saved in GATE_STYLES else "US")
        self.canvas.history = [self.canvas.get_state()]  # the starting style is not an undo step
        self.canvas.history_index = 0
        self.canvas.set_tool("select")
        self.code_viewer.export_pdf_requested = self.export_pdf
        self.code_viewer.update_code_requested = lambda: self.code_viewer.set_code(self.canvas.get_all_tikz_code())
        # Connect the new rotate action if it exists on the toolbar
        if hasattr(self.main_toolbar, 'rotate_action'):
            self.main_toolbar.rotate_action.triggered.connect(self.rotate_selected_gate)

    def choose_gate_style(self, style):
        self.canvas.set_gate_style(style)
        theme.settings().setValue("gate_style", style)
        self.update_code()

    def rotate_selected_gate(self):
        self.canvas.rotate_selected()

    def new_circuit(self):
        """Create a new circuit (can be undone)"""
        if not self.confirm_discard():
            return
        self.canvas.cancel_connection()
        self.canvas.commit()
        self.canvas.load_state({"style": self.canvas.gate_style, "guides": {"horizontal": [], "vertical": []}, "parts": [], "dots": [], "texts": [], "wires": []})
        self.canvas.commit()
        self.set_file(None)
        self.update_code()

    def open_circuit(self):
        """Open a circuit file"""
        if not self.confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open Circuit", "", self.FILE_FILTER)
        if not path:
            return
        before = self.canvas.get_state()
        try:
            state = circuit_file.load(path, COMPONENT_TYPES, GATE_TYPES, GATE_STYLES)
            try:
                self.canvas.load_state(state)
            except IndexError:  # a wire to a pin or dot that isn't there
                self.canvas.load_state(before)
                raise ValueError("This circuit file is damaged.")
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "Error", f"Could not open {path}\n\n{e}")
            return
        self.canvas.history = [self.canvas.get_state()]
        self.canvas.history_index = 0
        self.set_file(path)
        self.update_code()

    def save_circuit(self):
        """Save to the open file, or ask for one. Returns whether it was saved."""
        return self.write_circuit(self.path) if self.path else self.save_circuit_as()

    def save_circuit_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Circuit", self.path or "untitled" + circuit_file.SUFFIX, self.FILE_FILTER)
        return bool(path) and self.write_circuit(path)

    def write_circuit(self, path):
        self.canvas.cancel_connection()
        self.canvas.commit()
        try:
            circuit_file.save(path, self.canvas.get_state())
        except OSError as e:
            QMessageBox.critical(self, "Error", f"Could not save {path}\n\n{e}")
            return False
        self.set_file(path)
        self.statusBar().showMessage(f"Saved {path}")
        return True

    def set_file(self, path):
        """The circuit on the canvas is now exactly what is in `path` (None: a new, empty one)."""
        self.path = path
        self.saved_state = self.canvas.get_state()
        self.setWindowTitle(f"{os.path.basename(path) if path else 'Untitled'}[*] - LaTeX Circuit Designer")
        self.setWindowModified(False)

    def is_modified(self):
        state = self.canvas.get_state()
        empty = not any(state[key] for key in ("parts", "dots", "texts", "wires"))
        return state != self.saved_state and not (empty and not self.path)

    def confirm_discard(self):
        """Offer to save unsaved changes. Returns False if the user wants to stay."""
        if not self.is_modified():
            return True
        answer = QMessageBox.question(self, "Unsaved changes", "Save the changes to this circuit first?",
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return self.save_circuit() if answer == QMessageBox.Save else answer == QMessageBox.Discard

    def closeEvent(self, event):
        event.setAccepted(self.confirm_discard())

    def export_tikz(self):
        """Export TikZ code to file"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export TikZ Code", "", "LaTeX Files (*.tex);;All Files (*)"
        )
        if filename:
            try:
                code = self.canvas.get_all_tikz_code()
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(code)
                QMessageBox.information(self, "Success", f"TikZ code exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export: {str(e)}")

    def export_pdf(self):
        """Export circuit as PDF"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", "", "PDF Files (*.pdf);;All Files (*)"
        )
        if filename:
            try:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    compile_pdf(self.canvas.generate_complete_document().dumps(), filename)
                finally:
                    QApplication.restoreOverrideCursor()
                QMessageBox.information(self, "Success", f"PDF exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export PDF: {str(e)}")

    def export_complete_document(self):
        """Export complete LaTeX document"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Complete Document", "", "LaTeX Files (*.tex);;All Files (*)"
        )
        if filename:
            try:
                doc = self.canvas.generate_complete_document()
                doc.generate_tex(os.path.splitext(filename)[0])
                QMessageBox.information(self, "Success", f"Complete document exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export document: {str(e)}")

    def delete_selected(self):
        focus = self.canvas.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            return  # the key belongs to the text being edited
        self.canvas.delete_selected()
        self.update_code()

    def update_code(self):
        self.setWindowModified(self.is_modified())
        code = self.canvas.get_all_tikz_code()
        if code != self.shown_code:  # leave edits, selection and scrolling alone until the circuit changes
            self.shown_code = code
            self.code_viewer.set_code(code)


def main():
    app = QApplication(sys.argv)

    window = LaTeXCircuitDesigner()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()