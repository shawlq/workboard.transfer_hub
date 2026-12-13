from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from transfer_chat import __version__
from transfer_chat.api import ApiClient
from transfer_chat.chat_widgets import ACCENT, PANEL, ComposerWidget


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


class QuickSendPopup(QWidget):
    """Tray quick-send: input + send + upload only (no history)."""

    sent = pyqtSignal()

    def __init__(self, api: ApiClient, parent: QWidget | None = None):
        # Use Window (not Tool): Tool windows often cannot become active on GNOME,
        # which caused quick_active=false and immediate auto-hide (needed "double click").
        super().__init__(
            parent,
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.api = api
        self._workers: list[QThread] = []
        self._suppress_auto_hide = False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.setWindowTitle(f"快捷发送  v{__version__}")
        self.setFixedWidth(360)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)

        title_row = QHBoxLayout()
        title = QLabel("快捷发送")
        title.setStyleSheet(f"font-weight: 700; color: {ACCENT}; font-size: 13px;")
        ver = QLabel(f"v{__version__}")
        ver.setStyleSheet("color: #6a7772; font-size: 11px;")
        title_row.addWidget(title)
        title_row.addSpacing(6)
        title_row.addWidget(ver)
        title_row.addStretch(1)
        root.addLayout(title_row)

        self.status = QLabel("")
        self.status.setStyleSheet("color: #5c6b66; font-size: 11px;")
        root.addWidget(self.status)

        self.composer = ComposerWidget(compact=True)
        self.composer.send_requested.connect(self._send)
        self.composer.upload_files_requested.connect(self._upload)
        upload_menu = self.composer.upload_btn.menu()
        if upload_menu is not None:
            upload_menu.aboutToShow.connect(self._arm_suppress)
            upload_menu.aboutToHide.connect(self._on_upload_menu_hidden)
        root.addWidget(self.composer)

        self.setStyleSheet(
            f"QuickSendPopup {{ background: {PANEL}; border: 1px solid #cfcabf; border-radius: 10px; }}"
        )

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(120)
        self._hide_timer.timeout.connect(self._hide_if_inactive)

        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_app_focus_changed)
            app.installEventFilter(self)

    def show_near_cursor_or_tray(self, tray_geometry=None) -> None:
        from PyQt6.QtGui import QCursor

        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        w, h = self.width(), self.height()
        cursor = QCursor.pos()
        if (
            tray_geometry is not None
            and tray_geometry.isValid()
            and tray_geometry.width() > 0
            and tray_geometry.height() > 0
        ):
            x = tray_geometry.x() + tray_geometry.width() // 2 - w // 2
            y = tray_geometry.y() - h - 8
            if y < (geo.y() if geo else 0):
                y = tray_geometry.y() + tray_geometry.height() + 8
        else:
            # Invalid tray geometry (common with SNI): anchor near cursor.
            x = cursor.x() - w // 2
            y = cursor.y() - h - 12
            if geo and y < geo.y():
                y = cursor.y() + 16
        if geo:
            x = max(geo.x(), min(x, geo.x() + geo.width() - w))
            y = max(geo.y(), min(y, geo.y() + geo.height() - h))
        self.move(x, y)
        self._suppress_auto_hide = True
        self._hide_timer.stop()
        self.show()
        self.raise_()
        self.activateWindow()
        self._focus_input()
        QTimer.singleShot(0, self._focus_input)
        QTimer.singleShot(50, self._focus_input)
        # Longer grace period so first activation is not auto-dismissed.
        QTimer.singleShot(450, self._enable_auto_hide)

    def _enable_auto_hide(self) -> None:
        self._suppress_auto_hide = False
        self._focus_input()

    def _focus_input(self) -> None:
        self.composer.input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _arm_suppress(self) -> None:
        self._suppress_auto_hide = True
        self._hide_timer.stop()

    def _on_upload_menu_hidden(self) -> None:
        # File dialog may open right after; keep suppressed until modal clears.
        QTimer.singleShot(50, self._release_suppress_unless_modal)

    def _release_suppress_unless_modal(self) -> None:
        app = QApplication.instance()
        if app is not None and app.activeModalWidget() is not None:
            QTimer.singleShot(200, self._release_suppress_unless_modal)
            return
        self._suppress_auto_hide = False

    def toggle(self, tray_geometry=None) -> None:
        # Prefer show+focus (not hide-on-second-click); outside click dismisses.
        self.show_near_cursor_or_tray(tray_geometry)

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(
            f"color: {'#8a3b3b' if error else '#5c6b66'}; font-size: 11px;"
        )

    def _on_app_focus_changed(self, _old, now) -> None:
        if not self.isVisible() or self._suppress_auto_hide:
            return
        if now is not None and (now is self or self.isAncestorOf(now)):
            return
        self._hide_timer.start()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            if self.isVisible() and not self.isActiveWindow() and not self._suppress_auto_hide:
                self._hide_timer.start()

    def eventFilter(self, obj, event):  # noqa: N802
        if (
            self.isVisible()
            and not self._suppress_auto_hide
            and event.type() == QEvent.Type.MouseButtonPress
            and isinstance(obj, QWidget)
        ):
            # Ignore our own widgets and transient menus belonging to us.
            if obj is self or self.isAncestorOf(obj):
                return super().eventFilter(obj, event)
            if isinstance(obj, QMenu) and obj.parent() is not None and self.isAncestorOf(obj.parent()):
                return super().eventFilter(obj, event)
            # Clicked another window/widget in this process (e.g. main chat) → dismiss.
            self.hide()
        return super().eventFilter(obj, event)

    def _hide_if_inactive(self) -> None:
        if not self.isVisible() or self._suppress_auto_hide:
            return
        app = QApplication.instance()
        if app is None:
            return
        if app.activeModalWidget() is not None or app.activePopupWidget() is not None:
            return
        fw = app.focusWidget()
        if fw is not None and (fw is self or self.isAncestorOf(fw)):
            return
        if self.isActiveWindow() and fw is None:
            # Still active with no focus widget — keep open (waiting for typing).
            return
        if self.isActiveWindow():
            return
        # Focus / activation moved elsewhere → dismiss.
        self.hide()

    def _send(self) -> None:
        text = self.composer.text()
        images = self.composer.pending.items()
        if not text.strip() and not images:
            self._set_status("没有可发送的内容", error=True)
            return
        image_items = [(it["data"], it["name"], it["mime"]) for it in images]
        self.composer.clear_all()
        self._set_status("发送中…")
        self._suppress_auto_hide = True

        def work() -> None:
            self.api.send_text_and_images(text, image_items)

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(_: object) -> None:
            self._set_status("已发送")
            self.sent.emit()
            self._cleanup(worker)
            self.hide()
            self._suppress_auto_hide = False

        def on_err(msg: str) -> None:
            self._set_status(msg, error=True)
            self._cleanup(worker)
            self._suppress_auto_hide = False
            self._focus_input()

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _upload(self, file_paths: list, relative_paths: list) -> None:
        paths = [Path(p) for p in file_paths]
        rels = [str(r) for r in relative_paths]
        self._set_status(f"上传 {len(paths)} 个文件…")
        self._suppress_auto_hide = True

        def work() -> None:
            self.api.send_file_upload(paths, rels)

        worker = _Worker(work, self)
        self._workers.append(worker)

        def on_ok(_: object) -> None:
            self._set_status("已上传")
            self.sent.emit()
            self._cleanup(worker)
            self.hide()
            self._suppress_auto_hide = False

        def on_err(msg: str) -> None:
            self._set_status(msg, error=True)
            self._cleanup(worker)
            self._suppress_auto_hide = False
            self._focus_input()

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.start()

    def _cleanup(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()
