"""咪咕书香桌面版启动器：打包成单个 exe 后双击即用。"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

APP_NAME = "咪咕书香"
MUTEX_NAME = "Local\\MiguBookCardDesktop"
ERROR_ALREADY_EXISTS = 183


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resource_dir() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    return Path(bundled) if bundled else _base_dir()


BASE_DIR = _base_dir()
DATA_DIR = BASE_DIR / "data"
APP_DATA = DATA_DIR / "migu-book"
LOG_PATH = APP_DATA / "app.log"
PORT_PATH = APP_DATA / "port.txt"

# runtime_paths 在 import 时读取，必须先于 app 模块设置。
os.environ.setdefault("MIGU_BOOK_DATA_DIR", str(DATA_DIR))


class _Tee:
    def __init__(self, *streams):
        self.streams = [stream for stream in streams if stream is not None]

    def write(self, text):
        for stream in self.streams:
            try:
                stream.write(text)
                stream.flush()
            except Exception:
                pass

    def flush(self):
        for stream in self.streams:
            try:
                stream.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def _prepare_env() -> None:
    APP_DATA.mkdir(parents=True, exist_ok=True)
    log = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = _Tee(log, sys.stdout)
    sys.stderr = _Tee(log, sys.stderr)


def _message(text: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, text, APP_NAME, 0x40)
    except Exception:
        pass


def _acquire_mutex():
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            return None
        return handle
    except Exception:
        return True


def _http_alive(port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout):
            return True
    except OSError:
        return False


def _wait_http(port: int, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _http_alive(port, 0.5):
            return True
        time.sleep(0.15)
    return False


def _open_existing() -> bool:
    try:
        port = int(PORT_PATH.read_text(encoding="utf-8").strip())
    except Exception:
        return False
    if _wait_http(port, 3):
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return True
    return False


def _pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _tray(url: str, web_app) -> None:
    try:
        import pystray
        from PIL import Image
    except Exception:
        traceback.print_exc()
        _message(f"托盘组件不可用，界面已在浏览器中打开。\n关闭本提示后程序继续在后台运行。\n日志：{LOG_PATH}")
        threading.Event().wait()
        return

    image = Image.open(_resource_dir() / "icon.png")
    image.load()

    def open_ui(icon=None, item=None):
        webbrowser.open(url)

    def open_data(icon=None, item=None):
        try:
            os.startfile(str(APP_DATA))
        except Exception:
            traceback.print_exc()

    def quit_app(icon=None, item=None):
        try:
            web_app.service.stop()
        except Exception:
            pass
        try:
            PORT_PATH.unlink()
        except Exception:
            pass
        if icon is not None:
            icon.stop()

    icon = pystray.Icon(
        "migu-book",
        image,
        f"{APP_NAME} · 兑书卡管理",
        pystray.Menu(
            pystray.MenuItem("打开界面", open_ui, default=True),
            pystray.MenuItem("打开数据目录", open_data),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", quit_app),
        ),
    )
    try:
        icon.run()
    except Exception:
        traceback.print_exc()
        _message(f"托盘图标启动失败，界面已在浏览器中打开。\n日志：{LOG_PATH}")
        threading.Event().wait()


def _run() -> int:
    import app as web_app
    from waitress import serve

    resources = _resource_dir()
    web_app.app.template_folder = str(resources / "templates")
    web_app.app.static_folder = str(resources / "static")

    port = _pick_port()
    url = f"http://127.0.0.1:{port}/"
    PORT_PATH.write_text(str(port), encoding="utf-8")

    def serve_http():
        try:
            serve(web_app.app, host="127.0.0.1", port=port, threads=8)
        except Exception:
            traceback.print_exc()

    threading.Thread(target=serve_http, name="migu-book-http", daemon=True).start()

    if not _wait_http(port, 20):
        raise RuntimeError("本地服务未能在 20 秒内启动")

    print(f"[desktop] listening {url}")
    webbrowser.open(url)
    _tray(url, web_app)
    return 0


def main() -> int:
    _prepare_env()
    handle = _acquire_mutex()
    if handle is None:
        if _open_existing():
            return 0
        _message("咪咕书香已在运行，请在任务栏通知区域找到它的图标。")
        return 0
    try:
        return _run()
    except Exception:
        traceback.print_exc()
        _message(f"启动失败，详情见：\n{LOG_PATH}")
        return 1


if __name__ == "__main__":
    sys.exit(main())