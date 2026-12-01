"""위키독스와 같은 구조의 로컬 모의 사이트로 검증 (외부 접속 없음)."""
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import crawler
from sites import wikidocs

ROWS = {"1": 5, "2": 60, "3": 130}  # 글별 줄 수 (줄당 40px)
BLOCK = {"9"}
DENY_ALL = False
hits = []


def content(pid):
    # 줄마다 고유한 색을 칠해 이어붙임의 누락/중복을 찾는다
    rows = "".join(f'<div style="height:40px;background:rgb({n},{int(pid) * 50},200)"></div>'
                   for n in range(ROWS[pid]))
    return (f'<div><div class="clearfix">BREADCRUMB</div><div class="page-header-wrapper">'
            f'<h1 class="page-subject">글 {pid}</h1></div><div class="wikidocs-ad-block" '
            f'style="height:280px;background:red"></div><div class="page-content">{rows}'
            f'<img loading="lazy" src="/img/{pid}.svg" style="display:block"></div>'
            f'<div class="page-prev-next" style="height:80px;background:red"></div></div>')


def page(pid):
    toc = "".join(f'<a class="toc-item" data-id="{i}" data-parent-id="" data-depth="0" href="/{i}" '
                  f'style="display:block"><span title="글 {i}: 제목?">글 {i}</span></a>' for i in "1239")
    return f"""<!doctype html><meta charset=utf-8><style>body{{margin:0}}h1{{margin:0;height:60px}}
.sidebar{{position:fixed;width:300px;height:100vh}}#load_content{{margin-left:400px;width:630px}}
.page-header-wrapper{{position:sticky;top:0;background:#0f0}}
.back-to-top{{position:fixed;right:380px;bottom:0;width:40px;height:40px;background:red}}</style>
<div class="sidebar list-group-toc"><a class="book-title" href="/book/7">모의 책</a>{toc}</div>
<div id=load_content>{content(pid)}</div><a class="back-to-top">^</a><script>
document.querySelectorAll('.toc-item').forEach(a => a.onclick = async e => {{
  e.preventDefault(); const r = await fetch('/part' + a.getAttribute('href'));
  if (!r.ok) return; document.querySelector('#load_content').innerHTML = await r.text();
  history.pushState({{}}, '', a.href);
}});</script>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        pid = self.path.rsplit("/", 1)[-1]
        code, kind, body = 200, "text/html; charset=utf-8", ""
        if self.path.startswith("/img/"):
            kind = "image/svg+xml"
            body = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="300"><rect width="200" height="300" fill="blue"/></svg>'
        elif DENY_ALL or pid in BLOCK:
            code = 403
        elif self.path.startswith("/book/"):
            body = page("1")
        elif pid not in ROWS:
            code = 404
        else:
            body = content(pid) if self.path.startswith("/part/") else page(pid)
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


def check_image(path, pid, scale):
    im = Image.open(path)
    want = (630 * scale, (60 + ROWS[pid] * 40 + 300) * scale)
    assert im.size == want, (pid, im.size, want)
    for n in range(ROWS[pid]):
        for off in (0, 20, 39):
            px = im.getpixel((300 * scale, (60 + n * 40 + off) * scale))
            assert px == (n, int(pid) * 50, 200), (pid, n, off, px)
    assert im.getpixel((50 * scale, im.height - 10)) == (0, 0, 255), "지연 로딩 이미지 누락"
    assert (255, 0, 0) not in {im.getpixel((x, y)) for x in range(0, im.width, 20)
                               for y in range(0, im.height, 20)}, "광고/버튼이 섞임"


def main():
    global DENY_ALL
    sys.stdout.reconfigure(encoding="utf-8")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    wikidocs.HOST = re.compile("^" + re.escape(base))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        crawler.OUTPUT, crawler.PROFILE = Path(d) / "out", Path(d) / "profile"

        def new(**k):
            return crawler.Crawler(base + "/book/7", delay=0.1, **k)
        c = new()
        r = c.run({1, 2, 3})
        assert (r["ok"], r["fail"]) == (3, []), r
        for it in c.index["items"][:3]:
            check_image(c.out / it["file"], it["id"], 2)
        assert all(f"/part/{i}" in hits for i in "123"), "목차 클릭으로 이동하지 않음"
        print("OK 인덱스, 클릭 이동, 스크롤 캡처, 이어붙임")
        assert new().run({1, 2, 3})["skip"] == 3
        print("OK 이어받기")
        stop = new(should_stop=lambda: True, force=True).run({1})
        assert stop["ok"] == 0
        print("OK 중지")
        for name, deny in (("본문", False), ("첫 페이지", True)):
            DENY_ALL = deny
            try:
                new(force=True).run({4})
                raise AssertionError("403인데 멈추지 않음")
            except crawler.Blocked:
                print(f"OK 403이면 중단 ({name})")
    srv.shutdown()


if __name__ == "__main__":
    main()
