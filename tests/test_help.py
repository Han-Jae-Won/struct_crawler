"""도움말 PDF 저장 (실제 Chrome 인쇄, 인터넷 접속 없음)."""
import _env
import time

from pypdf import PdfReader

import help_pdf
import viewer
from help_text import HELP

T = _env.TMP
h = help_pdf.make_html()
assert all(f"<h2>{t}</h2>" in h for t, _ in HELP) and "http" not in h
t0 = time.time()
help_pdf.save(T / "h.pdf")
r = PdfReader(str(T / "h.pdf"))
key = lambda s: "".join(s.split())
text = key("".join(p.extract_text() for p in r.pages))
for title, body in HELP:
    assert key(title) in text, title
    for line in body.splitlines():
        for part in line.lstrip("# ").split("\t"):
            assert key(part) in text, (title, part)
assert 3 <= len(r.pages) <= len(HELP)
print(f"PDF {len(r.pages)}쪽, {time.time() - t0:.1f}초, 책갈피 {len(r.outline)}개, 모든 문장 포함")

v = viewer.Viewer(viewer.OUTPUT); v.update()
help_pdf.filedialog.asksaveasfilename = lambda **k: str(T / "ui.pdf")
w = v.help_window(); v.update(); w.geometry("780x560"); v.update()


def find(x):
    for c in x.winfo_children():
        if c.winfo_class() == "TButton" and c.cget("text") == "PDF로 저장":
            return c
        f = find(c)
        if f:
            return f


b = find(w); assert b.winfo_ismapped() and b.winfo_height() > 15
b.invoke(); assert v.help_busy; v.help_save()


def wait():
    end = time.time() + 60
    while v.help_busy and time.time() < end:
        v.update(); time.sleep(.05)


wait(); assert (T / "ui.pdf").exists() and "저장함" in v.auto_info.cget("text")
v.menus[5].invoke("도움말 PDF로 저장..."); wait()
help_pdf.filedialog.asksaveasfilename = lambda **k: str(T / "none" / "x.pdf"); v.help_save(); wait(); assert "실패" in v.notice.cget("text")
help_pdf.filedialog.asksaveasfilename = lambda **k: ""; v.help_save(); assert not v.help_busy
keep = (T / "ui.pdf").read_bytes(); help_pdf.filedialog.asksaveasfilename = lambda **k: str(T / "ui.pdf")
help_pdf.find_chrome = lambda: (_ for _ in ()).throw(help_pdf.CDPError("Chrome 없음")); v.help_save(); wait()
assert "Chrome 없음" in v.notice.cget("text") and (T / "ui.pdf").read_bytes() == keep
v.destroy()
print("ALL OK")
