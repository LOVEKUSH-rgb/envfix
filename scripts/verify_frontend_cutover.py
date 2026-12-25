from __future__ import annotations

import hashlib
import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def fetch_static(root: Path, path: str = "/") -> bytes:
    handler = partial(QuietStaticHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}{path}", timeout=5) as response:
            if response.status != 200:
                raise RuntimeError(f"{root} returned HTTP {response.status} for {path}")
            return response.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    react_root = ROOT / "frontend" / "dist"
    react_index = react_root / "index.html"
    legacy_root = ROOT / "envfix-web"
    legacy_index = legacy_root / "index.html"
    launcher = (ROOT / "scripts" / "start-local.ps1").read_text(encoding="utf-8")
    require(react_index.is_file(), "React production build is missing frontend/dist/index.html.")
    require(legacy_index.is_file(), "Legacy production entry point envfix-web/index.html is missing.")

    legacy_before = hashlib.sha256(legacy_index.read_bytes()).hexdigest()
    react_html = fetch_static(react_root).decode("utf-8")
    require('id="root"' in react_html, "React build does not contain its application root.")
    require("Your AI workspace" in react_html, "React build title marker was not found.")

    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', react_html)
    require(bool(assets), "React build does not reference fingerprinted static assets.")
    for asset in assets:
        asset_path = react_root / asset.lstrip("/")
        require(asset_path.is_file(), f"React build asset is missing: {asset}")
        require(bool(fetch_static(react_root, asset)), f"React build asset is empty: {asset}")

    legacy_html = fetch_static(legacy_root).decode("utf-8")
    require("Developer environment reliability" in legacy_html, "Legacy page marker was not found.")
    require("API_BASE" in legacy_html, "Legacy API configuration marker was not found.")

    # Re-serving the legacy root after the React preview is the rollback rehearsal.
    rollback_html = fetch_static(legacy_root).decode("utf-8")
    require("Developer environment reliability" in rollback_html, "Legacy rollback root could not be served.")
    legacy_after = hashlib.sha256(legacy_index.read_bytes()).hexdigest()
    require(legacy_before == legacy_after, "The rehearsal modified the legacy production entry point.")

    require('$frontendPath=Join-Path $repoRoot "envfix-web"' in launcher,
            "The Windows launcher no longer selects the legacy production root.")
    require("WorkingDirectory $frontendPath" in launcher,
            "The Windows launcher no longer serves from its selected web root.")
    require("frontend/dist" not in launcher,
            "The Windows launcher was unexpectedly switched to the React build.")

    print("[PASS] React production index and fingerprinted assets are served.")
    print("[PASS] Existing legacy web entry point is served before and after the React preview.")
    print("[PASS] Legacy production entry point remains byte-for-byte unchanged.")
    print("[PASS] Windows local launcher still selects envfix-web; no production cutover occurred.")
    print("React cutover rehearsal passed. Production switch remains intentionally deferred.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
