"""캡처 저장, PDF, 연속 저장, 요약 큰 창 (캡처는 가짜 그림으로 대신)."""
import _env
import json
import random
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

import capture
import content
import viewer
import viewer_shot

T = _env.TMP
font = ImageFont.truetype("malgun.ttf", 26)
img = Image.new("RGB", (900, 4000), "white")
d = ImageDraw.Draw(img)
for k in range(80):
    d.text((20, 20 + k * 48), f"{k + 1}번째 줄 도시 텃밭은 이웃을 이어 준다", "black", font)
capture.save_pdf([img], T / "p" / "a.pdf")
r = PdfReader(str(T / "p" / "a.pdf")); assert len(r.pages) == 4, len(r.pages)
b = r.pages[0].mediabox; assert abs(float(b.width) - 595) < 8 and abs(float(b.height) - 842) < 10, b
t = content.from_pdf(T / "p" / "a.pdf"); assert t.count("텃밭") >= 72, t.count("텃밭")
capture.save_png([img, img], T / "p" / "b.png"); assert (T / "p" / "b_2.png").exists()
print("PDF/그림/그림 PDF 글자 인식 OK")

# 이동량이 어긋나면 알림
random.seed(2)
tall = Image.new("RGB", (600, 6000), "white")
for y in range(10, 5990, 30):
    for _ in range(40):
        u = random.randrange(590); tall.paste((0, 0, 0), (u, y, u + 6, y + 14))
cut = lambda ys: [tall.crop((0, y, 600, y + 800)) for y in ys]
assert capture.stitch(cut((0, 250, 700, 1150, 1600, 2050, 2200)))[1] == 0
assert capture.stitch(cut((0, 250, 700, 1150, 1400, 1850, 2300, 2400)))[1] >= 1
print("누락 검사 OK")

opened, shots, mode = [], [], {"fail": None, "note": ""}
viewer.webbrowser.open = opened.append


def select_window(title):
    if mode["fail"] == title:
        raise capture.NoWindow("창 없음")


def capture_images(title, check, on_text):
    shots.append(title); on_text("캡처 중"); return [img.crop((0, 0, 900, 300))], mode["note"]


capture.select_window, capture.capture_images = select_window, capture_images
viewer_shot.PAINT_MS = 10; viewer_shot.OPEN_WAIT = 1
asks = []; viewer_shot.messagebox.askyesno = lambda *a, **k: (asks.append(a[1]), True)[1]


def book(key, host, name):
    p = T / "ui" / "x" / f"{key}_{name}"; p.mkdir(parents=True)
    (p / "index.json").write_text(json.dumps({"book": name, "items": [{"title": f"{name} 글 {n}", "url": f"https://{host}/{n}", "depth": 0} for n in range(1, 6)]}, ensure_ascii=False), encoding="utf-8")
    return p / "index.json"


W, E = book(1, "wikidocs.net", "위키"), book(2, "example.test", "일반")
v = viewer.Viewer(T / "ui"); v.bell = lambda: None; v.load(W); v.update(); v.one.set(False); v.solo.set(False)


def until(f, sec=10):
    end = time.time() + sec
    while time.time() < end:
        v.update(); time.sleep(.02)
        if f():
            return True


# 한 편
v.select(0); v.update(); v.shot_button("png"); assert until(lambda: not v.ai_job)
assert (W.parent / "captures" / "001_위키 글 1.png").exists() and not opened
v.shot_button("pdf"); assert until(lambda: not v.ai_job); f = W.parent / "pdf" / "001_위키 글 1.pdf"
assert f.exists() and v.tree.set("0", "pdf") == "✔" and v.tree.set("0", "done") == "✔"
n0 = len(asks); v.shot_button("pdf"); assert until(lambda: not v.ai_job) and len(asks) == n0 + 1
mode["fail"] = "위키 글 2"; v.select(1); v.update(); v.shot_button("pdf"); assert until(lambda: not v.ai_job) and "창 없음" in v.notice.cget("text")
mode["fail"] = None
print("한 편 저장 OK")

# 연속: 위키독스는 자동으로 열지 않는다
v.select(0); v.update(); shots.clear(); v.batch_button(); assert "자동으로 열지 않습니다" in asks[-1]
until(lambda: False, 1.2); assert not opened and not shots and v.current() == 1 and v.batch["wait"]
v.step(1); assert len(opened) == 1 and until(lambda: shots == ["위키 글 2"] and v.batch and v.batch["wait"] and v.current() == 2)
until(lambda: False, .8); assert len(opened) == 1 and shots == ["위키 글 2"]  # 다음 글은 사용자가 열 때까지 대기
v.step(1); assert until(lambda: len(shots) == 2 and v.batch["wait"])
v.batch_button(); assert not v.batch and "2편 저장" in v.shot_info.cget("text")
v.select(4); v.update(); v.batch_button(); v.step(1); assert until(lambda: v.batch is None) and "끝" in v.shot_info.cget("text")
assert len(opened) == 3
print("연속 저장(위키독스: 직접 열기) OK")

# 연속: 다른 사이트는 자동
viewer.MIN_SEC = 1; v.load(E); v.update(); v.sec.set("1"); opened.clear(); shots.clear(); mode["note"] = "불확실"
v.select(2); v.update(); v.batch_button(); assert "자동으로 열고" in asks[-1]
assert until(lambda: v.batch is None, 20); assert [u[-1] for u in opened] == ["3", "4", "5"] and len(shots) == 3
assert any("확인이 필요" in w.title() for w in v.winfo_children() if w.winfo_class() == "Toplevel")
mode["note"] = ""; opened.clear(); mode["fail"] = "일반 글 1"; v.select(0); v.update(); v.batch_button()
assert until(lambda: v.batch is None) and len(opened) == 1 and "오류" in v.shot_info.cget("text")  # 안 열리면 멈춤
mode["fail"] = None; v.select(0); v.update(); v.batch_button(); v.load(W); assert v.batch is None and v.batch_job is None
until(lambda: not v.ai_job); print("연속 저장(자동) OK")

# 큰 창
v.note.set_summary(v.items[0]["url"], {"text": "요약 글\n- 하나"}); v.ai_url = None; v.select(0); v.update(); v.show_memo()
w = v.big_summary(); v.update(); assert w.body.get("1.0", "end").strip() == "요약 글\n- 하나" and w.title().endswith("위키 글 1")
assert v.big_summary() is w; s = w.size; v.big_font(2); assert w.size == s + 2
v.select(1); v.update(); assert w.body.get("1.0", "end").strip() == "" and "위키 글 2" in w.head.cget("text")
w.destroy(); v.select(0); v.update(); v.toggle_mini(); v.update(); assert not v.frames["shot"].winfo_ismapped(); v.destroy()
print("ALL OK")
