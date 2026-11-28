"""Desktop application entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="awi-transfer-gui")
    parser.add_argument("--demo", action="store_true", help="add a simulated phone (no hardware needed)")
    parser.add_argument("--data-dir", type=Path, help="where jobs, settings and logs are stored")
    parser.add_argument("--self-test", type=Path, metavar="REPORT", help="check this installation and exit")
    arguments = parser.parse_args(argv)
    if arguments.self_test:
        from .selftest import run

        return run(arguments.self_test)

    # Imported before Qt so that COM is initialised in the apartment model Qt expects.
    from awi_transfer import TransferManager, default_data_dir, diagnostics
    from awi_transfer.settings import AppSettings

    data_dir = arguments.data_dir
    if data_dir is None:
        data_dir = default_data_dir()
        if arguments.demo:  # keep simulated jobs out of the real history
            data_dir = data_dir / "demo"
    manager = TransferManager(data_dir)
    if arguments.demo:
        from awi_transfer.adapters.fake import demo_adapter

        manager.registry.register(demo_adapter())
    diagnostics.setup_logging(manager.data_dir, AppSettings.load(manager.repository).log_retention_days)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from .i18n import tr
    from .windows.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("AWI Transfer")
    app.setOrganizationName("AWI Transfer")
    app.setStyle("Fusion")

    def report_crash(kind, value, trace) -> None:
        logging.getLogger("awi_transfer").critical("unhandled error", exc_info=(kind, value, trace))
        QMessageBox.critical(None, tr("error.title"), f"{kind.__name__}: {value}")

    sys.excepthook = report_crash
    window = MainWindow(manager)
    window.show()
    code = app.exec()
    window.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
