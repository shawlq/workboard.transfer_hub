#!/usr/bin/env bash
# Launch Transfer Hub Chat with the distro python that owns python3-pyqt6.
# Clear conda/venv overrides that otherwise make `python3` resolve to a
# environment without system PyQt6 (common crash on developer machines).
set -euo pipefail

unset VIRTUAL_ENV PYTHONHOME CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_SHLVL || true
# Prefer a clean module path: packaged app first, then system site-packages only.
export PYTHONNOUSERSITE=1
export PYTHONPATH="/usr/share/transfer-hub-chat"

PYTHON_BIN="/usr/bin/python3"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3)"
fi

exec "$PYTHON_BIN" -m transfer_chat "$@"
