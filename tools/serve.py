#!/usr/bin/env python3
"""Локальный сервер для сайта курса.

    python tools/serve.py            # http://127.0.0.1:8088
    python tools/serve.py --open     # то же + открыть браузер
    python tools/serve.py --port 9000

Сервер нужен, чтобы работали localStorage (прогресс), поиск и переходы по разделам.
Файл открывать двойным щелчком (file://) тоже можно, но прогресс в некоторых браузерах
не сохранится.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socket
import socketserver
import sys
import webbrowser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".html": "text/html; charset=utf-8",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:  # компактный лог
        sys.stderr.write("  %s\n" % (fmt % args))


def free_port(start: int) -> int:
    for port in range(start, start + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def main() -> int:
    parser = argparse.ArgumentParser(description="Локальный сервер сайта курса")
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--open", action="store_true", help="открыть браузер")
    args = parser.parse_args()

    if not (SITE / "index.html").exists():
        print("Сайт не собран. Запустите:  python tools/build_site.py")
        return 1

    port = free_port(args.port)
    handler = functools.partial(Handler, directory=str(SITE))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), handler) as httpd:
        url = f"http://127.0.0.1:{port}/"
        print(f"Сайт курса: {url}")
        print("Остановить: Ctrl+C")
        if args.open:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nОстановлено.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
