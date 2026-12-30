from PyQt5.QtCore import QSize
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QAction, QLabel, QMenu, QSizePolicy, QToolBar, QToolButton, QWidget

from toolbar import icons

TOOLS = {  # name -> (title, key, icon)
    "select": ("Selection", "V", icons.select),
    "hand": ("Hand", "H, or hold Space", icons.hand),
    "zoom": ("Zoom", "Z", icons.zoom),
    "wire": ("Wire", "W", icons.wire),
    "text": ("Text", "T", icons.text),
}


class HorizontalActionsToolbar(QToolBar):
    """Control bar along the top. Also creates the actions the menus use."""

    def __init__(self, parent_window):
        super().__init__("Control Bar", parent_window)
        self.setObjectName("control")
        self.setMovable(False)
        self.setIconSize(QSize(18, 18))
        self.parent_window = parent_window
        self._create_actions()

        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setMinimumWidth(150)
        self.addWidget(self.title)
        self.addSeparator()
        self.addActions([self.undo_action, self.redo_action])
        self.addSeparator()
        self.addActions([self.rotate_action, self.duplicate_action, self.delete_action])
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.addWidget(spacer)
        self.export_menu = QMenu("Export", self)
        self.export_menu.addActions([self.export_pdf_action, self.export_tikz_action, self.export_tex_action])
        export = QToolButton()
        export.setObjectName("export")
        export.setText("Export")
        export.setMenu(self.export_menu)
        export.setPopupMode(QToolButton.InstantPopup)
        self.addWidget(export)

    def _create_actions(self):
        window = self.parent_window
        self.new_action = self._action("New", 'Ctrl+N', window.new_circuit)
        self.open_action = self._action("Open...", 'Ctrl+O', window.open_circuit)
        self.save_action = self._action("Save", 'Ctrl+S', window.save_circuit)
        self.save_as_action = self._action("Save As...", 'Ctrl+Shift+S', window.save_circuit_as)
        self.close_action = self._action("Close Window", 'Ctrl+W', window.close)
        self.export_tikz_action = self._action("TikZ Code...", None, window.export_tikz)
        self.export_pdf_action = self._action("PDF...", 'Ctrl+E', window.export_pdf)
        self.export_tex_action = self._action("LaTeX Document...", None, window.export_complete_document)

        self.undo_action = self._action("Undo", QKeySequence.Undo, lambda: window.canvas.undo(), icons.undo)
        self.redo_action = self._action("Redo", QKeySequence.Redo, lambda: window.canvas.redo(), icons.redo)
        self.cut_action = self._action("Cut", QKeySequence.Cut, window.cut_selected)
        self.copy_action = self._action("Copy", QKeySequence.Copy, lambda: window.canvas.copy_selected())
        self.paste_action = self._action("Paste", QKeySequence.Paste, lambda: window.canvas.paste())
        self.duplicate_action = self._action("Duplicate", 'Ctrl+D', lambda: window.canvas.duplicate_selected(), icons.duplicate)
        self.delete_action = self._action("Delete", None, window.delete_selected, icons.delete)
        self.delete_action.setShortcuts(['Delete', 'Backspace'])  # Mac keyboards only have Backspace
        self.select_all_action = self._action("Select All", QKeySequence.SelectAll, lambda: window.canvas.select_all())
        self.rotate_action = self._action("Rotate 90\u00b0", 'Ctrl+R', lambda: window.canvas.rotate_selected(), icons.rotate)

        self.zoom_in_action = self._action("Zoom In", 'Ctrl+=', lambda: window.canvas.zoom(1.25))
        self.zoom_out_action = self._action("Zoom Out", 'Ctrl+-', lambda: window.canvas.zoom(0.8))
        self.fit_action = self._action("Fit Circuit in Window", 'Ctrl+0', lambda: window.canvas.fit_zoom())
        self.actual_size_action = self._action("100%", 'Ctrl+1', lambda: window.canvas.set_zoom(1))
        self.grid_action = self._action("Show Grid", "Ctrl+'", lambda: window.canvas.toggle_grid_display())
        self.rulers_action = self._action("Show Rulers", None, lambda: window.canvas.toggle_rulers())
        self.snap_action = self._action("Snap to Guides", None, lambda on: window.canvas.set_guide_snap_enabled(on))
        self.clear_guides_action = self._action("Clear Guides", None, window.clear_guides)
        self.dark_action = self._action("Dark Mode", 'Ctrl+Shift+D', lambda on: window.set_dark(on))
        for action in (self.grid_action, self.rulers_action, self.snap_action, self.dark_action):
            action.setCheckable(True)
            action.setChecked(True)

    def _action(self, text, shortcut, slot, draw=None):
        action = QAction(text, self.parent_window)
        if shortcut:
            action.setShortcut(shortcut)
            keys = action.shortcut().toString(QKeySequence.NativeText)
            action.setToolTip(f"{text} ({keys})")
        if draw:
            action.setIcon(icons.icon(draw))
        action.triggered.connect(lambda checked: slot(checked) if action.isCheckable() else slot())
        return action


class ToolStrip(QToolBar):
    """Tools down the left side. The part buttons place the part shown; hold one for the rest of its group."""

    def __init__(self, parent_window, part_groups):
        super().__init__("Tools", parent_window)
        self.setObjectName("tools")
        self.setMovable(False)
        self.setIconSize(QSize(20, 20))
        self.actions_by_tool = {}
        for name, (title, key, draw) in TOOLS.items():
            action = QAction(icons.icon(draw), title + " Tool", self)
            action.setToolTip(f"{title} Tool ({key})")
            action.setCheckable(True)
            action.triggered.connect(lambda checked, n=name: parent_window.canvas.set_tool(n))
            self.addAction(action)
            self.actions_by_tool[name] = action
        self.addSeparator()
        self.group_buttons = []
        for title, actions in part_groups.items():
            self.actions_by_tool.update({a.data(): a for a in actions})
            menu = QMenu(title, self)
            menu.addActions(actions)
            button = QToolButton()
            button.setMenu(menu)
            button.setPopupMode(QToolButton.DelayedPopup)
            button.setDefaultAction(actions[0])
            self.addWidget(button)
            self.group_buttons.append(button)

    def show_tool(self, tool):
        """Press in the button of the active tool; a part also becomes the face of its group"""
        for name, action in self.actions_by_tool.items():
            action.setChecked(name == tool)
        for button in self.group_buttons:
            if self.actions_by_tool[tool] in button.menu().actions():
                button.setDefaultAction(self.actions_by_tool[tool])
