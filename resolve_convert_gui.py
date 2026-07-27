#!/usr/bin/env python3
"""
resolve_convert_gui.py — PyQt6 front-end for resolve_convert.sh
"""

import sys
import os
import shutil
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFileDialog, QComboBox, QSpinBox,
    QTextEdit, QGroupBox, QLineEdit, QSplitter, QFrame,
    QProgressBar, QCheckBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QProcess
from PyQt6.QtGui import QFont, QColor, QTextCursor, QPalette

# ── Locate resolve_convert.sh next to this script ─────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
RESOLVE_SCRIPT = os.path.join(SCRIPT_DIR, "resolve_convert.sh")


# ── Worker thread — runs the bash script, streams output ──────────────────────
class ConvertWorker(QThread):
    log_line   = pyqtSignal(str)   # raw stdout/stderr line
    finished   = pyqtSignal(int)   # exit code

    def __init__(self, cmd: list[str]):
        super().__init__()
        self._cmd  = cmd
        self._proc = None

    def run(self):
        self._proc = QProcess()
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._read)
        self._proc.start(self._cmd[0], self._cmd[1:])
        self._proc.waitForFinished(-1)
        self.finished.emit(self._proc.exitCode())

    def _read(self):
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in raw.splitlines():
            self.log_line.emit(line)

    def stop(self):
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.terminate()
            self._proc.waitForFinished(3000)
            if self._proc.state() != QProcess.ProcessState.NotRunning:
                self._proc.kill()


