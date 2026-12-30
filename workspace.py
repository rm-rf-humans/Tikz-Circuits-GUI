"""The main window: menus, tools, panels and files around the canvas."""
import os
import re

from PyQt5.QtCore import QSize, Qt, QTimer
from PyQt5.QtGui import QFontDatabase
from PyQt5.QtWidgets import (QAction, QApplication, QComboBox, QDockWidget, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                             QPushButton, QScrollArea, QSpinBox, QTextEdit, QToolButton, QVBoxLayout, QWidget)

import theme
from logic import circuit_file
from logic.gates import (BLOCK_SPECS, CIRCUIT_TYPES, COMPONENT_TYPES, GATE_STYLES, GATE_TYPES, PX_PER_CM,
                         TERMINAL_TYPES, CanvasWithRulers, CircuitCanvas, GateItem, TextItem,
                         make_component, shortcut_hint)
from logic.pdf_export import compile_pdf
from toolbar import icons
from toolbar.app_toolbar import TOOLS, HorizontalActionsToolbar, ToolStrip

PART_GROUPS = {"Logic Gates": GATE_TYPES, "Digital Parts": TERMINAL_TYPES + ["Block"] + list(BLOCK_SPECS),
               "Circuit Parts": CIRCUIT_TYPES}
BLOCK_CAPTIONS = {"Block": "n:m", "MUX 2:1": "MUX\n2:1", "MUX 4:1": "MUX\n4:1", "DEC 2:4": "DEC\n2:4", "Half Adder": "HA", "Full Adder": "FA"}


def part_title(kind):
    return re.sub("(?<=[a-z])(?=[A-Z])", " ", kind)  # VoltageSource -> Voltage Source


class PartsPanel(QScrollArea):
    """Every part as a thumbnail"""

    COLUMNS = 6

    def __init__(self, part_groups):
        super().__init__()
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 4, 10, 8)
        layout.setSpacing(2)
        for title, actions in part_groups.items():
            section = QLabel(title)
            section.setObjectName("section")
            layout.addWidget(section)
            grid = QGridLayout()
            grid.setSpacing(2)
            grid.setColumnStretch(self.COLUMNS, 1)
            for n, action in enumerate(actions):
                button = QToolButton()
                button.setDefaultAction(action)
                button.setIconSize(QSize(28, 28))
                grid.addWidget(button, n // self.COLUMNS, n % self.COLUMNS)
            layout.addLayout(grid)
        layout.addStretch()
        self.setWidget(page)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)


