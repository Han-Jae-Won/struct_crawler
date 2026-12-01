'''저장된 파일 창.'''
import _env
import json
import os
import time

import viewer
import viewer_files
import viewer_open

T = _env.TMP
started, shown = [], []
viewer_open.os.startfile = started.append


def book(key, name):
    d = T / "ui" / "x" / f"{key}_{name}"; (d / "pdf").mkdir(parents=True)
    (d / "index.json").write_text(json.dumps({"book": name, "items": [{"title": f"글 {n}", "url": f"https://wikidocs.net/{key}{n}", "depth": 0} for n in range(1, 4)]}, ensure_ascii=False), encoding="utf-8")
    (d / "index.csv").write_text("x"); (d / "pdf" / f"{name}.pdf").write_bytes(b"1" * 3000)
    return d


a, b = book(1, "가책"), book(2, "나책")
(a / "captures").mkdir(); (a / "captures" / "001_그림.png").write_bytes(b"1" * 2000000); (a / "나쁜.exe").write_bytes(b"x"); (a / "메모.txt").write_text("m")
os.utime(a / "메모.txt", (time.time() + 60,) * 2)
out = T / "밖"; out.mkdir(); (out / "연결.pdf").write_bytes(b"1")
v = viewer.Viewer(T / "ui"); v.load(a / "index.json"); v.update()
v.note.files[v.items[0]["url"]] = str(out / "연결.pdf")
w = v.files_window(); v.update()
names = lambda: [w.tree.set(i, "name") for i in w.tree.get_children()]
assert names()[0] == "메모.txt" and set(names()) == {"메모.txt", "가책.pdf", "001_그림.png", "연결.pdf"}, names()
assert "4개" in w.info.cget("text") and "1.9MB" in [w.tree.set(i, "size") for i in w.tree.get_children()]
w.kind.set("PDF"); assert set(names()) == {"가책.pdf", "연결.pdf"}
w.query.set("연결"); assert names() == ["연결.pdf"]; w.query.set(""); w.kind.set("전체")
w.scope.set("모든 책"); assert "나책.pdf" in names() and "연결.pdf" not in names(); w.scope.set("이 책")
v.files_open(); assert started == [a / "메모.txt"]
viewer_open.subprocess.Popen = shown.append; v.files_reveal(); assert "/select" in shown[0] and "메모.txt" in shown[0]
(a / "메모.txt").unlink(); v.files_open(); assert len(started) == 1 and "옮겨졌거나" in w.info.cget("text") and "메모.txt" not in names()
assert v.files_window() is w
# 다른 곳에 저장한 파일도 나온다
v.note.set_summary(v.items[0]["url"], {"text": "요약"}); v.select(0); v.update()
viewer_files.filedialog.asksaveasfilename = lambda **k: str(out / "내 요약.docx"); v.summary_save(); assert names()[0] == "내 요약.docx"
v.destroy(); v = viewer.Viewer(T / "ui"); v.update(); w = v.files_window(); assert "내 요약.docx" in names()
(out / "내 요약.docx").unlink(); v.files_refresh(); assert "내 요약.docx" not in names()
v.saved_file(out / "연결.pdf"); v.saved_file(out / "연결.pdf"); assert sum("연결" in s for s in v.recent) == 1
v.load(b / "index.json"); v.files_refresh(); assert "나책.pdf" in names() and "가책.pdf" not in names()
w.destroy(); v.saved_file(out / "연결.pdf")
v.focus_force(); v.update(); v.event_generate("<Control-o>"); v.update(); assert v.files_win.winfo_exists()
v.destroy()
(T / "ui" / "viewer_option.json").write_text('{"recent": 5}'); v = viewer.Viewer(T / "ui"); assert v.recent == []; v.destroy()
print("ALL OK")
