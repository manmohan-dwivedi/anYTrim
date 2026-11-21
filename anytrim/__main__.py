"""Entry point.

    python -m anytrim                 -> opens the window
    python -m anytrim <command> ...   -> runs the CLI (see anytrim/cli.py)

The packaged anYTrim.exe is built for the Windows GUI subsystem so that
double-clicking it does not flash a console. That also means it normally has
nowhere to print, so when it is invoked with CLI arguments it attaches to the
calling console first. Redirected output (a pipe, as any script or Claude
would use) works either way — the inherited handle is valid regardless.
"""

from __future__ import annotations

import sys


def _attach_parent_console() -> None:
    """Borrow the calling console so CLI output is visible on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ATTACH_PARENT_PROCESS = -1
        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return
        for name, stream in (("stdout", sys.stdout), ("stderr", sys.stderr)):
            # Only redirect streams that have nowhere to go. If the caller
            # piped us, that handle is already good and must be left alone.
            if stream is None or not getattr(stream, "fileno", None):
                setattr(sys, name, open("CONOUT$", "w", buffering=1,
                                        encoding="utf-8", errors="replace"))
    except Exception:                                   # noqa: BLE001
        pass                                            # never block startup


def run_gui() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from .ui.main_window import MainWindow
    from .ui.resources import asset

    # Qt6 handles per-monitor DPI on Windows, but the rounding policy still
    # needs telling to pass fractional scales through, or a 125% display
    # renders text a half-step too large.
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("anYTrim")
    app.setApplicationDisplayName("anYTrim")
    app.setOrganizationName("anYTrim")
    app.setFont(QFont("Segoe UI", 9))
    icon_path = asset("anytrim.ico")
    if icon_path:
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()
    window.show()
    return app.exec()


def main() -> int:
    if len(sys.argv) > 1:
        _attach_parent_console()
        from .cli import main as cli_main
        return cli_main(sys.argv[1:])
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
