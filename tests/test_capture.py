"""실제 Chrome 창(로컬 페이지)을 캡처해 OCR 결과를 원문과 비교한다."""
import _env
import ctypes
import difflib
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import capture
from cdp import find_chrome
from reading import _key

ctypes.windll.shcore.SetProcessDpiAwareness(1)
WORDS = ["도시 텃밭은 이웃을 이어 준다", "물을 아끼는 습관이 중요하다", "봄에는 상추와 시금치를 심는다",
         "옥상은 하중을 먼저 확인한다", "아이들이 자라는 과정을 배운다", "관리 규칙을 미리 정해 둔다",
         "벌레가 생기면 바로 치운다"]
LONG = [f"{n}번째 문장이다. {WORDS[n % 7]}. {WORDS[(n * 3 + 1) % 7]}." for n in range(1, 71)]
SHORT = LONG[:4]


def html(title, body):
    side = "".join(f"<div>목차항목 {n}</div>" for n in range(60))
    return f"""<!doctype html><meta charset=utf-8><title>{title}</title><style>
body{{margin:0;font:16px/1.8 'Malgun Gothic'}}.side{{position:fixed;width:260px;height:100vh;overflow:auto;background:#eee}}
main{{margin:0 40px 0 320px}}h1{{position:sticky;top:0;background:#fff;margin:0}}</style>
<div class=side>{side}</div><main><h1>{title}</h1>{''.join(f'<p>{s}</p>' for s in body)}</main>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b = html("01. 긴 시험 글", LONG) if self.path == "/long" else html("02. 짧은 시험 글", SHORT)
        b = b.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def recall(want, text):
    t, got = _key(text), 0
    for s in want:
        s = _key(s)
        m = difflib.SequenceMatcher(None, s, t, autojunk=False)
        got += sum(b.size for b in m.get_matching_blocks()) / len(s) >= .8 and s[:4] in t
    return got / len(want)


# 이어붙이기
from PIL import Image
import random
random.seed(1)
tall = Image.new("RGB", (600, 3000), "white")
for y in range(10, 2990, 30):
    for _ in range(40):
        u = random.randrange(590)
        tall.paste((0, 0, 0), (u, y, u + 6, y + 14))
frames = [tall.crop((0, y, 600, y + 800)) for y in (0, 250, 700, 1150, 1600, 2050, 2200)]
assert [capture.moved(a, b) for a, b in zip(frames, frames[1:])] == [250, 450, 450, 450, 450, 150]
imgs, br = capture.stitch(frames)
assert len(imgs) == 1 and br == 0 and imgs[0].height >= 2970, (len(imgs), br, imgs[0].size)
cut = capture.slices(tall, 1000)
assert sum(c.height for c in cut) == 3000 and all(max(c.convert("L").crop((0, c.height - 1, 600, c.height)).getextrema()) == 255 == min(c.convert("L").crop((0, c.height - 1, 600, c.height)).getextrema()) for c in cut)
for title in ("없는 제목입니다 정말로", ""):
    try:
        capture.select_window(title); raise SystemExit("창을 찾으면 안 됨")
    except capture.NoWindow:
        pass
print("이어붙이기/창 없음 OK")

srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
procs = []


def show(path, title):
    procs.append(subprocess.Popen([find_chrome(), f"--user-data-dir={_env.TMP / 'cap'}", "--no-first-run", "--guest",
                                   "--no-default-browser-check", "--window-size=1300,900",
                                   f"http://127.0.0.1:{srv.server_port}{path}"]))
    end = time.time() + 20
    while time.time() < end:
        try:
            capture.select_window(title); break
        except capture.NoWindow:
            time.sleep(.3)
    time.sleep(2)


try:
    show("/long", "01. 긴 시험 글")
    t0 = time.time()
    text, note = capture.capture_text("01. 긴 시험 글")
    r = recall(LONG, text)
    print(f"긴 글: {time.time() - t0:.1f}초, {len(text)}자, 문장 재현 {r:.0%}, 안내 '{note}'")
    if r < .85:
        print(text[:300])
    dup = sum(text.count(f"{n}번째 문장") > 1 for n in range(10, 71))
    print("목차 섞임", text.count("목차"), "중복 문장", dup)
    assert r >= .85 and "목차" not in text and dup <= 5 and not note
    show("/short", "02. 짧은 시험 글")
    text, note = capture.capture_text("02. 짧은 시험 글")
    print(f"짧은 글: 문장 재현 {recall(SHORT, text):.0%}")
    assert recall(SHORT, text) >= .75
    try:
        capture.select_window("01. 긴 시험 글"); raise SystemExit("뒤에 있는 탭을 찍으면 안 됨")
    except capture.NoWindow:
        pass
finally:
    for p in procs:
        p.kill()
    time.sleep(1)
print("ALL OK")
