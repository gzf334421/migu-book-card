# 咪咕书香

咪咕书香兑书卡管理页，独立运行的 Flask 应用，自带移动端适配的前端页面、Flask API 和书香登录/书卡/续期后端。

> 非官方个人工具，与咪咕官方无关。书香接口可能调整，请使用自己的账号并自行评估风险。

## 功能

- 书香手机号 + 短信验证码登录，会话只保存在本机
- 多账号管理，支持按手机号筛选，输入完整 11 位手机号自动选中
- 查看每张兑书卡的有效期、剩余天数、权益点和可续期状态
- 单卡续期、续期当前账号、一键续期全部账号书卡
- 定时检查并按间隔自动续期，可设置 1/3/6/12/24 小时
- 桌面端表格与手机端卡片式布局
- 自动检查、手动续期都先经过可续期校验，不绕过书香官方状态

## Android 版

`android/` 是 Kotlin 原生实现，功能与 Web 版一致，不需要跑 Flask。安装包见 Release，最低 Android 8.0。

自动续期走 JobScheduler，最小间隔 15 分钟，Doze 下会被推迟。

## 桌面版（EXE）

`desktop.py` 是桌面启动器，打包成单文件 `咪咕书香.exe`，双击运行，不需要 Python 环境。Windows 10/11 x64，安装包见 Release。

启动后自动打开浏览器，并在托盘常驻；托盘菜单可以打开界面、打开数据目录、退出。重复双击只会切回已有窗口，不会起第二个实例。

数据存在 exe 同目录的 `data\migu-book\`，迁移时把整个 `data` 目录搬过去即可。因此不要把 exe 放到 `Program Files` 这类只读目录。

自行打包：

```powershell
pip install -r requirements.txt pyinstaller pystray pillow
pyinstaller --onefile --noconsole --name migu-book --icon icon.ico `
  --add-data "templates;templates" --add-data "static;static" --add-data "icon.png;." `
  desktop.py
```

## 项目结构

```text
.
├── app.py                  # Flask 入口与 API 路由
├── migu_book.py            # 书香登录、书卡、续期与本地存储
├── runtime_paths.py        # 数据目录与版本号
├── desktop.py              # 桌面版启动器（打包 exe 用）
├── icon.png                # 托盘图标
├── icon.ico                # exe 图标
├── requirements.txt
├── templates/
│   └── index.html          # 页面模板
├── static/
│   ├── base.css            # 基础布局、按钮、表单、开关
│   ├── migu-book.css       # 书香页面样式与移动端适配
│   └── migu-book.js        # 页面交互与接口调用
├── android/                # Android 原生版（Kotlin）
├── .gitignore
└── README.md
```

`data/` 为运行时目录，首次保存账号时自动创建，已被 `.gitignore` 忽略。

## 本地运行

要求 Python 3.10+。

```bash
python -m venv .venv
```

Windows：

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
python app.py --port 8080
```

macOS / Linux：

```bash
source .venv/bin/activate
pip install -r requirements.txt
python app.py --port 8080
```

打开 <http://127.0.0.1:8080>。

### 自定义端口

`--port` 优先于环境变量 `PORT`；两者都不传时自动选择空闲端口。

```bash
python app.py --port 8080       # 指定端口
python app.py --port 0          # 自动分配空闲端口
python app.py --host 0.0.0.0 --port 9000   # 局域网访问
```

也可以使用环境变量：

```powershell
$env:PORT = "8080"
python app.py
```

生产环境可使用 Waitress：

```bash
waitress-serve --listen=127.0.0.1:8080 app:app
```

## 配置

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `--port` / `PORT` | 自动分配 | 监听端口，支持任意空闲端口；命令行优先 |
| `--host` / `HOST` | `127.0.0.1` | 监听地址；局域网访问用 `0.0.0.0` |
| `MIGU_BOOK_DATA_DIR` | `./data` | 账号与会话数据目录 |

账号文件位于 `MIGU_BOOK_DATA_DIR/migu-book/accounts.json`，包含书香登录票据，请勿提交到 Git、网盘或公开环境。应用会尽量将文件权限设置为 `0600`；部署时仍建议限制目录访问权限。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 管理页面 |
| `GET` | `/healthz` | 健康检查 |
| `GET` | `/api/migu-book/status` | 账号、书卡汇总与自动续期设置 |
| `POST` | `/api/migu-book/send-code` | 发送书香短信验证码 |
| `POST` | `/api/migu-book/login` | 登录并保存会话 |
| `POST` | `/api/migu-book/accounts/<id>/logout` | 移除本地账号 |
| `GET` | `/api/migu-book/accounts/<id>/cards` | 拉取账号书卡 |
| `POST` | `/api/migu-book/accounts/<id>/renew` | 续期指定卡或当前账号 |
| `POST` | `/api/migu-book/renew-all` | 续期全部账号 |
| `POST` | `/api/migu-book/check` | 立即检查并续期可续期书卡 |
| `POST` | `/api/migu-book/settings` | 更新自动检查设置 |

`renew` 可传 `{"card_ids": ["..."]}`；不传时续期当前账号全部可续期书卡。`renew-all` 可传 `{"account_ids": ["..."]}`。

## 时间字段

页面按书香上游字段展示：

- `生效`：`createTime`，发卡下发时间
- `有效期至`：`exchangeCardEffectiveTime`，当前书卡的到期时间
- `预计下次续期有效期可至`：`delayTime`，下次续期可以续到的时间

不可续期的书卡不会提交续期。