class PropertiesPanel(QWidget):
    """Shows and changes the selected item; with nothing selected, Inputs and Value are for the next part"""

    def __init__(self, canvas):
        super().__init__()
        self.setObjectName("page")
        self.canvas = canvas
        form = QFormLayout(self)
        form.setContentsMargins(12, 8, 12, 10)
        form.setVerticalSpacing(6)

        self.x_box, self.y_box = QDoubleSpinBox(), QDoubleSpinBox()
        position = QHBoxLayout()
        for name, box in (("X", self.x_box), ("Y", self.y_box)):
            box.setRange(-100, 100)
            box.setSingleStep(0.5)
            box.setKeyboardTracking(False)  # act on the finished number, not on every digit
            box.setToolTip(f"{name} in cm, as in the TikZ code")
            box.valueChanged.connect(self.move_item)
            position.addWidget(QLabel(name))
            position.addWidget(box, 1)
        form.addRow(position)

        self.angle_combo = QComboBox()
        for angle in (0, 90, 180, 270):
            self.angle_combo.addItem(f"{angle}\u00b0", angle)
        self.angle_combo.activated.connect(self.rotate_item)
        form.addRow("Rotate", self.angle_combo)

        self.pin_boxes = {}
        for kind, tip in (("input", "Any multi-input gate or a Block"),
                          ("output", "Blocks only: a gate has one output, drag from its wire to branch it")):
            box = self.pin_boxes[kind] = QSpinBox()
            box.setKeyboardTracking(False)
            box.setToolTip(f"{tip}. Up to {circuit_file.MAX_PINS}")
            box.valueChanged.connect(lambda count, k=kind: self.choose_pin_count(k, count))
            form.addRow(f"{kind.title()}s", box)

        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText("Name or value, $math$ works")
        self.value_edit.textEdited.connect(self.edit_value)
        self.value_edit.editingFinished.connect(canvas.commit)
        form.addRow("Value", self.value_edit)

        self.style_combo = QComboBox()
        for style, title in GATE_STYLES.items():
            self.style_combo.addItem(title, style)
        self.style_combo.setToolTip("Symbols for the whole circuit. CDH is the US set with a pointed AND/NAND.")
        form.addRow("Style", self.style_combo)
        canvas.selection_changed.connect(self.refresh)
        canvas.changed.connect(self.refresh)
        canvas.tool_changed.connect(self.refresh)

    def selected(self):
        return [i for i in self.canvas.scene.selectedItems() if isinstance(i, (GateItem, TextItem))]

    def refresh(self):
        items = self.selected()
        one = items[0] if len(items) == 1 else None
        for box, value in ((self.x_box, one and one.x()), (self.y_box, one and -one.y())):
            box.blockSignals(True)
            box.setEnabled(bool(one))
            box.setValue((value or 0) / PX_PER_CM + 0.0)
            box.blockSignals(False)
        turnable = isinstance(one, GateItem)
        self.angle_combo.setEnabled(turnable)
        self.angle_combo.setCurrentIndex(one.angle // 90 if turnable else 0)
        placing_block = not items and self.canvas.current_tool == "Block"
        for kind, box in self.pin_boxes.items():
            parts = [i for i in items if isinstance(i, GateItem) and kind in i.adjustable]
            fewest = min((i.adjustable[kind] for i in parts), default=1 if placing_block or kind == "output" else 2)
            box.blockSignals(True)
            box.setEnabled(bool(parts) or placing_block or (kind == "input" and not items))
            box.setRange(fewest, circuit_file.MAX_PINS)
            box.setValue(getattr(parts[0], f"num_{kind}s") if parts else
                         getattr(self.canvas, f"new_{kind}s") if box.isEnabled() else 1)
            box.blockSignals(False)
        named = hasattr(one, "label")
        self.value_edit.setEnabled(named or not items)
        value = one.label if named else "" if items else self.canvas.new_label
        if self.value_edit.text() != value:  # setting it moves the text cursor
            self.value_edit.setText(value)

    def move_item(self):
        self.selected()[0].setPos(self.x_box.value() * PX_PER_CM, -self.y_box.value() * PX_PER_CM)
        self.canvas.commit()
        self.refresh()  # it may have snapped to the grid

    def rotate_item(self):
        item = self.selected()[0]
        while item.angle != self.angle_combo.currentData():
            item.rotate_gate()
        self.canvas.commit()

    def choose_pin_count(self, kind, count):
        if self.selected():
            self.canvas.set_pin_count(kind, count)
        else:
            setattr(self.canvas, f"new_{kind}s", count)

    def edit_value(self, text):
        if self.selected():
            self.selected()[0].set_label(text)
        else:
            self.canvas.new_label = text


class CodeViewer(QWidget):
    """Panel to view and edit generated TikZ code"""

    def __init__(self, get_code):
        super().__init__()
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        self.text_edit = QTextEdit()
        self.text_edit.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.text_edit.setLineWrapMode(QTextEdit.NoWrap)
        layout.addWidget(self.text_edit)
        buttons = QHBoxLayout()
        update_btn = QPushButton("Update")
        update_btn.setToolTip("Replace your edits with the code of the circuit")
        update_btn.clicked.connect(lambda: self.set_code(get_code()))
        copy_btn = QPushButton("Copy All")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.text_edit.toPlainText()))
        buttons.addWidget(update_btn)
        buttons.addWidget(copy_btn)
        layout.addLayout(buttons)

    def set_code(self, code):
        self.text_edit.setPlainText(code)


