# Transfer Hub 桌面聊天客户端

Ubuntu 24.04 可用的 PyQt6 对话客户端：查看/发送消息、上传文件、双路连接故障切换、系统托盘快捷发送。

## 源码启动

```bash
cd build
./run.sh
```

首次会创建 `.venv` 并安装 `PyQt6`、`requests`。

## 打 deb 包（发给其他电脑）

```bash
cd build
./packaging/make-deb.sh
# 产物：dist/transfer-hub-chat_1.0.7_all.deb
```

对方 Ubuntu 24.04 上安装：

```bash
sudo apt install ./transfer-hub-chat_1.0.7_all.deb
# 或
sudo dpkg -i transfer-hub-chat_1.0.7_all.deb
sudo apt-get install -f   # 若缺依赖则自动补 python3-pyqt6 等
```

安装后从应用菜单打开「Transfer Hub 对话」，或运行 `transfer-hub-chat`。  
包为 `Architecture: all`，依赖系统 `python3-pyqt6` / `python3-requests`，amd64 与 arm64 通用。

## 托盘（GNOME）

若任务栏托盘图标不显示，可安装：

```bash
sudo apt install libayatana-appindicator3-1
```

## 默认连接

1. `192.168.1.5:12002`
2. `100.97.133.46:12002`

启动时对第 1 路做 TCP 探测（最多 3 次），失败则切第 2 路；两路皆失败则报错。可在窗口齿轮设置中修改（写入 `~/.config/transfer-hub-chat/config.json`）。
