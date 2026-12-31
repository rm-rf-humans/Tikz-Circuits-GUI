import sys
import traceback
from PyQt5.QtCore import QDir, Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from workspace import LaTeXCircuitDesigner

shown_errors = set()


def show_error(kind, error, trace):
    """Without this hook PyQt ends the app on any unexpected error, and the circuit with it."""
    text = "".join(traceback.format_exception(kind, error, trace))
    if sys.stderr:  # there is none in the packaged Windows app
        sys.stderr.write(text)
    if text not in shown_errors:  # a drawing error would come back with every repaint
        shown_errors.add(text)
        QMessageBox.critical(None, "Unexpected error", f"{kind.__name__}: {error}\n\n"
                             "The app is still running. Save your circuit under a new name to be safe.")


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)  # full size on Windows at 125% and up
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)  # sharp icons on Retina screens
    app = QApplication(sys.argv)
    sys.excepthook = show_error
    if getattr(sys, "frozen", False):  # else file dialogs start in / or in the app's own folder
        QDir.setCurrent(QDir.homePath())

    window = LaTeXCircuitDesigner()
    window.show()

    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
