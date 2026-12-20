# Transfer Hub

局域网文件 / 临时消息中转：Pad、手机、PC 用浏览器打开同一页面，即可传文件、中转文本与剪贴板图片。

无鉴权，仅可信局域网（含 Tailscale）使用。默认端口 `12002`。

## 快速操作（给 AI / 运维）

```bash
cd ~/workdir/workboard/apps/transfer_hub
./service.sh start     # 后台启动
./service.sh stop      # 停止
./service.sh restart   # 重启
./service.sh status    # 是否在跑
```

- 日志：`service.log`；PID：`.service.pid`
- 前台调试：`./run.sh`（首次会建 `.venv` 并装依赖）
- 改 `config.json` 后必须 `restart`

访问：

- 本机：`http://127.0.0.1:12002`
- 局域网 / Tailscale：`http://<本机IP>:12002`（启动日志会打印 `192.168.*` / `100.*`）

## 能做什么

| 能力 | 说明 |
|------|------|
| 对话 | 顶部聊天对话框：用户消息靠右、Agent 靠左（Agent 接口已预留，尚未接入）；支持粘贴图、上传文件/文件夹、复制 |
| 文件 | 多文件/文件夹上传（拖拽）、下载、多选 zip、删除；图片与文本预览 |
| 消息 | 临时文本/粘贴图；历史默认保留 50 条；可复制、单删、清空；与对话框共用同一消息流 |
| 存储 | 文件在 `data/uploads/`；消息在 `data/messages.json`（含 `role` / `kind=file`） |

对话面板与下方两栏联动：发送的文本与粘贴图经临时消息 API 写入，可在「临时消息」看到；聊天上传按钮的文件/文件夹只走文件管理（可在「文件管理」看到），对话区会留一条上传记录，但不会进入「临时消息」列表。下一步接入 Agent 时，前端可实现 `dispatchToAgent` / `appendAgentReply`（见 `static/app.js`）。

## 配置 `config.json`

| 字段 | 默认 | 含义 |
|------|------|------|
| `host` | `0.0.0.0` | 监听地址（全网卡） |
| `port` | `12002` | 端口 |
| `upload_dir` | `./data/uploads` | 上传目录 |
| `messages_file` | `./data/messages.json` | 消息 JSON |
| `message_history_limit` | `1000` | 临时消息缓存上限 |
| `max_upload_size_mb` | `2048` | 前端提示用上限 |

## 目录

```
transfer_hub/
├── app/            # FastAPI
├── static/         # 单页前端
├── data/           # uploads + messages.json
├── config.json
├── service.sh      # 后台启停（推荐）
└── run.sh          # 前台运行
```

## 手动启动（一般不必）

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 12002
```
