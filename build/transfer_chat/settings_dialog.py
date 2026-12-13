from __future__ import annotations

from copy import deepcopy
from typing import Any

from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from transfer_chat.hotkey import normalize_hotkey


class SettingsDialog(QDialog):
    def __init__(self, cfg: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setModal(True)
        self.resize(440, 340)
        self._cfg = deepcopy(cfg)

        root = QVBoxLayout(self)
        tip = QLabel("最多配置 2 路连接。启动时优先探测第 1 路（TCP×3），失败再切第 2 路。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #5c6b66;")
        root.addWidget(tip)

        self._rows: list[dict[str, Any]] = []
        for i in range(2):
            box = QWidget()
            form = QFormLayout(box)
            form.setContentsMargins(0, 8, 0, 8)
            enabled = QCheckBox(f"启用 {i + 1} 路")
            host = QLineEdit()
            port = QSpinBox()
            port.setRange(1, 65535)
            port.setValue(12002)
            form.addRow(enabled)
            form.addRow("主机", host)
            form.addRow("端口", port)
            root.addWidget(box)
            self._rows.append({"enabled": enabled, "host": host, "port": port})

        routes = list(self._cfg.get("routes") or [])
        for i, row in enumerate(self._rows):
            if i < len(routes):
                item = routes[i]
                row["enabled"].setChecked(bool(item.get("enabled", True)))
                row["host"].setText(str(item.get("host") or ""))
                try:
                    row["port"].setValue(int(item.get("port") or 12002))
                except (TypeError, ValueError):
                    row["port"].setValue(12002)
            else:
                row["enabled"].setChecked(i == 0)
                row["host"].setText("192.168.1.5" if i == 0 else "100.97.133.46")
                row["port"].setValue(12002)

        hotkey_box = QWidget()
        hotkey_form = QFormLayout(hotkey_box)
        hotkey_form.setContentsMargins(0, 8, 0, 8)
        hotkey_tip = QLabel(
            "快捷发送热键（全局，默认 Ctrl+Shift+Z）。点击下方框后按下组合键。"
        )
        hotkey_tip.setWordWrap(True)
        hotkey_tip.setStyleSheet("color: #5c6b66;")
        root.addWidget(hotkey_tip)
        self.hotkey_edit = QKeySequenceEdit()
        self.hotkey_edit.setKeySequence(
            QKeySequence(normalize_hotkey(str(self._cfg.get("quick_hotkey") or "Ctrl+Shift+Z")))
        )
        hotkey_form.addRow("快捷发送", self.hotkey_edit)
        root.addWidget(hotkey_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def result_config(self) -> dict[str, Any]:
        cfg = deepcopy(self._cfg)
        routes = []
        for row in self._rows:
            host = row["host"].text().strip()
            port = int(row["port"].value())
            enabled = bool(row["enabled"].isChecked())
            if host:
                routes.append({"host": host, "port": port, "enabled": enabled})
        if not routes:
            routes = [{"host": "192.168.1.5", "port": 12002, "enabled": True}]
        cfg["routes"] = routes[:2]
        seq = self.hotkey_edit.keySequence()
        cfg["quick_hotkey"] = normalize_hotkey(
            seq.toString(QKeySequence.SequenceFormat.PortableText)
        )
        return cfg
