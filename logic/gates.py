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
from PyQt5.QtCore import Qt, QRect, QRectF, QPointF, pyqtSignal, QTimer, QLineF
from PyQt5.QtGui import QPen, QBrush, QColor, QFont, QPainter, QPixmap, QPolygonF, QPainterPath, QPainterPathStroker, QTransform
from pylatex import Document, Command, NoEscape


from rulers import RulerManager
from toolbar.app_toolbar import HorizontalActionsToolbar

PX_PER_CM = 50  # scene pixels per TikZ centimetre
PT_PER_CM = 28.4528

GATE_TYPES = ["AND", "OR", "NOT", "NAND", "NOR", "XOR", "XNOR", "BUF"]
TERMINAL_TYPES = ["INPUT", "OUTPUT"]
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
COMPONENT_TYPES = GATE_TYPES + TERMINAL_TYPES + list(BLOCK_SPECS)

GRID = 25  # pins sit on multiples of this around a part's origin, so snapped parts always line up

# TikZ "X gate US" input-to-output length = minimum width + this offset (pt), measured with pdflatex.
TIKZ_GATE_LENGTH_OFFSET_PT = {"and": 0.4, "or": -4.16, "xor": 2.22, "nand": 4.6,
                              "nor": 0.01, "xnor": 6.39, "not": -1.79, "buffer": -5.49}


def tikz_point(p):
    """Scene point -> TikZ coordinate (cm, y axis up)."""
    return f"({p.x() / PX_PER_CM + 0.0:.2f}, {-p.y() / PX_PER_CM + 0.0:.2f})"  # + 0.0 avoids "-0.00"


def tikz_angle(angle):
    """Qt rotates clockwise (y down), TikZ counter-clockwise."""
    return (-angle) % 360


def tikz_label(label):
    return r"$\overline{Q}$" if label == "Q'" else label


def make_component(component_type, x, y, inputs=2, label=""):
    """Create the canvas item for a tool-panel component name."""
    if component_type in TERMINAL_TYPES:
        return TerminalItem(component_type, x, y, label)
    if component_type in BLOCK_SPECS:
        return BlockItem(component_type, x, y)
    return GateItem(component_type, x, y, 1 if component_type in ("NOT", "BUF") else inputs)


