# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2 static checks for the installable offline app (PWA): the web
# app manifest, the icons, the service worker's cached file list, and what the local server serves.
import json
import pathlib
import re
import struct
import sys
import threading
import unittest
import urllib.request

APP = pathlib.Path(__file__).resolve().parents[1]
WEB = APP / "web"
sys.path.insert(0, str(APP))
from s2r import server  # noqa: E402


def png_size(path):
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    return struct.unpack(">II", head[16:24])


def shell_list():
    src = (WEB / "sw.js").read_text()
    block = re.search(r"const SHELL = \[(.*?)\];", src, re.S).group(1)
    return re.findall(r'"([^"]+)"', block)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.m = json.loads((WEB / "manifest.webmanifest").read_text())

    def test_required_fields_for_install(self):
        for k in ("name", "short_name", "start_url", "scope", "display", "icons", "background_color", "theme_color", "id"):
            self.assertIn(k, self.m)
        self.assertIn(self.m["display"], ("standalone", "fullscreen", "minimal-ui"))
        self.assertLessEqual(len(self.m["short_name"]), 15)

    def test_icons_exist_with_declared_sizes(self):
        purposes = set()
        for icon in self.m["icons"]:
            w, h = png_size(WEB / icon["src"])
            self.assertEqual(f"{w}x{h}", icon["sizes"], icon["src"])
            self.assertEqual(icon["type"], "image/png")
            purposes.add((icon["sizes"], icon.get("purpose", "any")))
        self.assertTrue({("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= purposes)

    def test_page_links_manifest_and_theme(self):
        html = (WEB / "index.html").read_text()
        self.assertIn('<link rel="manifest" href="manifest.webmanifest">', html)
        self.assertIn('name="theme-color"', html)
        self.assertIn("worker-src 'self'", html)


class ServiceWorkerTests(unittest.TestCase):
    def test_shell_matches_what_the_server_serves(self):
        served = {v for v in server.ALLOWED.values()} | {"node.manifest.json"}
        shell = set(shell_list())
        self.assertIn("./", shell)
        self.assertEqual(shell - {"./"}, served - {"sw.js"}, "sw.js SHELL and server.ALLOWED disagree")

    def test_version_is_set_and_only_same_origin_get_is_handled(self):
        src = (WEB / "sw.js").read_text()
        self.assertRegex(src, r'const VERSION = "s2r-shell-[0-9][^"]*";')
        self.assertIn('request.method !== "GET" || url.origin !== self.location.origin', src)
        self.assertNotRegex(src, r"https?://")  # no outside URLs


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server(0)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_pwa_files_served_with_types_and_csp(self):
        want = {"/sw.js": "text/javascript", "/manifest.webmanifest": "application/manifest+json",
                "/icons/icon-192.png": "image/png", "/vault.mjs": "text/javascript"}
        for path, ctype in want.items():
            with urllib.request.urlopen(self.base + path) as r:
                self.assertTrue(r.headers["Content-Type"].startswith(ctype), path)
                self.assertIn("worker-src 'self'", r.headers["Content-Security-Policy"])
                self.assertIn("manifest-src 'self'", r.headers["Content-Security-Policy"])

    def test_unlisted_paths_still_404(self):
        for path in ("/icons/", "/icons/../s2r/cli.py", "/tools/make_icons.py", "/sw.js.map"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.base + path)
            self.assertEqual(e.exception.code, 404, path)


if __name__ == "__main__":
    unittest.main()
