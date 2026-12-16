import argparse
import os
from pathlib import Path
import sys


def main():
    if sys.platform != "win32":
        print("G20 Interactive Presenter requiere Windows 10 u 11.", file=sys.stderr)
        return 1
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from presenter.capture import Capture
    from presenter.profiles import ProfileStore
    from presenter.views import THEME
    from presenter.window import MainWindow

    parser = argparse.ArgumentParser(description="G20 Interactive Presenter")
    parser.add_argument("--smoke-test", action="store_true", help="Comprobar arranque e inventario Win32.")
    parser.add_argument("--tray", action="store_true", help="Iniciar en la bandeja del sistema.")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("G20 Interactive Presenter")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(THEME)
    data = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "G20InteractivePresenter"
    source = Capture()
    window = MainWindow(app, ProfileStore(data / "profiles.json"), source)
    app.aboutToQuit.connect(source.close)
    app.aboutToQuit.connect(window.save_settings)
    if args.smoke_test:
        source.inventory.connect(lambda devices: app.exit(0))
        QTimer.singleShot(8000, lambda: app.exit(2))
    elif not args.tray or not window.tray.isVisible():
        window.show()
    source.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
