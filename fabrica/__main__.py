import sys


def main():
    from PySide6.QtWidgets import QApplication

    from fabrica import APP_NAME
    from fabrica.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    if "--smoke-test" in sys.argv:
        # Usado no build automático: prova que o .exe inicia e que os provedores foram empacotados.
        import fabrica.providers.anthropic_provider  # noqa: F401
        import fabrica.providers.local_provider  # noqa: F401
        from fabrica.ui.theme import ASSETS
        if not (ASSETS / "banner.png").exists():
            return 2  # imagens do mockup não foram empacotadas
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, app.quit)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
