# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Serves the static web UI on 127.0.0.1 only. The server has no API
# and stores nothing: the browser keeps the plans in its own localStorage. Beta 0.2 adds the PWA files
# (web app manifest, service worker, icons); 127.0.0.1 counts as a secure context for service workers.
import http.server
import socketserver

from .paths import NODE_MANIFEST, WEB_DIR

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'none'; "
       "frame-ancestors 'none'; base-uri 'none'")
ALLOWED = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js",
           "/core.mjs": "core.mjs", "/vault.mjs": "vault.mjs", "/share.mjs": "share.mjs", "/keepsake.mjs": "keepsake.mjs", "/i18n.mjs": "i18n.mjs", "/style.css": "style.css",
           "/i18n/en.json": "i18n/en.json", "/i18n/es.json": "i18n/es.json",
           "/sw.js": "sw.js", "/manifest.webmanifest": "manifest.webmanifest",
           "/manifest.es.webmanifest": "manifest.es.webmanifest",
           "/icons/icon-192.png": "icons/icon-192.png", "/icons/icon-512.png": "icons/icon-512.png",
           "/icons/icon-maskable-512.png": "icons/icon-maskable-512.png"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json",
         ".png": "image/png"}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "screen-to-room"
    sys_version = ""

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/node.manifest.json":
            f = NODE_MANIFEST
        elif path in ALLOWED:
            f = WEB_DIR / ALLOWED[path]
        else:
            self.send_error(404)
            return
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES[f.suffix])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # no request logging
        pass


class Server(socketserver.TCPServer):
    allow_reuse_address = True


def make_server(port=8765):
    return Server(("127.0.0.1", port), Handler)
