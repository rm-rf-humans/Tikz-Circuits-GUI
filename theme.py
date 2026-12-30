"""Light and dark mode. Everything is drawn in palette colours, so switching only swaps the palette."""
from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QColor, QPalette
from PyQt5.QtWidgets import QApplication, QToolTip


def settings():
    return QSettings("Tikz-Circuits-GUI", "Tikz-Circuits-GUI")


def start_dark():
    """The mode chosen last time, else whatever the system uses. Call before apply()."""
    system_dark = QApplication.palette().color(QPalette.Window).lightness() < 128
    return settings().value("dark", system_dark, type=bool)


# Colours of the workspace around the canvas: (dark, light)
COLORS = {
    "panel": ("#323232", "#f0f0f0"), "header": ("#282828", "#dcdcdc"), "field": ("#1f1f1f", "#ffffff"),
    "line": ("#1a1a1a", "#c2c2c2"), "border": ("#4d4d4d", "#b4b4b4"), "hover": ("#464646", "#dedede"),
    "pressed": ("#1a1a1a", "#c6c6c6"), "text": ("#dedede", "#2c2c2c"), "dim": ("#9a9a9a", "#6a6a6a"),
    "canvas": ("#1e1e1e", "#ffffff"), "accent": ("#1473e6", "#1473e6"),
}
SELECTION = QColor("#2f8fff")

STYLE = """
* { font-size: 12px; }
QMainWindow, QDockWidget, QScrollArea, #page { background: {panel}; }
QMainWindow::separator { background: {line}; width: 3px; height: 3px; }
QMenuBar, QStatusBar { background: {panel}; color: {text}; }
QMenuBar::item:selected { background: {hover}; }
QStatusBar { border-top: 1px solid {line}; }
QStatusBar::item { border: none; }
QMenu { background: {panel}; color: {text}; border: 1px solid {line}; padding: 4px 0; }
QMenu::item { padding: 4px 28px 4px 26px; }
QMenu::item:selected { background: {accent}; color: white; }
QMenu::item:disabled { color: {dim}; }
QMenu::separator { height: 1px; background: {border}; margin: 4px 0; }
QToolBar { background: {panel}; border: none; border-bottom: 1px solid {line}; padding: 3px; spacing: 2px; }
QToolBar#control { padding-right: 12px; }
QToolBar#tools { border-right: 1px solid {line}; border-bottom: none; }
QToolBar::separator:horizontal { width: 1px; background: {border}; margin: 5px 6px; }
QToolBar::separator:vertical { height: 1px; background: {border}; margin: 6px 5px; }
QToolButton { color: {text}; background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 3px; }
QToolButton:hover { background: {hover}; }
QToolButton:checked, QToolButton:pressed { background: {pressed}; border-color: {border}; }
QToolButton:focus { border-color: {accent}; }
QToolButton::menu-indicator { width: 5px; height: 5px; subcontrol-position: bottom right; }
QToolButton#export { background: {accent}; color: white; font-weight: bold; border-radius: 12px; padding: 4px 16px; }
QToolButton#export::menu-indicator { width: 0; height: 0; }
QDockWidget { color: {text}; font-weight: bold; }
QDockWidget::title { background: {header}; padding: 6px 8px; border-bottom: 1px solid {line}; }
QTabBar { background: {header}; }
QTabBar::tab { background: {header}; color: {dim}; padding: 6px 12px; border-right: 1px solid {line}; }
QTabBar::tab:selected { background: {panel}; color: {text}; }
#document { background: {header}; border-bottom: 1px solid {line}; }
#document QLabel { background: {panel}; color: {text}; padding: 6px 14px; border-right: 1px solid {line}; }
#section { color: {dim}; font-size: 11px; font-weight: bold; padding: 6px 0 2px 0; }
#title { font-weight: bold; padding: 0 10px; }
QPushButton { background: {hover}; color: {text}; border: 1px solid {border}; border-radius: 11px; padding: 3px 12px; }
QPushButton:hover, QPushButton:focus { border-color: {accent}; }
QPushButton:pressed { background: {pressed}; }
QLineEdit, QTextEdit { background: {field}; color: {text}; border: 1px solid {border}; border-radius: 2px; }
QLineEdit { padding: 3px 5px; }
QLineEdit:focus, QTextEdit:focus { border-color: {accent}; }
QLineEdit:disabled { color: {dim}; background: {panel}; }
QScrollBar { background: {header}; border: none; }
QScrollBar:vertical { width: 11px; }
QScrollBar:horizontal { height: 11px; }
QScrollBar::handle { background: {border}; border-radius: 3px; margin: 2px; min-width: 24px; min-height: 24px; }
QScrollBar::handle:hover { background: {dim}; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
"""


def apply(dark):
    # The native macOS style ignores custom palettes
    QApplication.setStyle("Fusion")
    colors = {name: pair[0 if dark else 1] for name, pair in COLORS.items()}
    palette = QApplication.style().standardPalette()
    for roles, name in (
            ((QPalette.Window, QPalette.AlternateBase, QPalette.ToolTipBase, QPalette.Button), "panel"),
            ((QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText), "text"),
            ((QPalette.Base,), "canvas"), ((QPalette.Highlight,), "accent"), ((QPalette.PlaceholderText,), "dim"),
            ((QPalette.Light, QPalette.Midlight), "hover"), ((QPalette.Mid,), "border"),
            ((QPalette.Dark, QPalette.Shadow), "line")):
        for role in roles:
            palette.setColor(role, QColor(colors[name]))
    palette.setColor(QPalette.HighlightedText, QColor("white"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(colors["dim"]))
    QApplication.setPalette(palette)
    QToolTip.setPalette(palette)
    style = STYLE
    for name, color in colors.items():
        style = style.replace("{%s}" % name, color)
    QApplication.instance().setStyleSheet(style)


def shade(amount):
    """Colour between the canvas background (0) and the ink (1)."""
    palette = QApplication.palette()
    paper, ink = palette.color(QPalette.Base), palette.color(QPalette.Text)
    return QColor(*(round(p + (i - p) * amount) for p, i in zip(paper.getRgb()[:3], ink.getRgb()[:3])))
