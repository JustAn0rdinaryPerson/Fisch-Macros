"""Starts the app."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from fisch_macro import APP_NAME


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        import ctypes
        # Own taskbar icon instead of Python's, and crisp text with display scaling.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FischyMacro.App")
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("FischyMacro")
    from fisch_macro.ui import icons
    # Every window and dialog gets the shark, and so does the taskbar button (set before any window shows).
    app.setWindowIcon(icons.app_icon())
    from fisch_macro.ui import wheel_guard
    wheel_guard.install(app)

    from fisch_macro.ui import theme
    theme.load_fonts()
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.main_window import MainWindow
    from fisch_macro.ui.wizard import FirstRunWizard

    from fisch_macro.ui.updates import UpdateManager

    ctx = AppContext()
    ctx.updater = UpdateManager(ctx, ctx)
    window = MainWindow(ctx)
    window.start()
    ctx.updater.start()
    ctx.discord.start()
    ctx.startup_messages()
    if window.first_run:
        FirstRunWizard(ctx, window).exec()
        window.mark_first_run_done()
    return app.exec()