class CircuitCanvas(QGraphicsView):
    """Enhanced canvas with better connection handling"""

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
        self.tool_panel = None  # set by the main window; supplies input count / label for new parts

        # Set scene size
        self.scene.setSceneRect(-500, -500, 1000, 1000)

        # Enable mouse tracking for preview wire
        self.setMouseTracking(True)

        self.grid_size = GRID
        self.snap_to_grid_enabled = True  # Renamed to avoid conflict
        self.show_grid = True

        self.ruler_manager = RulerManager(self)
        self.rulers_enabled = True

    def drawBackground(self, painter, rect):
        """Draw grid background"""
        if self.show_grid:
            painter.setPen(QPen(QColor(200, 200, 200), 0.5))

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

    def snap_position_to_grid(self, pos):
        # First snap to grid if enabled
        if self.snap_to_grid_enabled:
            x = round(pos.x() / self.grid_size) * self.grid_size
            y = round(pos.y() / self.grid_size) * self.grid_size
            pos = QPointF(x, y)

        # Then snap to guides if enabled and ruler_manager exists
        if hasattr(self, 'ruler_manager') and self.ruler_manager:
            pos = self.ruler_manager.get_snap_position(pos)

        return pos

    def set_tool(self, tool):
        """Set the current drawing tool"""
        self.current_tool = tool
        self.cancel_connection()
        if tool == "select":
            self.setDragMode(QGraphicsView.RubberBandDrag)
        else:
            self.setDragMode(QGraphicsView.NoDrag)

    def cancel_connection(self):
        """Cancel current connection operation"""
        if self.preview_wire:
            self.scene.removeItem(self.preview_wire)
            self.preview_wire = None
        self.connecting = False
        self.start_connection_point = None

    def item_near(self, view_pos, types):
        """Topmost item of the given types within a few pixels of view_pos (pins are tiny)."""
        r = 5
        for item in self.items(QRect(view_pos.x() - r, view_pos.y() - r, 2 * r + 1, 2 * r + 1)):
            if isinstance(item, types):
                return item
        return None

    def wire_target(self, scene_pos):
        """Where the wire being drawn ends for this mouse position.

        Shift: orthogonal from the start point. Shift+Ctrl: also snap the free axis to the grid.
        The locked axis is never snapped, so the wire stays straight even from off-grid pins.
        """
        modifiers = QApplication.keyboardModifiers()
        if not (modifiers & Qt.ShiftModifier):
            return scene_pos
        start = self.start_connection_point.get_scene_pos()
        snapped = self.snap_position_to_grid(scene_pos) if modifiers & Qt.ControlModifier else scene_pos
        if abs(scene_pos.x() - start.x()) > abs(scene_pos.y() - start.y()):
            return QPointF(snapped.x(), start.y())
        return QPointF(start.x(), snapped.y())

    def split_wire(self, wire, scene_pos):
        """Insert a junction into `wire` at its point closest to scene_pos and return it."""
        a = wire.start_connection.get_scene_pos()
        b = wire.end_connection.get_scene_pos()
        d = b - a
        length_sq = d.x() ** 2 + d.y() ** 2
        t = 0.0 if length_sq == 0 else QPointF.dotProduct(scene_pos - a, d) / length_sq
        p = QLineF(a, b).pointAt(max(0.0, min(1.0, t)))

        junction = JunctionPoint(p.x(), p.y())
        self.scene.addItem(junction)
        end = wire.end_connection
        wire.prepareGeometryChange()
        end.remove_wire(wire)
        wire.end_connection = junction
        junction.add_wire(wire)
        self.scene.addItem(WireItem(junction, end))
        return junction

    def mousePressEvent(self, event):
        if self.current_tool == "select":
            super().mousePressEvent(event)
        elif self.current_tool == "wire":
            if event.button() == Qt.RightButton:
                self.cancel_connection()
            elif event.button() == Qt.LeftButton:
                self.handle_wire_click(event.pos())
        elif self.current_tool == "text":
            if event.button() == Qt.LeftButton:
                if isinstance(self.itemAt(event.pos()), TextItem):
                    super().mousePressEvent(event)
                    return
                text = TextItem("Text", self.mapToScene(event.pos()))
                self.scene.addItem(text)
                text.start_editing()
        elif self.current_tool in COMPONENT_TYPES:
            if event.button() == Qt.LeftButton:
                snapped_pos = self.snap_position_to_grid(self.mapToScene(event.pos()))
                inputs, label = 2, ""
                if self.tool_panel:
                    inputs = int(self.tool_panel.inputs_combo.currentText())
                    label = self.tool_panel.value_edit.text().strip()
                if self.current_tool in TERMINAL_TYPES and not label:
                    label = self.next_terminal_label(self.current_tool)
                self.scene.addItem(make_component(self.current_tool, snapped_pos.x(), snapped_pos.y(), inputs, label))

    def next_terminal_label(self, terminal_type):
        count = sum(isinstance(i, TerminalItem) and i.gate_type == terminal_type for i in self.scene.items())
        if terminal_type == "INPUT":
            return chr(ord("A") + count) if count < 26 else f"X{count}"
        return "F" if count == 0 else f"F{count}"

    def handle_wire_click(self, view_pos):
        scene_pos = self.mapToScene(view_pos)
        point = self.item_near(view_pos, (ConnectionPoint, JunctionPoint))
        wire = None if point else self.item_near(view_pos, WireItem)

        if not self.connecting:
            if wire:  # start a branch from the middle of an existing wire
                point = self.split_wire(wire, scene_pos)
            if point and self.can_start_from(point):
                self.start_connection_point = point
                self.connecting = True
                self.preview_wire = PreviewWire(point, point.get_scene_pos())
                self.scene.addItem(self.preview_wire)
            return

        target = self.wire_target(scene_pos)
        start = self.start_connection_point
        if wire and start not in (wire.start_connection, wire.end_connection):
            point = self.split_wire(wire, target)  # T-junction onto an existing wire

        if point:
            if point is not start and self.is_valid_connection(start, point):
                self.scene.addItem(WireItem(start, point))
            self.cancel_connection()
            return

        # Empty space: drop a bend junction and keep drawing from it
        junction = JunctionPoint(target.x(), target.y())
        self.scene.addItem(junction)
        self.scene.addItem(WireItem(start, junction))
        self.start_connection_point = junction
        self.preview_wire.prepareGeometryChange()
        self.preview_wire.start_point = junction
        self.preview_wire.update_end_pos(target)

    def can_start_from(self, point):
        return not (isinstance(point, ConnectionPoint) and point.point_type == 'input' and point.connected_wires)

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
        if 0.2 <= self.transform().m11() * factor <= 5:
            self.scale(factor, factor)
            self.ruler_manager.update_rulers()

    def reset_zoom(self):
        self.resetTransform()
        self.ruler_manager.update_rulers()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.ruler_manager.update_rulers()

    def mouseMoveEvent(self, event):
        if self.connecting and self.preview_wire:
            self.preview_wire.update_end_pos(self.wire_target(self.mapToScene(event.pos())))
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        """Handle key presses"""
        focus = self.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            super().keyPressEvent(event)  # typing into a text label
            return

        ctrl = event.modifiers() & Qt.ControlModifier
        if event.key() == Qt.Key_Escape:
            self.cancel_connection()
        elif ctrl and event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(1.25)
        elif ctrl and event.key() == Qt.Key_Minus:
            self.zoom(0.8)
        elif ctrl and event.key() == Qt.Key_0:
            self.reset_zoom()
        elif event.key() == Qt.Key_G:
            self.toggle_grid_display()
        elif event.key() == Qt.Key_R and not ctrl:
            self.toggle_rulers()
        super().keyPressEvent(event)

    def net_outputs(self, point):
        """Output pins electrically connected to point through wires and junctions."""
        seen, stack, outputs = {point}, [point], set()
        while stack:
            p = stack.pop()
            if isinstance(p, ConnectionPoint) and p.point_type == 'output':
                outputs.add(p)
            for wire in p.connected_wires:
                for q in (wire.start_connection, wire.end_connection):
                    if q is not None and q not in seen:
                        seen.add(q)
                        stack.append(q)
        return outputs

    def is_valid_connection(self, point1, point2):
        """Enhanced connection validation"""
        if point1 == point2:
            return False

        # An input pin takes exactly one wire, whether it comes from a pin or a junction
        for p in (point1, point2):
            if isinstance(p, ConnectionPoint) and p.point_type == 'input' and p.connected_wires:
                return False

        if isinstance(point1, ConnectionPoint) and isinstance(point2, ConnectionPoint):
            if point1.point_type == point2.point_type or point1.parent_gate == point2.parent_gate:
                return False

        if any(point2 in (w.start_connection, w.end_connection) for w in point1.connected_wires):
            return False  # already wired directly

        # Never short two outputs together, even through junctions
        return len(self.net_outputs(point1) | self.net_outputs(point2)) <= 1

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
        wires = [i for i in items if isinstance(i, WireItem) and i.start_connection and i.end_connection]
        # Bends need no dot; a dot marks a real connection of 3+ wires (T-junction)
        dots = [i for i in items if isinstance(i, JunctionPoint) and len(i.connected_wires) >= 3]
        texts = [i for i in items if isinstance(i, TextItem)]

        lines = ["\\begin{tikzpicture}[line cap=round, line join=round]"]
        if components:
            lines.append("    % Components")
            ids = self.component_ids(components)
            lines += [comp.get_tikz_code(ids[comp]) for comp in components]
        if dots:
            lines += ["    ", "    % Junctions"]
            lines += [dot.get_tikz_code() for dot in dots]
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
        tikz_code.append("\\usetikzlibrary{positioning, shapes.gates.logic.US, calc}")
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
        doc.packages.append(Command('usetikzlibrary', 'positioning, shapes.gates.logic.US, calc'))
        doc.packages.append(Command('usepackage', 'amsmath'))
        doc.append(NoEscape("\n".join(self.get_tikz_lines())))
        return doc

