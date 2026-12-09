#!/usr/bin/env python3
"""Offline desktop launcher for the programmer.

Serves this folder on 127.0.0.1 and opens it in the browser. Chrome or Edge
is required for the cable (Web Serial). No network access is used after start.
"""
import functools
import http.server
import os
import socket
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=HERE)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/index.html"
    print(url)
    webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
