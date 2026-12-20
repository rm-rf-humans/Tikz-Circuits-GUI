import sys
from PyQt5.QtCore import QEvent
from PyQt5.QtWidgets import QApplication, QMainWindow, QTabWidget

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

def main():
    app = QApplication(sys.argv)

    window = MainApp()
    window.show()

    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