# ── Main window ────────────────────────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Resolve Converter")
        self.setMinimumSize(820, 620)
        self._worker = None
        self._build_ui()
        self._check_script()

    # ── UI construction ────────────────────────────────────────────────────────
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)

        # Title
        title = QLabel("🎬  Resolve Converter")
        title.setFont(QFont("Sans Serif", 16, QFont.Weight.Bold))
        outer.addWidget(title)

        subtitle = QLabel("Transcode media to DaVinci Resolve-friendly formats (DNxHR + PCM WAV)")
        subtitle.setStyleSheet("color: #888;")
        outer.addWidget(subtitle)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #444;")
        outer.addWidget(line)

        # ── Settings group ─────────────────────────────────────────────────────
        settings = QGroupBox("Settings")
        settings.setStyleSheet("QGroupBox { font-weight: bold; }")
        grid = QVBoxLayout(settings)
        grid.setSpacing(10)

        # Source folder
        src_row = QHBoxLayout()
        src_row.addWidget(QLabel("Source folder:"))
        self.src_edit = QLineEdit()
        self.src_edit.setPlaceholderText("Select the folder containing your media files…")
        self.src_edit.setReadOnly(True)
        src_row.addWidget(self.src_edit, 1)
        src_btn = QPushButton("Browse…")
        src_btn.setFixedWidth(90)
        src_btn.clicked.connect(self._pick_source)
        src_row.addWidget(src_btn)
        grid.addLayout(src_row)

        # Output folder (optional override)
        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Output folder:"))
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Default: <source>/resolve_ready  (leave blank to use default)")
        out_row.addWidget(self.out_edit, 1)
        out_btn = QPushButton("Browse…")
        out_btn.setFixedWidth(90)
        out_btn.clicked.connect(self._pick_output)
        out_row.addWidget(out_btn)
        grid.addLayout(out_row)

        # Quality + Jobs row
        opts_row = QHBoxLayout()
        opts_row.addWidget(QLabel("DNxHR quality:"))
        self.quality_combo = QComboBox()
        self.quality_combo.addItems([
            "hq  — High Quality (default)",
            "sq  — Standard Quality",
            "lb  — Low Bitrate / Proxy",
            "hqx — High Quality 12-bit",
            "444 — Full 4:4:4 (max)",
        ])
        self.quality_combo.setFixedWidth(240)
        opts_row.addWidget(self.quality_combo)

        opts_row.addSpacing(24)
        opts_row.addWidget(QLabel("Parallel jobs:"))
        self.jobs_spin = QSpinBox()
        self.jobs_spin.setRange(1, os.cpu_count() or 8)
        self.jobs_spin.setValue(1)
        self.jobs_spin.setFixedWidth(60)
        opts_row.addWidget(self.jobs_spin)

        opts_row.addSpacing(24)
        self.dry_check = QCheckBox("Dry-run (preview only)")
        opts_row.addWidget(self.dry_check)

        opts_row.addStretch()
        grid.addLayout(opts_row)

        outer.addWidget(settings)

        # ── Action buttons ─────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self.start_btn = QPushButton("▶  Start Conversion")
        self.start_btn.setFixedHeight(36)
        self.start_btn.setStyleSheet(
            "QPushButton { background:#2ecc71; color:#000; font-weight:bold; border-radius:4px; }"
            "QPushButton:hover { background:#27ae60; }"
            "QPushButton:disabled { background:#555; color:#888; }"
        )
        self.start_btn.clicked.connect(self._start)
        btn_row.addWidget(self.start_btn)

        self.stop_btn = QPushButton("⏹  Stop")
        self.stop_btn.setFixedHeight(36)
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet(
            "QPushButton { background:#e74c3c; color:#fff; font-weight:bold; border-radius:4px; }"
            "QPushButton:hover { background:#c0392b; }"
            "QPushButton:disabled { background:#555; color:#888; }"
        )
        self.stop_btn.clicked.connect(self._stop)
        btn_row.addWidget(self.stop_btn)

        clear_btn = QPushButton("🗑  Clear Log")
        clear_btn.setFixedHeight(36)
        clear_btn.setFixedWidth(110)
        clear_btn.clicked.connect(lambda: self.log.clear())
        btn_row.addWidget(clear_btn)

        btn_row.addStretch()

        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #aaa;")
        btn_row.addWidget(self.status_label)

        outer.addLayout(btn_row)

        # Progress bar
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)   # indeterminate
        self.progress.setVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet(
            "QProgressBar { border:none; background:#333; border-radius:3px; }"
            "QProgressBar::chunk { background:#2ecc71; border-radius:3px; }"
        )
        outer.addWidget(self.progress)

        # ── Log output ─────────────────────────────────────────────────────────
        log_group = QGroupBox("Output Log")
        log_group.setStyleSheet("QGroupBox { font-weight: bold; }")
        log_layout = QVBoxLayout(log_group)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Monospace", 9))
        self.log.setStyleSheet(
            "QTextEdit { background:#1a1a1a; color:#e0e0e0; border:1px solid #333; }"
        )
        log_layout.addWidget(self.log)
        outer.addWidget(log_group, 1)

    # ── Script check ───────────────────────────────────────────────────────────
    def _check_script(self):
        if not os.path.isfile(RESOLVE_SCRIPT):
            self._log_warn(f"resolve_convert.sh not found at: {RESOLVE_SCRIPT}")
            self._log_warn("Place resolve_convert.sh in the same folder as this GUI script.")
            self.start_btn.setEnabled(False)
        elif not os.access(RESOLVE_SCRIPT, os.X_OK):
            self._log_warn(f"resolve_convert.sh is not executable. Run:")
            self._log_warn(f"  chmod +x {RESOLVE_SCRIPT}")
            self.start_btn.setEnabled(False)
        else:
            self._log_info(f"Found: {RESOLVE_SCRIPT}")

    # ── Folder pickers ─────────────────────────────────────────────────────────
    def _pick_source(self):
        d = QFileDialog.getExistingDirectory(self, "Select Source Folder", os.path.expanduser("~"))
        if d:
            self.src_edit.setText(d)

    def _pick_output(self):
        d = QFileDialog.getExistingDirectory(self, "Select Output Folder", os.path.expanduser("~"))
        if d:
            self.out_edit.setText(d)

    # ── Build command ──────────────────────────────────────────────────────────
    def _build_cmd(self) -> list[str]:
        quality_map = {"hq": "hq", "sq": "sq", "lb": "lb", "hqx": "hqx", "444": "444"}
        quality_key = self.quality_combo.currentText().split()[0]

        cmd = ["bash", RESOLVE_SCRIPT, "-q", quality_key, "-j", str(self.jobs_spin.value())]

        out = self.out_edit.text().strip()
        if out:
            cmd += ["-o", out]

        if self.dry_check.isChecked():
            cmd.append("-n")

        src = self.src_edit.text().strip()
        if src:
            cmd.append(src)

        return cmd

    # ── Start / Stop ───────────────────────────────────────────────────────────
    def _start(self):
        src = self.src_edit.text().strip()
        if not src:
            self._log_warn("Please select a source folder first.")
            return

        cmd = self._build_cmd()
        self._log_info("Running: " + " ".join(cmd))
        self.log.append("")

        self._worker = ConvertWorker(cmd)
        self._worker.log_line.connect(self._on_line)
        self._worker.finished.connect(self._on_done)
        self._worker.start()

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress.setVisible(True)
        self.status_label.setText("Converting…")

    def _stop(self):
        if self._worker:
            self._worker.stop()
        self.status_label.setText("Stopped by user")

    # ── Log helpers ────────────────────────────────────────────────────────────
    def _log_info(self, text: str):
        self.log.setTextColor(QColor("#5dade2"))
        self.log.append(text)
        self.log.setTextColor(QColor("#e0e0e0"))
        self._scroll()

    def _log_warn(self, text: str):
        self.log.setTextColor(QColor("#f39c12"))
        self.log.append(text)
        self.log.setTextColor(QColor("#e0e0e0"))
        self._scroll()

    def _log_ok(self, text: str):
        self.log.setTextColor(QColor("#2ecc71"))
        self.log.append(text)
        self.log.setTextColor(QColor("#e0e0e0"))
        self._scroll()

    def _log_err(self, text: str):
        self.log.setTextColor(QColor("#e74c3c"))
        self.log.append(text)
        self.log.setTextColor(QColor("#e0e0e0"))
        self._scroll()

    def _scroll(self):
        self.log.moveCursor(QTextCursor.MoveOperation.End)

    # ── Handle output lines ────────────────────────────────────────────────────
    def _on_line(self, line: str):
        stripped = line.strip()
        if not stripped:
            self.log.append("")
            return
        # Colorize based on tag
        low = stripped.lower()
        if "[ok]" in low or "done:" in low or "succeeded" in low:
            self._log_ok(stripped)
        elif "[err]" in low or "failed" in low or "error" in low:
            self._log_err(stripped)
        elif "[warn]" in low or "skipping" in low:
            self._log_warn(stripped)
        elif "[info]" in low or "video" in low or "audio" in low:
            self._log_info(stripped)
        else:
            self.log.append(stripped)
            self._scroll()

    # ── Conversion finished ────────────────────────────────────────────────────
    def _on_done(self, exit_code: int):
        self.progress.setVisible(False)
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if exit_code == 0:
            self._log_ok(f"\n✔ Conversion complete (exit {exit_code})")
            self.status_label.setText("Done ✔")
        else:
            self._log_err(f"\n✘ Process exited with code {exit_code}")
            self.status_label.setText(f"Error (exit {exit_code})")
        self._worker = None

    def closeEvent(self, event):
        if self._worker:
            self._worker.stop()
        event.accept()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Dark palette
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window,          QColor(30, 30, 30))
    palette.setColor(QPalette.ColorRole.WindowText,      QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Base,            QColor(22, 22, 22))
    palette.setColor(QPalette.ColorRole.AlternateBase,   QColor(40, 40, 40))
    palette.setColor(QPalette.ColorRole.ToolTipBase,     QColor(40, 40, 40))
    palette.setColor(QPalette.ColorRole.ToolTipText,     QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Text,            QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Button,          QColor(50, 50, 50))
    palette.setColor(QPalette.ColorRole.ButtonText,      QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.BrightText,      Qt.GlobalColor.red)
    palette.setColor(QPalette.ColorRole.Highlight,       QColor(46, 204, 113))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(0, 0, 0))
    app.setPalette(palette)

    win = MainWindow()
    win.show()
    sys.exit(app.exec())
