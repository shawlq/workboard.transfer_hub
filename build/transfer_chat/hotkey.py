from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QWidget

# X11 modifier masks commonly combined with NumLock / CapsLock.
_X_MOD_IGNORES = (0, 0x02, 0x10, 0x12)  # none, CapsLock, NumLock, both


def normalize_hotkey(text: str) -> str:
    seq = QKeySequence(text.strip() if text else "")
    if seq.isEmpty():
        return "Ctrl+Shift+Z"
    return seq.toString(QKeySequence.SequenceFormat.PortableText)


class HotkeyManager(QObject):
    """App-scoped shortcut + optional X11 global grab (works while minimized to tray)."""

    activated = pyqtSignal()

    def __init__(self, host: QWidget, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._host = host
        self._shortcut: QShortcut | None = None
        self._seq = "Ctrl+Shift+Z"
        self._x11_stop: Callable[[], None] | None = None

    @property
    def sequence(self) -> str:
        return self._seq

    def set_sequence(self, text: str) -> str:
        self.clear()
        self._seq = normalize_hotkey(text)
        self._shortcut = QShortcut(QKeySequence(self._seq), self._host)
        self._shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._shortcut.activated.connect(self.activated.emit)
        self._start_x11_global(self._seq)
        return self._seq

    def clear(self) -> None:
        if self._shortcut is not None:
            self._shortcut.setEnabled(False)
            self._shortcut.deleteLater()
            self._shortcut = None
        if self._x11_stop is not None:
            try:
                self._x11_stop()
            except Exception:  # noqa: BLE001
                pass
            self._x11_stop = None

    def _start_x11_global(self, seq_text: str) -> None:
        """Best-effort root grab via python3-xlib (optional dependency)."""
        try:
            from Xlib import XK, X, display
            from Xlib.error import BadAccess
        except Exception:  # noqa: BLE001
            return

        seq = QKeySequence(seq_text)
        if seq.isEmpty() or seq.count() < 1:
            return
        combo = seq[0]
        key = combo.key()
        mods = combo.keyboardModifiers()

        x_mods = 0
        if mods & Qt.KeyboardModifier.ControlModifier:
            x_mods |= X.ControlMask
        if mods & Qt.KeyboardModifier.ShiftModifier:
            x_mods |= X.ShiftMask
        if mods & Qt.KeyboardModifier.AltModifier:
            x_mods |= X.Mod1Mask
        if mods & Qt.KeyboardModifier.MetaModifier:
            x_mods |= X.Mod4Mask

        # Map Qt key to X keysym name from portable text (last token).
        key_name = seq_text.split("+")[-1].strip()
        if not key_name:
            key_name = QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)
            key_name = key_name.split("+")[-1].strip()
        if not key_name:
            return
        if len(key_name) == 1 and key_name.isalpha():
            xk_name = f"XK_{key_name.upper()}"
        else:
            xk_name = f"XK_{key_name}"
        keysym = getattr(XK, xk_name, None)
        if keysym is None:
            keysym = XK.string_to_keysym(key_name) or XK.string_to_keysym(key_name.lower())
        if not keysym:
            return

        try:
            disp = display.Display()
        except Exception:  # noqa: BLE001
            return
        root = disp.screen().root
        keycode = disp.keysym_to_keycode(keysym)
        if not keycode:
            disp.close()
            return

        grabbed = False
        for ignore in _X_MOD_IGNORES:
            try:
                root.grab_key(
                    keycode,
                    x_mods | ignore,
                    True,
                    X.GrabModeAsync,
                    X.GrabModeAsync,
                )
                grabbed = True
            except BadAccess:
                continue
            except Exception:  # noqa: BLE001
                continue
        if not grabbed:
            try:
                disp.close()
            except Exception:  # noqa: BLE001
                pass
            return

        root.change_attributes(event_mask=X.KeyPressMask)
        disp.flush()

        timer = QTimer(self)
        timer.setInterval(40)

        def poll() -> None:
            try:
                while disp.pending_events():
                    ev = disp.next_event()
                    if ev.type == X.KeyPress and getattr(ev, "detail", None) == keycode:
                        # Require our modifiers (ignore lock masks).
                        state = int(getattr(ev, "state", 0)) & ~(0x02 | 0x10)
                        if state == x_mods:
                            self.activated.emit()
            except Exception:  # noqa: BLE001
                timer.stop()

        timer.timeout.connect(poll)
        timer.start()

        def stop() -> None:
            timer.stop()
            for ignore in _X_MOD_IGNORES:
                try:
                    root.ungrab_key(keycode, x_mods | ignore)
                except Exception:  # noqa: BLE001
                    pass
            try:
                disp.flush()
                disp.close()
            except Exception:  # noqa: BLE001
                pass

        self._x11_stop = stop
