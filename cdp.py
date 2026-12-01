"""설치된 Chrome을 DevTools 프로토콜로 직접 제어하는 최소 클라이언트."""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import websocket

CHROME_CANDIDATES = [
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
]


class CDPError(RuntimeError):
    pass


def find_chrome():
    for c in CHROME_CANDIDATES:
        p = os.path.expandvars(c)
        if os.path.exists(p):
            return p
    raise CDPError("Chrome/Edge를 찾지 못했습니다.")


class Browser:
    def __init__(self, profile_dir, width=1400, height=900, scale=2):
        self.width, self.height, self.scale = width, height, scale
        self._id = 0
        self.ws = None
        profile = Path(profile_dir).resolve()
        profile.mkdir(parents=True, exist_ok=True)
        port_file = profile / "DevToolsActivePort"
        try:
            port_file.unlink(missing_ok=True)
        except PermissionError:
            raise CDPError("이전 캡처용 Chrome이 아직 실행 중입니다. 닫고 다시 시도하세요.")
        args = [
            find_chrome(),
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height + 100}",
            "--no-first-run",
            "--no-default-browser-check",
            # 창이 가려져도 렌더링이 멈추지 않게 함
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
        ]
        self.proc = subprocess.Popen(args + ["about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self._connect(port_file)
        except Exception:
            self.close()
            raise

    def _connect(self, port_file):
        deadline = time.time() + 20
        port = None
        while time.time() < deadline and port is None:
            try:
                port = int(port_file.read_text().splitlines()[0])
            except (OSError, IndexError, ValueError):
                time.sleep(0.1)
        if port is None:
            raise CDPError("Chrome 연결 실패. 이전 캡처용 Chrome 창이 떠 있으면 닫고 다시 시도하세요.")
        target = None
        while time.time() < deadline and target is None:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as r:
                target = next((t for t in json.load(r) if t["type"] == "page"), None)
            if target is None:
                time.sleep(0.1)
        if target is None:
            raise CDPError("Chrome 탭을 찾지 못했습니다.")
        self.ws = websocket.create_connection(
            target["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)
        self.call("Page.enable")
        self.call("Network.enable")
        self.call("Emulation.setDeviceMetricsOverride", width=self.width, height=self.height,
                  deviceScaleFactor=self.scale, mobile=False)

    def call(self, method, **params):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise CDPError(f"{method}: {msg['error'].get('message')}")
                return msg["result"]
            if msg.get("method") == "Page.javascriptDialogOpening":
                # 대화상자가 뜨면 페이지가 멈추므로 닫는다
                self._id += 1
                self.ws.send(json.dumps({"id": self._id, "method": "Page.handleJavaScriptDialog",
                                         "params": {"accept": False}}))

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr,
                      awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise CDPError(d.get("exception", {}).get("description") or d.get("text"))
        return r["result"].get("value")

    def wait(self, expr, timeout=15):
        """expr이 참이 될 때까지 대기. 시간이 지나면 False."""
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.js(f"!!({expr})"):
                    return True
            except CDPError:
                pass  # 페이지 전환 중
            time.sleep(0.15)
        return False

    def goto(self, url, timeout=30):
        """이동 후 HTTP 상태 코드를 돌려준다."""
        self.js("window.__cap_old_doc = true")
        r = self.call("Page.navigate", url=url)
        if r.get("errorText"):
            raise CDPError(f"이동 실패 {url}: {r['errorText']}")
        if not self.wait("!window.__cap_old_doc && document.readyState !== 'loading'", timeout):
            raise CDPError(f"이동 시간 초과: {url}")
        return self.js("performance.getEntriesByType('navigation')[0]?.responseStatus || 0")

    def close(self):
        try:
            if self.ws:
                self.call("Browser.close")
        except Exception:
            pass
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
