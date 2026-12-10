"""The window that shows an update being downloaded and installed."""
import threading

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout)

from . import selfupdate


class _Run(QObject):
    progress = Signal(int)
    done = Signal(object, str)       # command that opens the new version, error

    def start(self, work):
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work):
        last = [-1]

        def step(got, total):
            pct = int(got * 100 / total) if total else 0
            if pct != last[0]:
                last[0] = pct
                self.progress.emit(pct)
        try:
            argv = work(step)
        except selfupdate.UpdateError as e:
            self.done.emit(None, str(e))
        except Exception as e:           # noqa: BLE001
            self.done.emit(None, f"{type(e).__name__}: {e}")
        else:
            self.done.emit(argv, "")


class InstallDialog(QDialog):
    """Starts right away. `work(progress)` installs `version` and returns the
    command that opens it."""

    def __init__(self, parent, app_name, version, page, work):
        super().__init__(parent)
        self.app_name, self.version, self.page = app_name, version, page
        self.work, self.argv, self.busy = work, None, False
        self.setWindowTitle(f"{app_name} - update")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.label)
        self.bar = QProgressBar()
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        self.web = QPushButton("Open the release page")
        self.web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.page)))
        self.later = QPushButton("Later")
        self.later.clicked.connect(self.reject)
        self.go = QPushButton("Restart now")
        self.go.setDefault(True)
        self.go.clicked.connect(self._go)
        row.addWidget(self.web)
        row.addStretch(1)
        row.addWidget(self.later)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.run = _Run()
        self.run.progress.connect(self._progress)
        self.run.done.connect(self._done)
        self._start()

    def _start(self):
        self.busy, self.argv = True, None
        self.label.setText(f"Downloading {self.app_name} {self.version}...")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.show()
        for b in (self.web, self.later, self.go):
            b.hide()
        self.run.start(self.work)

    def _progress(self, pct):
        self.bar.setValue(pct)
        if pct >= 100:
            self.bar.setRange(0, 0)
            self.label.setText(f"Installing {self.app_name} {self.version}...")

    def _done(self, argv, error):
        self.busy, self.argv = False, argv
        self.bar.hide()
        self.label.setText(
            f"{self.app_name} {self.version} is installed. Restart it to use it."
            if argv else f"The update did not finish.\n\n{error}")
        self.go.setText("Restart now" if argv else "Try again")
        self.web.setVisible(not argv)
        self.later.show()
        self.go.show()
        self.go.setFocus()
        self.adjustSize()

    def _go(self):
        if not self.argv:
            self._start()
            return
        selfupdate.wanted = self.argv
        self.accept()
        QTimer.singleShot(0, QApplication.quit)

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