class JunctionPoint(QGraphicsEllipseItem):
    """Junction point for splitting connections"""

    def __init__(self, x, y):
        super().__init__(-4, -4, 8, 8)  # Slightly larger than connection points
        self.setPos(x, y)

        # Style - filled black circle
        self.setPen(QPen(QColor(0, 0, 0), 2))
        self.setBrush(QBrush(QColor(0, 0, 0)))

        # Make it movable and selectable
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)

        # Connected wires
        self.connected_wires = []

    def hoverEnterEvent(self, event):
        self.setBrush(QBrush(QColor(100, 100, 100)))
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self.setBrush(QBrush(QColor(0, 0, 0)))
        super().hoverLeaveEvent(event)

    def get_scene_pos(self):
        """Get the absolute scene position of this junction point"""
        return self.mapToScene(QPointF(0, 0))

    def add_wire(self, wire):
        """Add a wire connected to this point"""
        self.connected_wires.append(wire)

    def remove_wire(self, wire):
        """Remove a wire from this point"""
        if wire in self.connected_wires:
            self.connected_wires.remove(wire)

    def itemChange(self, change, value):
        """Handle item changes (like position changes)"""
        # Before the move: let wires invalidate their old area. After: redraw at the new one.
        if change in (QGraphicsItem.ItemPositionChange, QGraphicsItem.ItemPositionHasChanged):
            self.update_connected_wires()
        return super().itemChange(change, value)

    def update_connected_wires(self):
        """Update all wires connected to this junction"""
        for wire in self.connected_wires:
            wire.update_position()

    def get_tikz_code(self):
        """TikZ connection dot for this junction"""
        return f"    \\fill {tikz_point(self.get_scene_pos())} circle (1.5pt);"


