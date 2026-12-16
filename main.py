import argparse
import os
from pathlib import Path
import sys


def main():
    if sys.platform != "win32":
        print("G20 Interactive Presenter requiere Windows 10 u 11.", file=sys.stderr)
        return 1
    from PySide6.QtCore import QLockFile, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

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
    lock = None
    if not args.smoke_test:
        try:
            data.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(None, "AirPresente", f"No se pudo abrir la carpeta de configuración. {exc}")
            return 1
        lock = QLockFile(str(data / "session.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            if lock.error() == QLockFile.LockError.LockFailedError:
                QMessageBox.information(None, "AirPresente ya está abierto",
                                        "Puedes volver a la ventana desde el icono de AirPresente en la bandeja.")
                return 0
            QMessageBox.warning(None, "AirPresente", "No se pudo bloquear la configuración para esta sesión.")
            return 1
    source = Capture()
    window = MainWindow(app, ProfileStore(data / "profiles.json"), source, resume_preferences=not args.smoke_test)
    app.aboutToQuit.connect(source.close)
    app.aboutToQuit.connect(window.save_settings)
    if args.smoke_test:
        source.inventory.connect(lambda devices: app.exit(0))
        QTimer.singleShot(8000, lambda: app.exit(2))
    elif not args.tray or not window.tray.isVisible():
        window.show()
    source.start()
    result = app.exec()
    if lock is not None:
        lock.unlock()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
