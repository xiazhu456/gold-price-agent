# -*- coding: utf-8 -*-
"""
server.py —— 本地网页看板入口

启动一个仅监听本机(127.0.0.1)的 HTTP 服务，提供：
  GET  /              -> 看板页面
  GET  /api/status    -> 当前状态（价格/基准/偏离/运行态）
  GET  /api/history   -> 价格历史
  POST /api/start     -> 启动监控
  POST /api/stop      -> 停止监控

浏览器打开 http://127.0.0.1:<WEB_PORT> 即可查看与操作。
"""
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import config
from service import MonitorService

# Windows 控制台默认编码可能不是 UTF-8，统一为 UTF-8 以便中文日志正常显示。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("server")

PUBLIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
INDEX_HTML = os.path.join(PUBLIC_DIR, "index.html")

SERVICE = MonitorService()


class Handler(BaseHTTPRequestHandler):
    server_version = "GoldAgent/1.0"

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, ctype):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/status":
            self._send_json(SERVICE.status())
        elif path == "/api/history":
            self._send_json(SERVICE.history())
        elif path in ("/", "/index.html"):
            self._send_file(INDEX_HTML, "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/start":
            SERVICE.start()
            self._send_json(SERVICE.status())
        elif path == "/api/stop":
            SERVICE.stop()
            self._send_json(SERVICE.status())
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        # 关闭 BaseHTTPRequestHandler 默认的 stderr 请求日志，交给 logging 统一管理。
        pass


def main():
    host = config.WEB_HOST
    port = config.WEB_PORT
    httpd = ThreadingHTTPServer((host, port), Handler)
    logger.info("金价看板已启动：http://%s:%d", host, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        SERVICE.stop()
        httpd.server_close()
        logger.info("看板已退出")


if __name__ == "__main__":
    main()
