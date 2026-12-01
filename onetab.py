"""평소 쓰는 브라우저에서 탭 하나를 재사용해 주소를 연다.

내 PC 안에서만 열리는 '연결 탭'이 글을 볼 탭을 하나 만들고 그 주소만 바꾼다.
브라우저는 사용자 클릭 없이 새 탭을 못 열게 하므로, 처음 한 번 버튼을 눌러야 한다.
단독 브라우저(solo)는 전용 프로필로 뜨는 별도 창이라 버튼 없이 바로 연다.
"""
import json
import secrets
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cdp import find_chrome
from paths import ROOT

SOLO_PROFILE = ROOT / ".reader_profile"


def launch_solo(url):
    """자동화 연결 없이, 전용 프로필의 일반 Chrome 창을 띄운다."""
    SOLO_PROFILE.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([find_chrome(), f"--user-data-dir={SOLO_PROFILE}", "--no-first-run",
                      "--no-default-browser-check", "--disable-popup-blocking", url],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>인덱스 연결</title>
<style>body{font:16px sans-serif;max-width:560px;margin:12vh auto;padding:0 16px}
button{font-size:18px;padding:12px 24px;cursor:pointer}</style>
<h2>인덱스 뷰어 연결 탭</h2>
<p>아래 버튼을 한 번 누르면 글을 볼 탭이 열립니다. 이 탭은 닫지 마세요.</p>
<button id="go">글 볼 탭 열기</button><p id="msg"></p>
<script>
const SOLO = __SOLO__;
let w = null, pending = null, errors = 0;
const msg = t => document.getElementById('msg').textContent = t;
const state = ok => fetch('state?ok=' + (ok ? 1 : 0)).catch(() => {});
const alive = () => w && !w.closed;
document.getElementById('go').onclick = () => {
  w = window.open(pending || 'about:blank', 'index_viewer_tab');
  if (w) { pending = null; msg('연결됨'); } else msg('팝업이 차단되었습니다.');
  state(alive());
};
const es = new EventSource('events');
es.onmessage = async e => {
  const {seq, url} = JSON.parse(e.data);
  errors = 0;
  // 먼저 수신을 확인한다. 다른 연결 탭이 이미 처리했으면 열지 않는다.
  const r = await fetch('claim?seq=' + seq).catch(() => null);
  if (!r || !r.ok) return;
  if (SOLO && !alive()) {
    w = window.open(url, 'index_viewer_tab');
    if (w) { msg('연결됨'); state(true); return; }
  }
  if (alive()) { w.location.href = url; msg('연결됨'); state(true); }
  else { pending = url; msg('글 볼 탭이 없습니다. 버튼을 눌러 주세요.'); state(false); }
};
es.onopen = () => errors = 0;
es.onerror = () => {
  msg('인덱스 뷰어와 연결이 끊겼습니다.');
  // 뷰어가 꺼지면 전용 창에 남은 연결 탭을 정리한다 (글 탭은 남김)
  if (SOLO && ++errors >= 3) window.close();
};
</script></html>"""


class OneTab:
    def __init__(self, on_state=lambda ok: None, solo=False):
        self.on_state, self.solo, self.launched = on_state, solo, -60.0
        page = PAGE.replace("__SOLO__", "true" if solo else "false").encode("utf-8")
        self.cond = threading.Condition()
        self.url, self.seq, self.claimed, self.clients = None, 0, 0, 0
        # 다른 웹페이지가 접근하지 못하게 추측할 수 없는 경로를 쓴다
        prefix = f"/{secrets.token_urlsafe(16)}/"
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == prefix:
                    self.reply(200, page)
                elif self.path == prefix + "events":
                    self.events()
                elif self.path.startswith(prefix + "claim?seq="):
                    n = self.path.rpartition("=")[2]
                    with owner.cond:
                        ok = n.isdecimal() and owner.claimed < int(n) == owner.seq
                        if ok:
                            owner.claimed = owner.seq
                    self.reply(200 if ok else 409)
                elif self.path.startswith(prefix + "state?ok="):
                    owner.on_state(self.path.endswith("1"))
                    self.reply(204)
                else:
                    self.reply(404)

            def reply(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with owner.cond:
                    owner.clients += 1
                sent = 0  # 끊긴 연결이 신호를 가로채지 못하게 연결마다 따로 센다
                try:
                    while True:
                        with owner.cond:
                            def new():
                                return owner.seq > max(sent, owner.claimed)
                            owner.cond.wait_for(new, timeout=1)
                            data = b": ping\n\n"
                            if new():
                                sent = owner.seq
                                msg = json.dumps({"seq": sent, "url": owner.url})
                                data = f"data: {msg}\n\n".encode()
                        self.wfile.write(data)
                        self.wfile.flush()
                except OSError:
                    pass  # 연결 탭이 닫힘
                finally:
                    with owner.cond:
                        owner.clients -= 1

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.control_url = f"http://127.0.0.1:{self.server.server_port}{prefix}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def open(self, url):
        with self.cond:
            self.url, self.seq = url, self.seq + 1
            connected = self.clients > 0
            self.cond.notify_all()
        # 뜨는 중에 또 클릭해도 연결 탭을 여러 개 띄우지 않는다
        if connected or time.monotonic() - self.launched < 5:
            return
        self.launched = time.monotonic()
        if self.solo:
            launch_solo(self.control_url)
        else:
            webbrowser.open(self.control_url)
            self.on_state(False)
