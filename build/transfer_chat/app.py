from __future__ import annotations

import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QAction, QCursor, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from transfer_chat import __version__
from transfer_chat.api import ApiClient
from transfer_chat.config import ensure_default_bundled, icon_path, load_config
from transfer_chat.connection import ConnectionManager
from transfer_chat.hotkey import HotkeyManager
from transfer_chat.main_window import MainChatWindow
from transfer_chat.quick_popup import QuickSendPopup
from transfer_chat.single_instance import SingleInstance


class ChatApp:
    def __init__(self) -> None:
        ensure_default_bundled()
        self.cfg = load_config()
        self.api = ApiClient()
        self.conn = ConnectionManager(self.cfg)

        self.app = QApplication.instance() or QApplication(sys.argv)
        self.app.setApplicationName("Transfer Hub Chat")
        self.app.setApplicationVersion(__version__)
        self.app.setQuitOnLastWindowClosed(False)

        icon = QIcon(str(icon_path())) if icon_path().is_file() else QIcon()
        self.app.setWindowIcon(icon)

        self.main = MainChatWindow(self.api, self.conn)
        self.quick = QuickSendPopup(self.api)
        self.quick.sent.connect(lambda: self.main.refresh_messages(stick_bottom=True))

        # GNOME/AppIndicator often delivers two Trigger events instead of DoubleClick.
        self._click_timer = QTimer()
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(280)
        self._click_timer.timeout.connect(self._on_single_click)
        self._tray_click_count = 0

        self.tray = QSystemTrayIcon(icon, self.app)
        self._tray_menu = QMenu()
        act_open = QAction("打开完整对话框", self._tray_menu)
        act_open.triggered.connect(self.open_main)
        act_quick = QAction("快捷发送", self._tray_menu)
        act_quick.triggered.connect(self.show_quick)
        act_reconnect = QAction("重新连接", self._tray_menu)
        act_reconnect.triggered.connect(self.main.connect_async)
        act_quit = QAction("退出", self._tray_menu)
        act_quit.triggered.connect(self.quit)
        self._tray_menu.addAction(act_open)
        self._tray_menu.addAction(act_quick)
        self._tray_menu.addSeparator()
        self._tray_menu.addAction(act_reconnect)
        self._tray_menu.addSeparator()
        self._tray_menu.addAction(act_quit)

        # setContextMenu is required on GNOME for right-click (DBus menu).
        # Left-click still emits Trigger when ItemIsMenu is false (Qt default).
        self.tray.setContextMenu(self._tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QMessageBox.warning(
                None,
                "系统托盘",
                "当前桌面环境未检测到系统托盘。\n"
                "完整对话框仍可使用；可通过窗口内「退出」或快捷键打开快捷发送。\n"
                "Ubuntu GNOME 可安装 libayatana-appindicator3-1。",
            )
        self.tray.show()

        self.main.quit_requested.connect(self.quit)
        self.main.config_changed.connect(self._on_config_changed)

        self._hotkey = HotkeyManager(self.main, parent=self.app)
        self._hotkey.activated.connect(self.show_quick)
        self._apply_hotkey(self.cfg.get("quick_hotkey") or "Ctrl+Shift+Z")

        self.main.show()
        self.main.connect_async()

    def _apply_hotkey(self, text: str) -> None:
        seq = self._hotkey.set_sequence(text)
        self.cfg["quick_hotkey"] = seq
        self.tray.setToolTip(
            f"Transfer Hub 对话 v{__version__}\n"
            f"左键：快捷发送 · 右键：菜单 · 双击：完整窗口\n"
            f"快捷键：{seq}"
        )
        self.main.set_hotkey_hint(seq)

    def _on_config_changed(self, cfg: dict) -> None:
        self.cfg = cfg
        self._apply_hotkey(cfg.get("quick_hotkey") or "Ctrl+Shift+Z")

    def open_main(self) -> None:
        self.quick.hide()
        self.main.show_and_raise()

    def show_quick(self) -> None:
        """Left-click / hotkey: pop quick-send and focus the input."""
        geo = self.tray.geometry()
        # SNI trays often report invalid geometry — fall back to cursor.
        use_geo = geo if geo.isValid() and geo.width() > 0 and geo.height() > 0 else None
        if self._tray_menu.isVisible():
            self._tray_menu.hide()
        self.quick.show_near_cursor_or_tray(use_geo)

    def toggle_quick(self) -> None:
        self.show_quick()

    def _popup_tray_menu(self) -> None:
        geo = self.tray.geometry()
        if geo.isValid() and geo.width() > 0:
            pos = geo.bottomLeft()
            if pos.y() <= 0:
                pos = geo.topLeft()
        else:
            pos = QCursor.pos()
        self._tray_menu.popup(pos)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Context:
            self._click_timer.stop()
            self._tray_click_count = 0
            if not self._tray_menu.isVisible():
                self._popup_tray_menu()
            return
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._click_timer.stop()
            self._tray_click_count = 0
            self.open_main()
            return
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.MiddleClick,
        ):
            self._tray_click_count += 1
            if self._tray_click_count >= 2:
                self._click_timer.stop()
                self._tray_click_count = 0
                self.open_main()
            else:
                # Show quick immediately; timer only distinguishes a follow-up click.
                self.show_quick()
                self._click_timer.start()

    def _on_single_click(self) -> None:
        # Quick already shown on first Trigger; just reset counter.
        self._tray_click_count = 0

    def quit(self) -> None:
        # Stop background QThreads before destroying windows — otherwise Qt
        # aborts with: "QThread: Destroyed while thread is still running".
        self._hotkey.clear()
        self.tray.hide()
        self.quick.stop_workers()
        self.main.stop_workers()
        self.main.set_force_quit(True)
        self.quick.close()
        self.main.close()
        self.app.quit()

    def run(self) -> int:
        return self.app.exec()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    guard = SingleInstance(parent=app)
    if not guard.ensure_primary():
        return 0

    chat = ChatApp()
    guard.raise_requested.connect(chat.open_main)
    return chat.run()
