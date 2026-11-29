"""咪咕书香独立版 Flask 入口。"""
from __future__ import annotations

import argparse
import atexit
import os

from flask import Flask, jsonify, render_template, request

from migu_book import MiguBookError, MiguBookService
from runtime_paths import VERSION

app = Flask(__name__)
app.json.ensure_ascii = False

service = MiguBookService()
service.start()
atexit.register(service.stop)


@app.after_request
def disable_api_cache(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(MiguBookError)
def handle_migu_error(error):
    return jsonify(error=str(error), code=error.code), error.status


@app.get("/")
def index():
    return render_template("index.html", version=VERSION)


@app.get("/healthz")
def healthz():
    return jsonify(status="ok", version=VERSION)


@app.get("/api/migu-book/status")
def migu_book_status():
    accounts = service.store.accounts()
    settings = service.store.settings()
    cards = sum(int(item.get("cards_count") or 0) for item in accounts)
    eligible = sum(int(item.get("eligible_count") or 0) for item in accounts)
    expiries = sorted(item.get("next_expiry") for item in accounts if item.get("next_expiry"))
    return jsonify(
        accounts=accounts,
        settings={key: settings.get(key) for key in
                  ("auto_enabled", "interval_minutes", "last_run", "last_result")},
        summary={
            "accounts": len(accounts),
            "active": sum(1 for item in accounts if item.get("status") == "active"),
            "expired": sum(1 for item in accounts if item.get("status") != "active"),
            "cards": cards,
            "eligible": eligible,
            "next_expiry": expiries[0] if expiries else "",
        },
    )


@app.post("/api/migu-book/send-code")
def migu_book_send_code():
    payload = request.get_json(silent=True) or {}
    return jsonify(service.send_code(payload.get("phone")))


@app.post("/api/migu-book/login")
def migu_book_login():
    payload = request.get_json(silent=True) or {}
    account, warning = service.login(payload.get("phone"), payload.get("code"))
    return jsonify(
        account=service.store.public(account),
        warning=warning,
        message="书香账号已登录。" if not warning else "书香账号已登录，但会话校验未通过。",
    )


@app.post("/api/migu-book/accounts/<account_id>/logout")
def migu_book_logout(account_id):
    service.store.delete(account_id)
    return jsonify(message="已移除本地书香账号。")


@app.get("/api/migu-book/accounts/<account_id>/cards")
def migu_book_cards(account_id):
    account = service.cards(account_id)
    return jsonify(account=service.store.public(account), cards=account.get("cards") or [])


@app.post("/api/migu-book/accounts/<account_id>/renew")
def migu_book_renew(account_id):
    payload = request.get_json(silent=True) or {}
    return jsonify(service.renew_account(account_id, payload.get("card_ids")))


@app.post("/api/migu-book/renew-all")
def migu_book_renew_all():
    payload = request.get_json(silent=True) or {}
    return jsonify(service.renew_all(payload.get("account_ids")))


@app.post("/api/migu-book/check")
def migu_book_check():
    return jsonify(service.check_all(auto=False))


@app.post("/api/migu-book/settings")
def migu_book_settings():
    payload = request.get_json(silent=True) or {}
    return jsonify(settings=service.store.update_settings(payload))


def _port(value) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("端口必须是 0-65535 的整数")
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("端口必须在 0-65535 之间")
    return port


def main():
    parser = argparse.ArgumentParser(description="咪咕书香独立版")
    parser.add_argument("-p", "--port", type=_port, default=None,
                        help="监听端口；不传时读取 PORT，仍未设置则自动选择空闲端口")
    parser.add_argument("--host", default=None,
                        help="监听地址；不传时读取 HOST，默认 127.0.0.1")
    args = parser.parse_args()

    host = args.host or os.environ.get("HOST") or "127.0.0.1"
    raw_port = args.port if args.port is not None else os.environ.get("PORT")
    try:
        port = _port(raw_port) if raw_port not in (None, "") else 0
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))
    if port == 0:
        print("未指定端口，正在由系统分配空闲端口；实际地址见下方 Flask 启动日志。")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