class LaTeXCircuitDesigner(QMainWindow):
    """Main application window"""

    FILE_FILTER = f"Circuits (*{circuit_file.SUFFIX});;All Files (*)"

    def __init__(self):
        super().__init__()
        dark = theme.start_dark()
        theme.apply(dark)
        self.shown_code = None
        self.path = None  # file of the open circuit
        self.canvas = CircuitCanvas()
        self.resize(1360, 860)
        self.setup_ui()
        self.setup_menu()
        self.setup_connections()
        self.set_file(None)
        self.main_toolbar.dark_action.setChecked(dark)
        self.default_layout = self.saveState()
        layout = theme.settings().value("layout")
        if layout:
            self.restoreState(layout)

    def set_dark(self, dark):
        theme.apply(dark)
        theme.settings().setValue("dark", dark)

    def part_action(self, kind):
        if kind == "Block" or kind in BLOCK_SPECS:
            draw = icons.block(BLOCK_CAPTIONS.get(kind, kind.replace(" ", "\n")))
        elif kind in TERMINAL_TYPES:
            draw = icons.terminal("A" if kind == "INPUT" else "F", kind == "INPUT")
        else:
            def make_item():
                item = make_component(kind, 0, 0)
                item.set_style(self.canvas.gate_style)
                return item
            draw = icons.part(make_item, 34 if kind in CIRCUIT_TYPES + ["NOT", "BUF"] else 50)
        action = QAction(icons.icon(draw), part_title(kind), self)
        action.setToolTip(part_title(kind) + shortcut_hint(kind))
        action.setCheckable(True)
        action.setData(kind)
        action.triggered.connect(lambda: self.canvas.set_tool(kind))
        return action

    def add_panel(self, title, widget):
        dock = QDockWidget(title, self)
        dock.setObjectName(title)  # saveState needs one
        dock.setWidget(widget)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        return dock

    def setup_ui(self):
        parts = {title: [self.part_action(kind) for kind in kinds] for title, kinds in PART_GROUPS.items()}
        self.main_toolbar = HorizontalActionsToolbar(self)
        self.addToolBar(Qt.TopToolBarArea, self.main_toolbar)
        self.tool_strip = ToolStrip(self, parts)
        self.addToolBar(Qt.LeftToolBarArea, self.tool_strip)

        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("document")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        self.document_label = QLabel()
        header_layout.addWidget(self.document_label)
        header_layout.addStretch()
        layout.addWidget(header)
        self.canvas_with_rulers = CanvasWithRulers(self.canvas)
        layout.addWidget(self.canvas_with_rulers, 1)
        self.setCentralWidget(center)

        self.tool_panel = PropertiesPanel(self.canvas)
        self.code_viewer = CodeViewer(self.canvas.get_all_tikz_code)
        self.panels = [self.add_panel("Parts", PartsPanel(parts)), self.add_panel("Properties", self.tool_panel),
                       self.add_panel("TikZ Code", self.code_viewer)]
        self.resizeDocks(self.panels, [300] * 3, Qt.Horizontal)
        self.resizeDocks(self.panels, [370, 230, 220], Qt.Vertical)

        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setInsertPolicy(QComboBox.NoInsert)
        self.zoom_box.addItems([f"{n}%" for n in (25, 50, 75, 100, 150, 200, 300, 500)] + ["Fit"])
        self.zoom_box.setToolTip("Zoom")
        self.hint = QLabel()
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().addWidget(self.zoom_box)
        self.statusBar().addWidget(self.hint, 1)

        # Auto-update code periodically
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_code)
        self.update_timer.start(1000)

    def setup_menu(self):
        bar = self.main_toolbar
        separator = None
        reset = QAction("Reset Workspace", self)
        reset.triggered.connect(lambda: self.restoreState(self.default_layout))
        edit = [bar.cut_action, bar.copy_action, bar.paste_action, bar.duplicate_action, bar.delete_action]
        for title, actions in {
            "File": [bar.new_action, bar.open_action, separator, bar.save_action, bar.save_as_action, separator,
                     bar.export_menu, separator, bar.close_action],
            "Edit": [bar.undo_action, bar.redo_action, separator, *edit, separator, bar.select_all_action],
            "Object": [bar.rotate_action],
            "View": [bar.zoom_in_action, bar.zoom_out_action, bar.fit_action, bar.actual_size_action, separator,
                     bar.grid_action, bar.rulers_action, bar.snap_action, bar.clear_guides_action, separator,
                     bar.dark_action],
            "Window": [reset, separator, *(panel.toggleViewAction() for panel in self.panels)],
        }.items():
            self.fill_menu(self.menuBar().addMenu(title), actions)
        self.canvas.context_menu = QMenu(self)
        self.fill_menu(self.canvas.context_menu, [*edit, separator, bar.rotate_action, bar.select_all_action])

    @staticmethod
    def fill_menu(menu, actions):
        for action in actions:
            if action is None:
                menu.addSeparator()
            elif isinstance(action, QMenu):
                menu.addMenu(action)
            else:
                menu.addAction(action)

    def setup_connections(self):
        """Setup signal connections"""
        self.canvas.message.connect(self.hint.setText)
        self.canvas.tool_changed.connect(self.tool_strip.show_tool)
        self.canvas.tool_changed.connect(self.show_title)
        self.canvas.selection_changed.connect(self.show_title)
        self.canvas.zoomed.connect(self.show_document)
        self.canvas.grid_toggled.connect(self.main_toolbar.grid_action.setChecked)
        self.canvas.ruler_manager.rulers_toggled.connect(self.main_toolbar.rulers_action.setChecked)
        self.zoom_box.activated.connect(self.choose_zoom)
        self.zoom_box.lineEdit().returnPressed.connect(self.choose_zoom)
        combo = self.tool_panel.style_combo
        self.canvas.style_changed.connect(lambda style: combo.setCurrentIndex(combo.findData(style)))
        self.canvas.style_changed.connect(lambda: self.update())  # the part icons show the style
        combo.activated.connect(lambda: self.choose_gate_style(combo.currentData()))
        saved = theme.settings().value("gate_style", "US")
        self.canvas.set_gate_style(saved if saved in GATE_STYLES else "US")
        self.canvas.history = [self.canvas.get_state()]  # the starting style is not an undo step
        self.canvas.history_index = 0
        self.canvas.set_tool("select")
        self.tool_panel.refresh()

    def show_title(self):
        """Left end of the control bar: what is selected, else the tool"""
        items = self.tool_panel.selected()
        tool = self.canvas.current_tool
        if len(items) == 1:
            title = part_title(items[0].gate_type) if isinstance(items[0], GateItem) else "Text"
        elif items:
            title = f"{len(items)} objects"
        else:
            title = f"{TOOLS[tool][0]} Tool" if tool in TOOLS else f"Place {part_title(tool)}"
        self.main_toolbar.title.setText(title)

    def show_document(self):
        """Tab above the canvas: file name, unsaved mark, zoom"""
        zoom = f"{round(self.canvas.transform().m11() * 100)}%"
        name = os.path.basename(self.path) if self.path else "Untitled"
        self.document_label.setText(f"{name}{'*' if self.isWindowModified() else ''} @ {zoom}")
        self.zoom_box.setEditText(zoom)

    def choose_zoom(self):
        number = re.search(r"\d+", self.zoom_box.currentText())
        if number:
            self.canvas.set_zoom(int(number.group()) / 100)
        else:
            self.canvas.fit_zoom()
        self.show_document()
        self.canvas.setFocus()

    def choose_gate_style(self, style):
        self.canvas.set_gate_style(style)
        theme.settings().setValue("gate_style", style)
        self.update_code()

    def clear_guides(self):
        self.canvas.clear_guides()
        self.canvas.commit()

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
        self.canvas.fit_zoom()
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
        self.hint.setText(f"Saved {path}")
        return True

    def set_file(self, path):
        """The circuit on the canvas is now exactly what is in `path` (None: a new, empty one)."""
        self.path = path
        self.saved_state = self.canvas.get_state()
        self.setWindowTitle(f"{os.path.basename(path) if path else 'Untitled'}[*] - Tikz Circuits")
        self.setWindowModified(False)
        self.show_document()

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
        if event.isAccepted():
            theme.settings().setValue("layout", self.saveState())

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

    def cut_selected(self):
        if self.canvas.copy_selected():
            self.delete_selected()

    def delete_selected(self):
        focus = self.canvas.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            return  # the key belongs to the text being edited
        self.canvas.delete_selected()
        self.update_code()

    def update_code(self):
        self.setWindowModified(self.is_modified())
        self.show_document()
        code = self.canvas.get_all_tikz_code()
        if code != self.shown_code:  # leave edits, selection and scrolling alone until the circuit changes
            self.shown_code = code
            self.code_viewer.set_code(code)