class ConnectionPoint(QGraphicsEllipseItem):
    """Visual connection point for gate inputs/outputs"""

    def __init__(self, parent_gate, point_type, index, x, y):
        super().__init__(-3, -3, 6, 6)  # Small circle
        self.parent_gate = parent_gate
        self.point_type = point_type  # 'input' or 'output'
        self.index = index
        self.setPos(x, y)
        self.setParentItem(parent_gate)

        # Style
        self.setPen(QPen(QColor(100, 100, 100), 1))
        self.setBrush(QBrush(QColor(200, 200, 200)))

        # Make it hoverable
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, False)

        # Connected wires
        self.connected_wires = []

    def hoverEnterEvent(self, event):
        self.setBrush(QBrush(QColor(100, 255, 100)))
        self.setPen(QPen(QColor(0, 200, 0), 2))
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self.setBrush(QBrush(QColor(200, 200, 200)))
        self.setPen(QPen(QColor(100, 100, 100), 1))
        super().hoverLeaveEvent(event)

    def get_scene_pos(self):
        """Get the absolute scene position of this connection point"""
        return self.mapToScene(QPointF(0, 0))

    def add_wire(self, wire):
        """Add a wire connected to this point"""
        self.connected_wires.append(wire)

    def remove_wire(self, wire):
        """Remove a wire from this point"""
        if wire in self.connected_wires:
            self.connected_wires.remove(wire)


