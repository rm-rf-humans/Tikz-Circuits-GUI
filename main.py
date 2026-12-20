import sys
import traceback
from PyQt5.QtCore import QEvent
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox, QTabWidget

from logic.gates import LaTeXCircuitDesigner

class MainApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1200, 800)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # Add tabs
        self.designer = LaTeXCircuitDesigner()
        self.tabs.addTab(self.designer, "Gates")
        self.setWindowTitle(self.designer.windowTitle())
        self.designer.windowTitleChanged.connect(self.setWindowTitle)
        self.designer.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.ModifiedChange:
            self.setWindowModified(self.designer.isWindowModified())
        return super().eventFilter(watched, event)

    def closeEvent(self, event):
        self.designer.closeEvent(event)  # tabs don't get one of their own

shown_errors = set()


def show_error(kind, error, trace):
    """Without this hook PyQt ends the app on any unexpected error, and the circuit with it."""
    text = "".join(traceback.format_exception(kind, error, trace))
    sys.stderr.write(text)
    if text not in shown_errors:  # a drawing error would come back with every repaint
        shown_errors.add(text)
        QMessageBox.critical(None, "Unexpected error", f"{kind.__name__}: {error}\n\n"
                             "The app is still running. Save your circuit under a new name to be safe.")


def main():
    app = QApplication(sys.argv)
    sys.excepthook = show_error

    window = MainApp()
    window.show()

    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
