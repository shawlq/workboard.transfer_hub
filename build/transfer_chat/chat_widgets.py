from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PyQt6.QtCore import (
    QByteArray,
    QBuffer,
    QEvent,
    QIODevice,
    QObject,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QAction, QGuiApplication, QImage, QKeyEvent, QKeySequence, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from transfer_chat.api import ApiClient, ApiError

ACCENT = "#0f6e56"
BG = "#f3f1ec"
PANEL = "#fffdf9"
USER_BUBBLE = "#d9f5e8"
AGENT_BUBBLE = "#ffffff"


class PendingImagesBar(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._items: list[dict[str, Any]] = []
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self.setVisible(False)

    def clear(self) -> None:
        self._items.clear()
        self._rebuild()

    def add_image(self, data: bytes, mime: str = "image/png", name: str = "paste.png") -> None:
        self._items.append({"data": data, "mime": mime, "name": name})
        self._rebuild()

    def items(self) -> list[dict[str, Any]]:
        return list(self._items)

    def _rebuild(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        for idx, it in enumerate(self._items):
            frame = QFrame()
            frame.setStyleSheet(
                "QFrame { background: #e8f2ee; border: 1px solid #b7d7cb; border-radius: 6px; }"
            )
            hl = QHBoxLayout(frame)
            hl.setContentsMargins(4, 4, 4, 4)
            thumb = QLabel()
            img = QImage.fromData(QByteArray(it["data"]))
            if not img.isNull():
                pix = QPixmap.fromImage(img).scaled(
                    48,
                    48,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                thumb.setPixmap(pix)
            else:
                thumb.setText("图")
            hl.addWidget(thumb)
            btn = QToolButton()
            btn.setText("×")
            btn.setToolTip("移除")
            btn.clicked.connect(lambda _checked=False, i=idx: self._remove(i))
            hl.addWidget(btn)
            self._layout.addWidget(frame)
        self._layout.addStretch(1)
        self.setVisible(bool(self._items))
        self.changed.emit()

    def _remove(self, index: int) -> None:
        if 0 <= index < len(self._items):
            self._items.pop(index)
            self._rebuild()


class _ImageReplyHandler(QObject):
    """Keep reply callbacks alive on a shared QNetworkAccessManager.

    Creating one QNetworkAccessManager per bubble and wiring plain Python
    closures to reply.finished segfaults under PyQt6 when several images
    finish around the same time.
    """

    def __init__(
        self,
        reply: QNetworkReply,
        label: QLabel,
        path: str,
        bubble: "MessageBubble",
        cache: dict[str, QPixmap],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._reply = reply
        self._label = label
        self._path = path
        self._bubble = bubble
        self._cache = cache
        reply.finished.connect(self._done)

    @pyqtSlot()
    def _done(self) -> None:
        reply = self._reply
        label = self._label
        try:
            if label is None:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                label.setText("(图片加载失败)")
                return
            data = reply.readAll()
            img = QImage.fromData(data)
            if img.isNull():
                label.setText("(无法解码图片)")
                return
            pix = QPixmap.fromImage(img).scaled(
                360,
                360,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._cache[self._path] = pix
            label.setPixmap(pix)
            label.setCursor(Qt.CursorShape.PointingHandCursor)
            path = self._path
            bubble = self._bubble

            def on_click(_event) -> None:
                bubble.open_path_requested.emit(path)

            label.mousePressEvent = on_click  # type: ignore[method-assign]
        finally:
            reply.deleteLater()
            self.deleteLater()


class MessageBubble(QFrame):
    delete_requested = pyqtSignal(str)
    open_path_requested = pyqtSignal(str)

    def __init__(
        self,
        msg: dict[str, Any],
        api: ApiClient,
        parent: QWidget | None = None,
        *,
        nam: QNetworkAccessManager | None = None,
        pixmap_cache: dict[str, QPixmap] | None = None,
    ):
        super().__init__(parent)
        self.msg = msg
        self.api = api
        self._nam = nam
        self._pixmap_cache = pixmap_cache if pixmap_cache is not None else {}
        self._image_handlers: list[_ImageReplyHandler] = []
        role = (msg.get("role") or "user").lower()
        is_user = role != "agent"
        kind = (msg.get("kind") or "text").lower()

        self.setObjectName("bubble")
        self.setStyleSheet(
            f"""
            QFrame#bubble {{
                background: {USER_BUBBLE if is_user else AGENT_BUBBLE};
                border: 1px solid {'#9ed4bf' if is_user else '#e2e0d8'};
                border-radius: 12px;
            }}
            QLabel#meta {{ color: #6a7772; font-size: 11px; }}
            QLabel#body {{ color: #1a2421; font-size: 13px; }}
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        meta = QLabel(f"{'我' if is_user else 'Agent'}  ·  {msg.get('created_at') or ''}")
        meta.setObjectName("meta")
        layout.addWidget(meta)

        if kind == "image" and msg.get("path"):
            img_label = QLabel("加载图片…")
            img_label.setMinimumHeight(80)
            layout.addWidget(img_label)
            self._load_image(str(msg["path"]), img_label)
            if msg.get("text"):
                body = QLabel(str(msg["text"]))
                body.setObjectName("body")
                body.setWordWrap(True)
                body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                layout.addWidget(body)
        elif kind == "file":
            paths = list(msg.get("paths") or [])
            if msg.get("path") and msg["path"] not in paths:
                paths.insert(0, msg["path"])
            title = QLabel(str(msg.get("text") or "文件"))
            title.setObjectName("body")
            title.setWordWrap(True)
            layout.addWidget(title)
            for p in paths[:20]:
                btn = QPushButton(str(p))
                btn.setStyleSheet(
                    f"border:none;background:transparent;color:{ACCENT};text-align:left;"
                )
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, path=str(p): self.open_path_requested.emit(path))
                layout.addWidget(btn)
        else:
            body = QLabel(str(msg.get("text") or ""))
            body.setObjectName("body")
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(body)

        ops = QHBoxLayout()
        ops.addStretch(1)
        if kind in ("text", "image") and msg.get("text"):
            copy_btn = QToolButton()
            copy_btn.setText("复制")
            copy_btn.clicked.connect(self._copy_text)
            ops.addWidget(copy_btn)
        if msg.get("id"):
            del_btn = QToolButton()
            del_btn.setText("删除")
            del_btn.clicked.connect(lambda: self.delete_requested.emit(str(msg["id"])))
            ops.addWidget(del_btn)
        layout.addLayout(ops)

        self.setMaximumWidth(520)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)

    def _copy_text(self) -> None:
        QGuiApplication.clipboard().setText(str(self.msg.get("text") or ""))

    def _load_image(self, path: str, label: QLabel) -> None:
        cached = self._pixmap_cache.get(path)
        if cached is not None and not cached.isNull():
            label.setPixmap(cached)
            label.setCursor(Qt.CursorShape.PointingHandCursor)

            def on_click(_event) -> None:
                self.open_path_requested.emit(path)

            label.mousePressEvent = on_click  # type: ignore[method-assign]
            return
        try:
            url = self.api.raw_url(path)
        except ApiError:
            label.setText("(图片不可用)")
            return
        nam = self._nam
        if nam is None:
            nam = QNetworkAccessManager(self)
            self._nam = nam
        reply = nam.get(QNetworkRequest(QUrl(url)))
        handler = _ImageReplyHandler(
            reply, label, path, self, self._pixmap_cache, parent=self
        )
        self._image_handlers.append(handler)


class ChatListWidget(QScrollArea):
    delete_requested = pyqtSignal(str)
    open_path_requested = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(f"QScrollArea {{ background: {BG}; border: none; }}")
        self._container = QWidget()
        self._container.setStyleSheet(f"background: {BG};")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(12, 12, 12, 12)
        self._layout.setSpacing(10)
        self._layout.addStretch(1)
        self.setWidget(self._container)
        self._api: ApiClient | None = None
        # One NAM for all bubbles — per-bubble managers segfault with concurrent images.
        self._nam = QNetworkAccessManager(self)
        self._pixmap_cache: dict[str, QPixmap] = {}
        self._fingerprint: tuple[str, ...] = ()

        self._jump_btn = QToolButton(self)
        self._jump_btn.setText("↓")
        self._jump_btn.setToolTip("回到最新消息")
        self._jump_btn.setFixedSize(36, 36)
        self._jump_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._jump_btn.setStyleSheet(
            f"""
            QToolButton {{
                background: white;
                color: {ACCENT};
                border: 1px solid #d5d2c8;
                border-radius: 18px;
                font-size: 16px;
                font-weight: 700;
            }}
            QToolButton:hover {{
                background: #e8f2ee;
                border-color: #b7d7cb;
            }}
            """
        )
        self._jump_btn.clicked.connect(self.scroll_to_bottom)
        self._jump_btn.hide()
        self.verticalScrollBar().valueChanged.connect(self._update_jump_btn)
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._update_jump_btn())

    def set_api(self, api: ApiClient) -> None:
        self._api = api

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_jump_btn()

    def _place_jump_btn(self) -> None:
        margin = 14
        sb = self.verticalScrollBar()
        sb_w = sb.width() if sb.isVisible() else 0
        x = max(0, self.width() - self._jump_btn.width() - margin - sb_w)
        y = max(0, self.height() - self._jump_btn.height() - margin)
        self._jump_btn.move(x, y)
        self._jump_btn.raise_()

    def near_bottom(self, threshold: int = 48) -> bool:
        bar = self.verticalScrollBar()
        if bar.maximum() <= 0:
            return True
        return bar.value() >= bar.maximum() - threshold

    def _update_jump_btn(self, *_args) -> None:
        show = self._fingerprint and not self.near_bottom()
        self._jump_btn.setVisible(show)
        if show:
            self._place_jump_btn()

    def scroll_to_bottom(self) -> None:
        self._jump_btn.hide()
        self._scroll_bottom_now()
        # Layout / image loads can grow height after the first pass.
        QTimer.singleShot(0, self._scroll_bottom_now)
        QTimer.singleShot(80, self._scroll_bottom_now)
        QTimer.singleShot(250, self._scroll_bottom_now)

    def _scroll_bottom_now(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
        if self.near_bottom():
            self._jump_btn.hide()

    def set_messages(self, messages: list[dict[str, Any]], stick_bottom: bool = True) -> None:
        fingerprint = tuple(str(m.get("id") or "") for m in (messages or []))
        if fingerprint == self._fingerprint:
            # Same messages: do not rebuild widgets (avoids flicker / image reload).
            if stick_bottom:
                self.scroll_to_bottom()
            else:
                self._update_jump_btn()
            return

        was_near_bottom = self.near_bottom()
        self._fingerprint = fingerprint

        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not self._api:
            return
        for msg in messages or []:
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            bubble = MessageBubble(
                msg,
                self._api,
                nam=self._nam,
                pixmap_cache=self._pixmap_cache,
            )
            bubble.delete_requested.connect(self.delete_requested.emit)
            bubble.open_path_requested.connect(self.open_path_requested.emit)
            role = (msg.get("role") or "user").lower()
            if role == "agent":
                hl.addWidget(bubble, 0, Qt.AlignmentFlag.AlignLeft)
                hl.addStretch(1)
            else:
                hl.addStretch(1)
                hl.addWidget(bubble, 0, Qt.AlignmentFlag.AlignRight)
            self._layout.insertWidget(self._layout.count() - 1, row)

        if stick_bottom or was_near_bottom:
            QWidget.updateGeometry(self._container)
            self.scroll_to_bottom()
        else:
            self._update_jump_btn()


class ComposerWidget(QWidget):
    send_requested = pyqtSignal()
    upload_files_requested = pyqtSignal(list, list)

    def __init__(self, parent: QWidget | None = None, *, compact: bool = False):
        super().__init__(parent)
        self.compact = compact
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(6)

        self.pending = PendingImagesBar()
        root.addWidget(self.pending)

        self.input = QTextEdit()
        self.input.setPlaceholderText("输入消息…（Ctrl+Enter 发送，可粘贴截图）")
        self.input.setAcceptRichText(False)
        self.input.setFixedHeight(72 if compact else 96)
        self.input.installEventFilter(self)
        root.addWidget(self.input)

        row = QHBoxLayout()
        self.upload_btn = QToolButton()
        self.upload_btn.setText("上传")
        self.upload_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        act_files = QAction("上传文件…", self)
        act_files.triggered.connect(self._pick_files)
        act_folder = QAction("上传文件夹…", self)
        act_folder.triggered.connect(self._pick_folder)
        menu.addAction(act_files)
        menu.addAction(act_folder)
        self.upload_btn.setMenu(menu)

        self.send_btn = QPushButton("发送")
        self.send_btn.setStyleSheet(
            f"QPushButton {{ background: {ACCENT}; color: white; border: none; "
            f"border-radius: 8px; padding: 8px 16px; font-weight: 600; }}"
            "QPushButton:hover { background: #0c5a46; }"
        )
        self.send_btn.clicked.connect(self.send_requested.emit)

        row.addWidget(self.upload_btn)
        row.addStretch(1)
        row.addWidget(self.send_btn)
        root.addLayout(row)
        self.setStyleSheet(f"background: {PANEL};")

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            ke = event
            if isinstance(ke, QKeyEvent):
                if ke.matches(QKeySequence.StandardKey.Paste):
                    if self.try_paste_image():
                        return True
                if ke.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                    ke.modifiers()
                    & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
                ):
                    self.send_requested.emit()
                    return True
        return super().eventFilter(obj, event)

    def try_paste_image(self) -> bool:
        clip = QGuiApplication.clipboard()
        md = clip.mimeData()
        if md is None:
            return False
        if md.hasImage():
            image = QImage(clip.image())
            if not image.isNull():
                qbuf = QBuffer()
                qbuf.open(QIODevice.OpenModeFlag.WriteOnly)
                image.save(qbuf, "PNG")
                self.pending.add_image(bytes(qbuf.data()), "image/png", "paste.png")
                return True
        if md.hasUrls():
            for url in md.urls():
                if not url.isLocalFile():
                    continue
                p = Path(url.toLocalFile())
                if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"} and p.is_file():
                    ext = p.suffix.lstrip(".").lower().replace("jpg", "jpeg")
                    self.pending.add_image(p.read_bytes(), f"image/{ext}", p.name)
                    return True
        return False

    def text(self) -> str:
        return self.input.toPlainText()

    def clear_all(self) -> None:
        self.input.clear()
        self.pending.clear()

    def _pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择文件")
        if not paths:
            return
        file_paths = [Path(p) for p in paths]
        self.upload_files_requested.emit(file_paths, [p.name for p in file_paths])

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if not folder:
            return
        root = Path(folder)
        file_paths: list[Path] = []
        rels: list[str] = []
        for dirpath, _, filenames in os.walk(root):
            for name in filenames:
                full = Path(dirpath) / name
                if full.is_file():
                    file_paths.append(full)
                    rels.append(str(full.relative_to(root.parent)).replace("\\", "/"))
        if not file_paths:
            QMessageBox.information(self, "上传", "文件夹为空")
            return
        self.upload_files_requested.emit(file_paths, rels)
