from __future__ import annotations

from pathlib import Path
from typing import Any
from PyQt6.QtCore import QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from transfer_chat import __version__
from transfer_chat.api import ApiClient, ApiError
from transfer_chat.chat_widgets import ACCENT, BG, PANEL, ChatListWidget, ComposerWidget
from transfer_chat.config import icon_path, load_config, save_config
from transfer_chat.connection import ConnectionManager, ConnectResult
from transfer_chat.settings_dialog import SettingsDialog


class _Worker(QThread):
    finished_ok = pyqtSignal(object)
    finished_err = pyqtSignal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished_ok.emit(self._fn())
        except Exception as exc:  # noqa: BLE001
            self.finished_err.emit(str(exc))


class MainChatWindow(QMainWindow):
    open_requested = pyqtSignal()
    status_changed = pyqtSignal(str)
    connection_changed = pyqtSignal(bool, str)
    quit_requested = pyqtSignal()
    config_changed = pyqtSignal(dict)

    def __init__(self, api: ApiClient, conn: ConnectionManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.conn = conn
        self.cfg = load_config()
        self._workers: list[QThread] = []
        self._closing_to_tray = True
        self._force_quit = False
        self._last_ids: list[str] = []
        self._refresh_busy = False

        self.setWindowTitle(f"Transfer Hub 对话  v{__version__}")
        ip = icon_path()
        if ip.is_file():
            self.setWindowIcon(QIcon(str(ip)))
        self.resize(780, 640)

        central = QWidget()
        central.setStyleSheet(f"background: {BG};")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header.setStyleSheet(
            f"background: {PANEL}; border-bottom: 1px solid #e2e0d8;"
        )
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 8, 12, 8)
        title = QLabel("Transfer Hub")
        title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {ACCENT};")
        ver = QLabel(f"v{__version__}")
        ver.setStyleSheet("color: #6a7772; font-size: 12px; padding-top: 2px;")
        self.hotkey_label = QLabel("")
        self.hotkey_label.setStyleSheet("color: #6a7772; font-size: 11px;")
        self.conn_label = QLabel("未连接")
        self.conn_label.setStyleSheet("color: #8a3b3b;")
        self.settings_btn = QToolButton()
        self.settings_btn.setText("⚙")
        self.settings_btn.setToolTip("连接设置")
        self.settings_btn.setStyleSheet(
            "QToolButton { font-size: 16px; padding: 4px 8px; border: 1px solid #d5d2c8; "
            "border-radius: 8px; background: white; }"
            "QToolButton:hover { background: #f0eee8; }"
        )
        self.settings_btn.clicked.connect(self.open_settings)
        self.quit_btn = QToolButton()
        self.quit_btn.setText("退出")
        self.quit_btn.setToolTip("退出应用")
        self.quit_btn.setStyleSheet(
            "QToolButton { font-size: 12px; padding: 4px 10px; border: 1px solid #d5d2c8; "
            "border-radius: 8px; background: white; color: #5c6b66; }"
            "QToolButton:hover { background: #f0eee8; color: #8a3b3b; }"
        )
        self.quit_btn.clicked.connect(self.quit_requested.emit)
        hl.addWidget(title)
        hl.addSpacing(6)
        hl.addWidget(ver)
        hl.addSpacing(10)
        hl.addWidget(self.hotkey_label)
        hl.addSpacing(12)
        hl.addWidget(self.conn_label, 1)
        hl.addWidget(self.settings_btn)
        hl.addWidget(self.quit_btn)
        root.addWidget(header)
        self.set_hotkey_hint(str(self.cfg.get("quick_hotkey") or "Ctrl+Shift+Z"))

        self.chat_list = ChatListWidget()
        self.chat_list.set_api(self.api)
        self.chat_list.delete_requested.connect(self._delete_message)
        self.chat_list.open_path_requested.connect(self._open_path)
        root.addWidget(self.chat_list, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("color: #5c6b66; padding: 2px 12px; background: #efece5;")
        root.addWidget(self.status)

        self.composer = ComposerWidget()
        self.composer.send_requested.connect(self._send)
        self.composer.upload_files_requested.connect(self._upload)
        root.addWidget(self.composer)

        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh_messages)
        interval = int(self.cfg.get("poll_interval_ms") or 4000)
        self.poll.setInterval(max(1500, interval))

    def set_force_quit(self, value: bool = True) -> None:
        self._force_quit = value

    def set_hotkey_hint(self, seq: str) -> None:
        self.hotkey_label.setText(f"快捷发送 {seq}" if seq else "")
        self.hotkey_label.setToolTip(f"按下 {seq} 打开快捷发送窗口" if seq else "")

    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.open_requested.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._force_quit:
            event.accept()
            return
        event.ignore()
        self.hide()

    def set_status(self, text: str, *, error: bool = False) -> None:
        self.status.setText(text or "")
        self.status.setStyleSheet(
            f"color: {'#8a3b3b' if error else '#5c6b66'}; padding: 2px 12px; background: #efece5;"
        )
        self.status_changed.emit(text or "")

    def apply_connection(self, result: ConnectResult) -> None:
        if result.ok and result.route:
            self.api.set_base_url(result.route.base_url)
            self.conn_label.setText(f"已连接 · {result.route.label}")
            self.conn_label.setStyleSheet(f"color: {ACCENT};")
            self.connection_changed.emit(True, result.route.label)
            self.set_status(f"已连接 {result.route.label}")
            self.refresh_messages()
            if not self.poll.isActive():
                self.poll.start()
        else:
            self.api.set_base_url("")
            self.conn_label.setText("连接失败")
            self.conn_label.setStyleSheet("color: #8a3b3b;")
            self.connection_changed.emit(False, result.error or "连接失败")
            self.set_status(result.error or "连接失败", error=True)
            self.poll.stop()
            QMessageBox.critical(self, "连接失败", result.error or "所有连接均不可达")

    def connect_async(self) -> None:
        self.set_status("正在连接…")
        self.conn_label.setText("连接中…")
        self.conn_label.setStyleSheet("color: #8a6a2b;")

        def work() -> ConnectResult:
            return self.conn.connect()

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(result: object) -> None:
            assert isinstance(result, ConnectResult)
            self.apply_connection(result)
            self._cleanup_worker(worker)

        def on_err(msg: str) -> None:
            self.apply_connection(ConnectResult(ok=False, error=msg))
            self._cleanup_worker(worker)

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.cfg = save_config(dlg.result_config())
        self.conn.update_config(self.cfg)
        interval = int(self.cfg.get("poll_interval_ms") or 4000)
        self.poll.setInterval(max(1500, interval))
        self.set_hotkey_hint(str(self.cfg.get("quick_hotkey") or "Ctrl+Shift+Z"))
        self.config_changed.emit(self.cfg)
        self.connect_async()

    def refresh_messages(self, *, stick_bottom: bool | None = None) -> None:
        if not self.api.base_url:
            return
        # Avoid overlapping polls rebuilding / racing the UI.
        # Still allow forced stick-bottom refresh after send (queue by resetting busy).
        if self._refresh_busy and stick_bottom is not True:
            return
        self._refresh_busy = True
        want_stick = stick_bottom

        def work() -> list[dict[str, Any]]:
            return self.api.get_messages()

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(msgs: object) -> None:
            try:
                assert isinstance(msgs, list)
                ids = [str(m.get("id") or "") for m in msgs]
                changed = ids != self._last_ids
                first_load = not self._last_ids
                near_bottom = self.chat_list.near_bottom()
                if want_stick is None:
                    do_stick = first_load or (changed and near_bottom)
                else:
                    do_stick = want_stick
                # set_messages itself no-ops when fingerprint unchanged.
                self.chat_list.set_messages(msgs, stick_bottom=do_stick)
                self._last_ids = ids
                if do_stick:
                    self.chat_list.scroll_to_bottom()
            except Exception as exc:  # noqa: BLE001
                self.set_status(f"刷新失败：{exc}", error=True)
            finally:
                self._refresh_busy = False
                self._cleanup_worker(worker)

        def on_err(msg: str) -> None:
            self._refresh_busy = False
            self.set_status(f"刷新失败：{msg}", error=True)
            self._cleanup_worker(worker)

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _send(self) -> None:
        text = self.composer.text()
        images = self.composer.pending.items()
        if not text.strip() and not images:
            self.set_status("没有可发送的内容", error=True)
            return
        image_items = [(it["data"], it["name"], it["mime"]) for it in images]
        self.composer.clear_all()
        self.set_status("发送中…")

        def work() -> None:
            self.api.send_text_and_images(text, image_items)

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(_: object) -> None:
            self.set_status("已发送")
            self.refresh_messages(stick_bottom=True)
            self._cleanup_worker(worker)

        def on_err(msg: str) -> None:
            self.set_status(msg, error=True)
            self._cleanup_worker(worker)

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _upload(self, file_paths: list, relative_paths: list) -> None:
        paths = [Path(p) for p in file_paths]
        rels = [str(r) for r in relative_paths]
        self.set_status(f"正在上传 {len(paths)} 个文件…")

        def work() -> None:
            self.api.send_file_upload(paths, rels)

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(_: object) -> None:
            self.set_status(f"已上传 {len(paths)} 个文件")
            self.refresh_messages(stick_bottom=True)
            self._cleanup_worker(worker)

        def on_err(msg: str) -> None:
            self.set_status(msg, error=True)
            self._cleanup_worker(worker)

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _delete_message(self, msg_id: str) -> None:
        reply = QMessageBox.question(self, "删除消息", "确定删除这条消息？")
        if reply != QMessageBox.StandardButton.Yes:
            return

        def work() -> None:
            self.api.delete_message(msg_id)

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(_: object) -> None:
            self.set_status("已删除")
            self.refresh_messages(stick_bottom=True)
            self._cleanup_worker(worker)

        def on_err(msg: str) -> None:
            self.set_status(msg, error=True)
            self._cleanup_worker(worker)

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _open_path(self, path: str) -> None:
        try:
            url = self.api.download_url(path)
        except ApiError as exc:
            self.set_status(str(exc), error=True)
            return
        QDesktopServices.openUrl(QUrl(url))

    def _cleanup_worker(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()
