from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QToolBar, QAction

class HorizontalActionsToolbar(QToolBar):
    def __init__(self, parent_window):
        super().__init__("Main Toolbar", parent_window)
        self.parent_window = parent_window
        self._create_actions()

    def _create_actions(self):
        self.select_action = QAction("Select", self.parent_window)
        self.select_action.setToolTip("Select (V or Esc)")
        self.select_action.triggered.connect(lambda: self.parent_window.canvas.set_tool("select"))
        self.addAction(self.select_action)

        self.wire_action = QAction("Wire", self.parent_window)
        self.wire_action.setToolTip("Wire (W). You can also drag from any pin with any tool")
        self.wire_action.triggered.connect(lambda: self.parent_window.canvas.set_tool("wire"))
        self.addAction(self.wire_action)

        self.text_action = QAction("Text", self.parent_window)
        self.text_action.setToolTip("Text (T)")
        self.text_action.triggered.connect(lambda: self.parent_window.canvas.set_tool("text"))
        self.addAction(self.text_action)

        self.tool_actions = {"select": self.select_action, "wire": self.wire_action, "text": self.text_action}
        for action in self.tool_actions.values():
            action.setCheckable(True)

        self.addSeparator()

        self.new_action = QAction("New", self.parent_window)
        self.new_action.setShortcut('Ctrl+N')
        self.new_action.triggered.connect(self.parent_window.new_circuit)
        self.addAction(self.new_action)

        self.open_action = QAction("Open", self.parent_window)
        self.open_action.setShortcut('Ctrl+O')
        self.open_action.triggered.connect(self.parent_window.open_circuit)
        self.addAction(self.open_action)

        self.save_action = QAction("Save", self.parent_window)
        self.save_action.setShortcut('Ctrl+S')
        self.save_action.triggered.connect(self.parent_window.save_circuit)
        self.addAction(self.save_action)

        self.addSeparator()

        self.export_tikz_action = QAction("Export TikZ", self.parent_window)
        self.export_tikz_action.triggered.connect(self.parent_window.export_tikz)
        self.addAction(self.export_tikz_action)

        self.export_pdf_action = QAction("Export PDF", self.parent_window)
        self.export_pdf_action.triggered.connect(self.parent_window.export_pdf)
        self.addAction(self.export_pdf_action)

        self.export_tex_action = QAction("Export .tex", self.parent_window)
        self.export_tex_action.triggered.connect(self.parent_window.export_complete_document)
        self.addAction(self.export_tex_action)

        self.addSeparator()

        self.delete_action = QAction("Delete", self.parent_window)
        self.delete_action.setShortcuts(['Delete', 'Backspace'])  # Mac keyboards only have Backspace
        self.delete_action.triggered.connect(self.parent_window.delete_selected)
        self.addAction(self.delete_action)

        self.rotate_action = QAction("Rotate Gate", self.parent_window) # New Action
        self.rotate_action.setToolTip("Rotate Gate (R)")
        self.rotate_action.setShortcut('Ctrl+R')
        self.addAction(self.rotate_action)

        self.addSeparator()

        self.dark_action = QAction("Dark Mode", self.parent_window)
        self.dark_action.setCheckable(True)
        self.dark_action.setShortcut('Ctrl+Shift+D')
        self.dark_action.triggered.connect(lambda checked: self.parent_window.set_dark(checked))
        self.addAction(self.dark_action)

        # Menu-only actions (File and Edit menus)
        self.save_as_action = self._menu_action("Save As...", 'Ctrl+Shift+S', lambda: self.parent_window.save_circuit_as())
        self.undo_action = self._menu_action("Undo", QKeySequence.Undo, lambda: self.parent_window.canvas.undo())
        self.redo_action = self._menu_action("Redo", QKeySequence.Redo, lambda: self.parent_window.canvas.redo())
        self.select_all_action = self._menu_action("Select All", QKeySequence.SelectAll,
                                                   lambda: self.parent_window.canvas.select_all())
        self.duplicate_action = self._menu_action("Duplicate", 'Ctrl+D',
                                                  lambda: self.parent_window.canvas.duplicate_selected())

    def _menu_action(self, text, shortcut, slot):
        action = QAction(text, self.parent_window)
        action.setShortcut(shortcut)
        action.triggered.connect(slot)
        return action

    def show_tool(self, tool):
        """Press in the button of the active tool; none while placing parts"""
        for name, action in self.tool_actions.items():
            action.setChecked(name == tool)