class GateItem(QGraphicsItem):
    """Custom graphics item for logic gates with proper shapes.

    The origin is the centre of the part; pins lie on grid multiples around it, in every rotation.
    """

    PIN_X = 2 * GRID  # distance of the pins from the centre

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
        return 80, 60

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
        return {"NAND": 45, "NOR": 45, "XNOR": 45, "NOT": 35}.get(self.gate_type, 40)

    def leads(self):
        """Lines joining the pins to the body, drawn underneath it."""
        back, half = -self.width / 2, self.height / 2
        if self.gate_type in ("XOR", "XNOR"):
            back, half = back - 6, half - 3  # corner of the extra arc
        for kind, p in self.pin_layout():
            if kind == 'output':
                yield QPointF(self.tip_x(), 0), p
            elif abs(p.y()) > half:
                yield p, QPointF(back, p.y())  # outer inputs of wide gates meet the extended back edge
                yield QPointF(back, p.y()), QPointF(back, half if p.y() > 0 else -half)
            else:
                yield p, QPointF(-10 if p.y() == 0 else -26, p.y())  # ends hidden under curved backs too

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

        pen = QPen(QColor(0, 0, 0), 2)
        if self.isSelected():
            pen.setColor(QColor(255, 0, 0)) # Highlight selected item
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor(255, 255, 255))) # Gate body color

        painter.save() # Save painter state
        painter.setTransform(self.get_rotation_transform(), True)
        self.draw_shape(painter)
        painter.restore() # Restore painter state (removes rotation for other items)

    def draw_shape(self, painter):
        for a, b in self.leads():
            painter.drawLine(a, b)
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
        triangle = QPolygonF([
            QPointF(0, -self.height/2 * 0.6), # Make triangle a bit smaller
            QPointF(0, self.height/2 * 0.6),
            QPointF(self.width - 10, 0) # Point of triangle before circle
        ])
        painter.drawPolygon(triangle)
        self.draw_negation_circle(painter, self.width - 10, 0) # Circle at output of triangle

    def draw_buffer_gate(self, painter):
        """Draw buffer shape (triangle, no circle)"""
        painter.drawPolygon(QPolygonF([
            QPointF(0, -self.height/2 * 0.6),
            QPointF(0, self.height/2 * 0.6),
            QPointF(self.width, 0)
        ]))

    def draw_negation_circle(self, painter, x, y):

        circle_radius = 5
        painter.drawEllipse(QPointF(x, y), circle_radius, circle_radius)

    def itemChange(self, change, value):
        """Handle item changes (like position changes)"""
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            # Auto-align: a single dragged part snaps to the grid and guides (group drags keep their shape)
            views = self.scene().views()
            if views and hasattr(views[0], 'snap_position_to_grid') and len(self.scene().selectedItems()) <= 1:
                value = views[0].snap_position_to_grid(value)
        if change in (QGraphicsItem.ItemPositionChange, QGraphicsItem.ItemPositionHasChanged):
            self.update_connected_wires()
        return super().itemChange(change, value)

    def update_connected_wires(self):
        """Update all wires connected to this gate"""
        for point in self.input_points + self.output_points:
            for wire in point.connected_wires:
                wire.update_position()

    def get_tikz_code(self, gate_id):
        """Generate TikZ code for this gate.

        Placed by its output anchor and stretched to the size of the canvas shape, over the pin leads.
        """
        name = "buffer" if self.gate_type == "BUF" else self.gate_type.lower()
        length_cm = (self.width / 2 + self.tip_x()) / PX_PER_CM - TIKZ_GATE_LENGTH_OFFSET_PT[name] / PT_PER_CM
        rotation_spec = f", rotate={tikz_angle(self.angle)}" if self.angle else ""
        lines = [f"    \\draw {tikz_point(self.local_to_scene(a))} -- {tikz_point(self.local_to_scene(b))};"
                 for a, b in self.leads()]
        lines.append(f"    \\node[{name} gate US, draw, fill=white, logic gate inputs={'n' * self.num_inputs}, "
                     f"minimum width={length_cm:.2f}cm, anchor=output{rotation_spec}] ({gate_id}) "
                     f"at {tikz_point(self.local_to_scene(QPointF(self.tip_x(), 0)))} {{}};")
        return "\n".join(lines)


class BlockItem(GateItem):
    """Rectangular digital block: flip-flops, multiplexers, decoders, adders."""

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
        self.label = label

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
        painter.setFont(QFont("Arial", 9))
        if self.gate_type == "INPUT":
            painter.drawText(QRectF(-50, -10, 28, 20), Qt.AlignRight | Qt.AlignVCenter, self.label)
        else:
            painter.drawText(QRectF(22, -10, 28, 20), Qt.AlignLeft | Qt.AlignVCenter, self.label)

    def mouseDoubleClickEvent(self, event):
        text, ok = QInputDialog.getText(None, "Rename", "Label:", text=self.label)
        if ok:
            self.label = text
            self.update()

    def get_tikz_code(self, terminal_id):
        a, b = self.lead()
        rot = tikz_angle(self.angle)
        if self.gate_type == "INPUT":
            anchor, at = "east", a
        else:
            anchor, at = "west", b
        return (f"    \\draw {tikz_point(self.local_to_scene(a))} -- {tikz_point(self.local_to_scene(b))};\n"
                f"    \\node[anchor={anchor}, rotate={rot}] ({terminal_id}) at "
                f"{tikz_point(self.local_to_scene(at))} {{{self.label}}};")


