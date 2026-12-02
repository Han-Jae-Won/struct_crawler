"""요약 버튼 세 가지: 화면, 캡처 그림, PDF. 글자 인식 실패는 기억하지 않는다."""
import _env
import json
import time

from PIL import Image

import ai
import capture
import content
import library
import viewer
import viewer_ai

T = _env.TMP
GOOD = "결론입니다.\n- 하나\n- 둘\n- 셋"
BODY = "가짜 글 본문입니다. " * 20
ai.chat = lambda *a, **k: GOOD
calls = {"grab": 0, "read": 0, "pdf": 0}
window = {"v": True}


def grab(title, check, on_text):
    calls["grab"] += 1
    if not window["v"]:
        raise capture.NoWindow("창 없음")
    on_text("캡처 중")
    return [Image.new("RGB", (300, 500), "white"), Image.new("RGB", (300, 200), "white")], ""


def read(images, check, on_process=None, on_text=lambda s: None):
    calls["read"] += 1
    on_text("글자를 읽는 중... 1/2장")
    return f"{len(images)}장\n" + BODY


def from_pdf(p, check=lambda: None, on_text=lambda s: None):
    calls["pdf"] += 1
    if p.name.startswith("bad"):
        raise ValueError("글자 인식이 멈췄습니다. (0/3장까지 읽음)")
    return "PDF " + BODY


capture.capture_images, capture.read_images, content.from_pdf = grab, read, from_pdf
viewer.webbrowser.open = lambda u: None
v = viewer.Viewer(viewer.OUTPUT)
v.ai_engine.set("로컬 LLM"); v.ai_engine_changed()
U = [i["url"] for i in v.items]


def wait():
    end = time.time() + 15
    while v.ai_job and time.time() < end:
        v.update(); time.sleep(.02)
    v.update(); assert not v.ai_job


src = lambda n: v.note.summaries[U[n]]["source"]

# 요약하기: 화면
v.select(0); v.update(); v.ai_button(); wait()
assert src(0) == "화면 캡처(OCR)" and calls == {"grab": 1, "read": 1, "pdf": 0}

# 캡처 요약하기: 없으면 캡처해 저장, 있으면 저장한 그림
v.select(1); v.update(); v.ai_button("capture"); wait()
png = v.shot_path(1, "png")
assert src(1) == "화면 캡처(그림 저장)" and png.exists() and png.with_name(png.stem + "_2.png").exists() and calls["grab"] == 2
assert str(png.resolve()) in v.recent and "저장함" in v.shot_info.cget("text")
v.ai_delete(); v.ai_button("capture"); wait()
assert src(1) == "저장한 캡처 그림" and calls["grab"] == 2 and calls["read"] == 3
assert v.ai_pngs(png) == [png, png.with_name(png.stem + "_2.png")]
png.with_name(png.stem + "_10.png").write_bytes(b""); png.with_name(png.stem + "_x.png").write_bytes(b"")
assert len(v.ai_pngs(png)) == 3 and v.ai_pngs(png)[-1].stem.endswith("_10")  # 숫자 순서, _x는 뺌

# PDF 요약하기: 없으면 캡처해 PDF로 저장하고 연결
v.select(2); v.update(); v.ai_button("pdf"); wait()
pdf = v.shot_path(2, "pdf")
assert src(2) == "화면 캡처(PDF 저장)" and pdf.exists() and v.note.pdf(U[2]) == pdf.resolve() and v.tree.set("2", "pdf") == "✔"
v.ai_delete(); v.ai_button("pdf"); wait()
assert src(2) == "저장한 PDF" and calls["pdf"] == 1 and calls["grab"] == 3
v.ai_delete(); v.ai_button("pdf"); wait(); assert calls["pdf"] == 1  # 한 번 읽은 PDF는 기억
# 창이 없을 때 요약하기는 연결한 PDF를 쓴다
window["v"] = False; v.ai_delete(); v.ai_button(); wait(); assert src(2) == "연결한 PDF"
# 창도 PDF도 없으면 알려 준다 (위키독스)
v.select(3); v.update(); v.ai_button(); wait(); assert "창 없음" in v.ai_text.get("1.0", "end")
v.ai_button("capture"); wait(); assert "창 없음" in v.ai_text.get("1.0", "end") and not v.shot_path(3, "png").exists()
window["v"] = True

# 진행 중에는 다른 버튼이 작업을 멈추지 않는다
orig = ai.chat
ai.chat = lambda *a, **k: (time.sleep(.5), GOOD)[1]
v.select(4); v.update(); v.ai_button(); v.update(); v.ai_button("pdf")
assert v.ai_job and "다른 작업" in v.ai_info.cget("text"); wait(); assert U[4] in v.note.summaries
ai.chat = orig

# 글자 인식 실패는 기억하지 않는다
bad = T / "bad.pdf"; bad.write_bytes(b"x")
lib = library.Library(T / "lib")
for _ in range(2):
    try:
        lib.pdf_text(bad); raise SystemExit("실패해야 함")
    except ValueError:
        pass
assert calls["pdf"] == 3
v.destroy()
print("ALL OK")
