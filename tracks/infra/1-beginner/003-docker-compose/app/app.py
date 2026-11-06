"""Tiny service that depends on Postgres and Redis. Standard library only.

GET /health -> 200 if it can open a TCP connection to both, else 503.
"""

import json
import os
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse


def reachable(url, default_port):
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname, u.port or default_port), timeout=1):
            return "up"
    except (OSError, TypeError):
        return "down"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_response(404)
            body = {"error": "not found"}
        else:
            body = {
                "db": reachable(os.getenv("DATABASE_URL", ""), 5432),
                "redis": reachable(os.getenv("REDIS_URL", ""), 6379),
            }
            ok = body["db"] == body["redis"] == "up"
            body["status"] = "ok" if ok else "degraded"
            self.send_response(200 if ok else 503)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"listening on :{port}", flush=True)
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