class TextItem(QGraphicsTextItem):
    """Free text label. Double-click to edit; exported as a TikZ node (LaTeX allowed)."""

    def __init__(self, text, pos):
        super().__init__(text)
        self.setPos(pos)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

    def is_editing(self):
        return bool(self.textInteractionFlags() & Qt.TextEditorInteraction)

    def start_editing(self):
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus()
        cursor = self.textCursor()
        cursor.select(cursor.Document)
        self.setTextCursor(cursor)

    def mouseDoubleClickEvent(self, event):
        self.start_editing()
        super().mouseDoubleClickEvent(event)

    def focusOutEvent(self, event):
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        super().focusOutEvent(event)

    def get_tikz_code(self):
        text = self.toPlainText().replace("\n", r" \\ ")
        return f"    \\node[align=center] at {tikz_point(self.mapToScene(self.boundingRect().center()))} {{{text}}};"


class WireItem(QGraphicsItem):
    """Enhanced wire item with better connection handling"""

    def __init__(self, start_point, end_point):
        super().__init__()
        self.start_connection = start_point
        self.end_connection = end_point
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

        # Wire appearance
        self.wire_width = 2
        self.selected_width = 3

        # Register with connection points
        if start_point:
            start_point.add_wire(self)
        if end_point:
            end_point.add_wire(self)

    def boundingRect(self):
        if not (self.start_connection and self.end_connection):
            return QRectF()

        start_pos = self.start_connection.get_scene_pos()
        end_pos = self.end_connection.get_scene_pos()

        local_start_pos = self.mapFromScene(start_pos)
        local_end_pos = self.mapFromScene(end_pos)

        # Add some padding for selection
        padding = 5
        return QRectF(local_start_pos, local_end_pos).normalized().adjusted(-padding, -padding, padding, padding)

    def paint(self, painter, option, widget):
        if not (self.start_connection and self.end_connection):
            return

        # Get scene positions from connection points
        start_pos_scene = self.start_connection.get_scene_pos()
        end_pos_scene = self.end_connection.get_scene_pos()

        # Map to local coordinates for drawing
        start_pos_local = self.mapFromScene(start_pos_scene)
        end_pos_local = self.mapFromScene(end_pos_scene)

        # Set pen based on selection state
        width = self.selected_width if self.isSelected() else self.wire_width
        pen = QPen(QColor(255, 0, 0) if self.isSelected() else QColor(0, 0, 0), width)
        painter.setPen(pen)

        # Draw the wire with antialiasing
        painter.setRenderHint(QPainter.Antialiasing)
        painter.drawLine(start_pos_local, end_pos_local)

    def shape(self):
        """Define the shape for better mouse interaction"""
        if not (self.start_connection and self.end_connection):
            return QPainterPath()

        start_pos_scene = self.start_connection.get_scene_pos()
        end_pos_scene = self.end_connection.get_scene_pos()

        start_pos_local = self.mapFromScene(start_pos_scene)
        end_pos_local = self.mapFromScene(end_pos_scene)

        stroker = QPainterPathStroker()
        stroker.setWidth(max(10, self.wire_width + 5)) # Make selection area a bit wider than the wire
        stroker.setCapStyle(Qt.RoundCap) # Makes ends easier to click

        line_path = QPainterPath()
        line_path.moveTo(start_pos_local)
        line_path.lineTo(end_pos_local)

        return stroker.createStroke(line_path)

    def update_position(self):
        """Update wire position when connected gates move"""
        self.prepareGeometryChange() # Important for QGraphicsItem when geometry changes
        self.update() # Request repaint of the item itself

    def get_tikz_code(self):
        """Generate TikZ code for this wire (exact canvas coordinates)"""
        start = tikz_point(self.start_connection.get_scene_pos())
        end = tikz_point(self.end_connection.get_scene_pos())
        return f"    \\draw {start} -- {end};"


