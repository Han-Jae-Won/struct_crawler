"""요약 파일 저장과 PDF 합치기."""
import _env
import json
import time
import xml.dom.minidom
import zipfile

from pypdf import PdfReader, PdfWriter

import pdf_merge
import viewer
import viewer_files

T = _env.TMP


def pdf(name, pages, password=None):
    w = PdfWriter()
    for k in range(pages):
        w.add_blank_page(200 + k, 300)
    if password:
        w.encrypt(password, algorithm="RC4-128")
    p = T / name
    with open(p, "wb") as f:
        w.write(f)
    return p


a, b, c = pdf("a.pdf", 2), pdf("b.pdf", 3), pdf("c.pdf", 1, "pw")
(T / "bad.pdf").write_bytes(b"zzz")
before = {p: p.read_bytes() for p in (a, b)}
done, pages, bad = pdf_merge.merge([("가 글", a), ("암호", c), ("깨짐", T / "bad.pdf"), ("나 글", b)], T / "o" / "m.pdf")
r = PdfReader(str(T / "o" / "m.pdf"))
assert (done, pages, len(r.pages)) == (2, 5, 5) and [t for t, _ in bad] == ["암호", "깨짐"]
assert [(x.title, r.get_destination_page_number(x)) for x in r.outline] == [("가 글", 0), ("나 글", 2)]
assert [round(float(p.mediabox.width)) for p in r.pages] == [200, 201, 200, 201, 202]
for parts, target in (([("가", a)], a), ([("깨짐", T / "bad.pdf")], T / "x.pdf")):
    try:
        pdf_merge.merge(parts, target); raise SystemExit("거부하지 않음")
    except ValueError:
        pass
assert all(p.read_bytes() == v for p, v in before.items()) and not (T / "x.pdf").exists() and not list(T.rglob("*.part"))
keep = (T / "o" / "m.pdf").read_bytes()


def stop():
    raise RuntimeError("중지")


try:
    pdf_merge.merge([("가", a)], T / "o" / "m.pdf", stop)
except RuntimeError:
    pass
assert (T / "o" / "m.pdf").read_bytes() == keep  # 중지해도 이전 파일 유지
print("PDF 합치기 OK")

d = T / "ui" / "x" / "1_책"; d.mkdir(parents=True)
(d / "index.json").write_text(json.dumps({"book": "책", "items": [{"title": f"글 {n}", "url": f"https://wikidocs.net/{n}", "depth": 0} for n in range(1, 6)]}, ensure_ascii=False), encoding="utf-8")
v = viewer.Viewer(T / "ui"); v.update()
U = [i["url"] for i in v.items]
save = {"p": ""}
viewer_files.filedialog.asksaveasfilename = lambda **k: save["p"]


def wait():
    end = time.time() + 10
    while v.ai_job and time.time() < end:
        v.update(); time.sleep(.02)
    assert not v.ai_job


v.select(0); v.update(); v.summary_save(); assert "없습니다" in v.auto_info.cget("text")
v.note.set_summary(U[2], {"text": "셋째 <요약> & 글\n- 하나", "kind": "요약", "model": "m", "at": "t"})
v.note.set_summary(U[0], {"text": "첫째 요약", "kind": "분석"})
for ext in ("docx", "txt", "md"):
    save["p"] = str(T / f"all.{ext}"); v.summary_save(True); assert "요약 2편" in v.auto_info.cget("text")
t = (T / "all.txt").read_text(encoding="utf-8"); assert t.index("첫째 요약") < t.index("셋째 <요약>") and "AI 요약 (요약 · m · t)" in t
assert "## 글 1" in (T / "all.md").read_text(encoding="utf-8")
with zipfile.ZipFile(T / "all.docx") as z:
    for n in z.namelist():
        xml.dom.minidom.parseString(z.read(n))
    assert "셋째 &lt;요약&gt; &amp; 글" in z.read("word/document.xml").decode()
v.select(2); v.update(); save["p"] = str(T / "one.txt"); v.summary_save(); t = (T / "one.txt").read_text(encoding="utf-8"); assert "셋째" in t and "첫째" not in t
save["p"] = ""; v.summary_save(); save["p"] = str(T / "none" / "a.txt"); v.summary_save(); assert "실패" in v.notice.cget("text")
w = v.big_summary(); v.update(); w.destroy()
print("요약 저장 OK")

v.merge_book(); assert "연결된 PDF가 없" in v.shot_info.cget("text")
v.note.files = {U[3]: str(b), U[1]: str(a), U[4]: str(T / "없음.pdf")}; v.note.save()
save["p"] = str(T / "book.pdf"); v.merge_book(); wait(); v.update()
r = PdfReader(str(T / "book.pdf")); assert len(r.pages) == 5 and [x.title for x in r.outline] == ["2. 글 2", "4. 글 4"]
top = [x for x in v.winfo_children() if x.winfo_class() == "Toplevel" and x.title() == "빠진 글"]
assert len(top) == 1 and "PDF가 없어 빠진 글 3편" in top[0].winfo_children()[0].get("1.0", "end"); top[0].destroy()
v.query.set("글 4"); save["p"] = str(T / "part.pdf"); v.merge_book(); wait(); assert len(PdfReader(str(T / "part.pdf")).pages) == 3; v.query.set("")
save["p"] = str(a); v.merge_book(); wait(); assert "같은 이름" in v.notice.cget("text") and a.read_bytes() == before[a]
viewer_files.filedialog.askopenfilenames = lambda **k: (str(b), str(a)); save["p"] = str(T / "pick.pdf"); v.merge_files(); wait()
assert [x.title for x in PdfReader(str(T / "pick.pdf")).outline] == ["a", "b"]
v.destroy()
print("ALL OK")
