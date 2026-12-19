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


def apply(dark):
    # The native macOS style ignores custom palettes
    QApplication.setStyle("Fusion")
    palette = QApplication.style().standardPalette()
    if dark:
        for role, color in {
            QPalette.Window: "#2b2b2b", QPalette.WindowText: "#e6e6e6",
            QPalette.Base: "#1e1e1e", QPalette.AlternateBase: "#262626", QPalette.Text: "#e6e6e6",
            QPalette.Button: "#3a3a3a", QPalette.ButtonText: "#e6e6e6", QPalette.BrightText: "#ffffff",
            QPalette.Light: "#505050", QPalette.Midlight: "#454545", QPalette.Mid: "#555555",
            QPalette.Dark: "#181818", QPalette.Shadow: "#000000",
            QPalette.ToolTipBase: "#3a3a3a", QPalette.ToolTipText: "#e6e6e6", QPalette.PlaceholderText: "#8c8c8c",
            QPalette.Highlight: "#2f6fd0", QPalette.HighlightedText: "#ffffff", QPalette.Link: "#6ea8ff",
        }.items():
            palette.setColor(role, QColor(color))
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            palette.setColor(QPalette.Disabled, role, QColor("#7a7a7a"))
    QApplication.setPalette(palette)
    QToolTip.setPalette(palette)


def shade(amount):
    """Colour between the canvas background (0) and the ink (1)."""
    palette = QApplication.palette()
    paper, ink = palette.color(QPalette.Base), palette.color(QPalette.Text)
    return QColor(*(round(p + (i - p) * amount) for p, i in zip(paper.getRgb()[:3], ink.getRgb()[:3])))