class PreviewWire(QGraphicsItem):
    """Temporary wire shown while connecting"""

    def __init__(self, start_point, mouse_pos):
        super().__init__()
        self.start_point = start_point
        self.end_pos = mouse_pos # This is in scene coordinates
        self.setZValue(-1)  # Draw behind other items

    def boundingRect(self):
        if not self.start_point:
            return QRectF()

        start_pos_scene = self.start_point.get_scene_pos()
        local_start = self.mapFromScene(start_pos_scene)
        local_end = self.mapFromScene(self.end_pos)

        return QRectF(local_start, local_end).normalized().adjusted(-2, -2, 2, 2)

    def paint(self, painter, option, widget):
        if not self.start_point:
            return

        start_pos_scene = self.start_point.get_scene_pos()
        end_pos_scene = self.end_pos # Already in scene coordinates

        # Map to local for drawing
        start_pos_local = self.mapFromScene(start_pos_scene)
        end_pos_local = self.mapFromScene(end_pos_scene)

        # Draw dashed preview line
        pen = QPen(QColor(100, 100, 100), 2, Qt.DashLine)
        painter.setPen(pen)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.drawLine(start_pos_local, end_pos_local)

    def update_end_pos(self, scene_pos): # scene_pos is the new mouse position in scene coords
        """Update the end position of the preview wire"""
        self.prepareGeometryChange()
        self.end_pos = scene_pos # Store new scene coordinate
        self.update()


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
        corner.setStyleSheet("background-color: #f0f0f0; border: 1px solid #999;")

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

            btn.clicked.connect(lambda checked, g=gate: self.tool_selected.emit(g))
            gates_layout.addWidget(btn)

        gates_layout.addStretch()
        self.tool_box.addItem(gates_page, "Logic Gates")

        digital_page = QWidget()
        digital_layout = QVBoxLayout(digital_page)
        for component in TERMINAL_TYPES + list(BLOCK_SPECS):
            btn = QPushButton(component)
            btn.clicked.connect(lambda checked, c=component: self.tool_selected.emit(c))
            digital_layout.addWidget(btn)
        digital_layout.addStretch()
        self.tool_box.addItem(digital_page, "Digital Parts")

        circuits_page = QWidget()
        circuits_layout = QVBoxLayout(circuits_page)

        circuit_components = ["Resistor", "Capacitor", "Inductor", "VoltageSource", "CurrentSource"]
        for component in circuit_components:
            btn = QPushButton(component)
            btn.setEnabled(False)  # nothing can draw these yet
            btn.setToolTip("Not available yet")
            btn.clicked.connect(lambda checked, c=component: self.tool_selected.emit(c))
            circuits_layout.addWidget(btn)

        circuits_layout.addStretch()
        self.tool_box.addItem(circuits_page, "Circuit Parts")

        props_group = QGroupBox("Properties")
        props_layout = QFormLayout()

        self.inputs_combo = QComboBox()
        self.inputs_combo.addItems(["2", "3", "4", "5"])
        props_layout.addRow("Inputs:", self.inputs_combo)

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

    def __init__(self):
        super().__init__()
        self.shown_code = None
        self.main_toolbar = HorizontalActionsToolbar(self)
        self.setup_ui()
        self.setup_menu()
        self.setup_connections()

    def setup_ui(self):
        self.setWindowTitle("LaTeX Circuit Designer")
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
            file_menu.addSeparator()
            file_menu.addAction(self.main_toolbar.export_tikz_action)
            file_menu.addAction(self.main_toolbar.export_pdf_action)
            file_menu.addAction(self.main_toolbar.export_tex_action)

            edit_menu = menubar.addMenu('Edit')
            edit_menu.addAction(self.main_toolbar.delete_action)
            if hasattr(self.main_toolbar, 'rotate_action'): # Add rotate action to menu
                edit_menu.addAction(self.main_toolbar.rotate_action)


    def setup_connections(self):
        """Setup signal connections"""
        self.tool_panel.tool_selected.connect(self.canvas.set_tool)
        self.canvas.tool_panel = self.tool_panel
        self.code_viewer.export_pdf_requested = self.export_pdf
        self.code_viewer.update_code_requested = lambda: self.code_viewer.set_code(self.canvas.get_all_tikz_code())
        # Connect the new rotate action if it exists on the toolbar
        if hasattr(self.main_toolbar, 'rotate_action'):
            self.main_toolbar.rotate_action.triggered.connect(self.rotate_selected_gate)

    def rotate_selected_gate(self):
        selected_items = self.canvas.scene.selectedItems()
        if not selected_items:
            QMessageBox.information(self, "Rotate Gate", "No gate selected.")
            return

        rotated_any = False
        for item in selected_items:
            if isinstance(item, GateItem):
                item.rotate_gate()
                rotated_any = True

        if rotated_any:
            self.update_code() # Update TikZ code if a gate was rotated
            self.canvas.scene.update() # Ensure scene redraws
        else:
            QMessageBox.information(self, "Rotate Gate", "Selected item is not a rotatable gate.")

    def new_circuit(self):
        """Create a new circuit"""
        self.canvas.cancel_connection()
        self.canvas.clear_guides()
        self.canvas.scene.clear()
        self.update_code()

    def open_circuit(self):
        """Open a circuit file"""
        QMessageBox.information(self, "Info", "Open functionality not yet implemented")

    def save_circuit(self):
        """Save the current circuit"""
        QMessageBox.information(self, "Info", "Save functionality not yet implemented")

    def export_tikz(self):
        """Export TikZ code to file"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export TikZ Code", "", "LaTeX Files (*.tex);;All Files (*)"
        )
        if filename:
            try:
                code = self.canvas.get_all_tikz_code()
                with open(filename, 'w') as f:
                    f.write(code)
                QMessageBox.information(self, "Success", f"TikZ code exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export: {str(e)}")

    def export_pdf(self):
        """Export circuit as PDF using PyLaTeX"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", "", "PDF Files (*.pdf);;All Files (*)"
        )
        if filename:
            try:
                doc = self.canvas.generate_complete_document()
                doc.generate_pdf(filename.replace('.pdf', ''), clean_tex=False)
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
                doc.generate_tex(filename.replace('.tex', ''))
                QMessageBox.information(self, "Success", f"Complete document exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export document: {str(e)}")

    def delete_selected(self):
        focus = self.canvas.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            return  # the key belongs to the text being edited
        selected_items = self.canvas.scene.selectedItems()
        for item in selected_items:
            # If item is a GateItem, also remove its connection points
            if isinstance(item, GateItem):
                for cp in item.input_points + item.output_points:
                    # Remove wires connected to this connection point
                    for wire in list(cp.connected_wires): # Iterate over a copy
                        if wire.scene():
                            wire.scene().removeItem(wire)
                        # Clean up references in other connection point/junction
                        if wire.start_connection == cp and wire.end_connection:
                            wire.end_connection.remove_wire(wire)
                        elif wire.end_connection == cp and wire.start_connection:
                            wire.start_connection.remove_wire(wire)
                    if cp.scene():
                        cp.scene().removeItem(cp)
                item.input_points.clear()
                item.output_points.clear()

            elif isinstance(item, WireItem):
                if item.start_connection:
                    item.start_connection.remove_wire(item)
                if item.end_connection:
                    item.end_connection.remove_wire(item)

            # For JunctionPoint, remove connected wires
            elif isinstance(item, JunctionPoint):
                for wire in list(item.connected_wires): # Iterate over a copy
                    if wire.scene():
                        wire.scene().removeItem(wire)
                     # Clean up references in other connection point/junction
                    if wire.start_connection == item and wire.end_connection:
                        wire.end_connection.remove_wire(wire)
                    elif wire.end_connection == item and wire.start_connection:
                        wire.start_connection.remove_wire(wire)

            if item.scene(): # Ensure item is still in scene before removing
                 self.canvas.scene.removeItem(item)
        self.update_code()

    def update_code(self):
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