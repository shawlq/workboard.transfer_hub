#!/usr/bin/env bash
# Build a .deb for Ubuntu 24.04+ (Architecture: all; depends on system PyQt6).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKG_NAME="transfer-hub-chat"
VERSION="${VERSION:-1.0.8}"
ARCH="all"
DIST="$ROOT/dist"
STAGE="$DIST/stage"
DEB_ROOT="$STAGE/${PKG_NAME}_${VERSION}_${ARCH}"

rm -rf "$STAGE"
mkdir -p \
  "$DEB_ROOT/DEBIAN" \
  "$DEB_ROOT/usr/bin" \
  "$DEB_ROOT/usr/share/applications" \
  "$DEB_ROOT/usr/share/icons/hicolor/192x192/apps" \
  "$DEB_ROOT/usr/share/transfer-hub-chat" \
  "$DEB_ROOT/usr/share/doc/$PKG_NAME"

# Application payload
cp -a "$ROOT/transfer_chat" "$DEB_ROOT/usr/share/transfer-hub-chat/"
cp -a "$ROOT/client_config.json" "$DEB_ROOT/usr/share/transfer-hub-chat/"
mkdir -p "$DEB_ROOT/usr/share/transfer-hub-chat/assets"
if [[ -f "$ROOT/assets/icon.png" ]]; then
  cp -a "$ROOT/assets/icon.png" "$DEB_ROOT/usr/share/transfer-hub-chat/assets/"
fi
# Drop caches if any
find "$DEB_ROOT/usr/share/transfer-hub-chat" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true

install -m 0755 "$ROOT/packaging/transfer-hub-chat.sh" "$DEB_ROOT/usr/bin/transfer-hub-chat"
install -m 0644 "$ROOT/packaging/transfer-hub-chat.desktop" \
  "$DEB_ROOT/usr/share/applications/transfer-hub-chat.desktop"

if [[ -f "$ROOT/assets/icon.png" ]]; then
  install -m 0644 "$ROOT/assets/icon.png" \
    "$DEB_ROOT/usr/share/icons/hicolor/192x192/apps/transfer-hub-chat.png"
fi

cat > "$DEB_ROOT/usr/share/doc/$PKG_NAME/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: transfer-hub-chat
Copyright: Transfer Hub contributors
License: proprietary
EOF

cat > "$DEB_ROOT/usr/share/doc/$PKG_NAME/README.Debian" <<'EOF'
Transfer Hub 桌面聊天客户端

启动：
  - 应用菜单中的「Transfer Hub 对话」
  - 或命令行：transfer-hub-chat

依赖 Ubuntu 24.04 的 python3-pyqt6 / python3-requests。
托盘图标建议安装：libayatana-appindicator3-1
EOF
gzip -9n -c "$DEB_ROOT/usr/share/doc/$PKG_NAME/README.Debian" \
  > "$DEB_ROOT/usr/share/doc/$PKG_NAME/README.Debian.gz"
rm -f "$DEB_ROOT/usr/share/doc/$PKG_NAME/README.Debian"

SIZE_KB="$(du -sk "$DEB_ROOT" | awk '{print $1}')"

cat > "$DEB_ROOT/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: net
Priority: optional
Architecture: $ARCH
Maintainer: Transfer Hub <transfer-hub@local>
Installed-Size: $SIZE_KB
Depends: python3 (>= 3.10), python3-pyqt6, python3-requests, python3-xlib
Recommends: libayatana-appindicator3-1
Description: Transfer Hub desktop chat client
 PyQt6 chat client for Transfer Hub: messaging, upload, dual-route
 failover, and system-tray quick send. Targets Ubuntu 24.04.
EOF

cat > "$DEB_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
fi
exit 0
EOF
chmod 0755 "$DEB_ROOT/DEBIAN/postinst"

# Ensure scripts are executable; fix ownership for dpkg-deb
chmod 0755 "$DEB_ROOT/usr/bin/transfer-hub-chat"

OUT="$DIST/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group --build "$DEB_ROOT" "$OUT"
echo "Built: $OUT"
dpkg-deb -I "$OUT"
ls -lh "$OUT"
