"""명암비, 도움말, 메뉴, 알림 띠."""
import _env
import tkinter as tk

import theme
import viewer
from help_text import HELP

opened = []
viewer.webbrowser.open = opened.append


def lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * r + .7152 * g + .0722 * b


def ratio(a, b):
    a, b = sorted((lum(a), lum(b)), reverse=True)
    return (a + .05) / (b + .05)


for name, c in (("밝음", theme.LIGHT), ("어두움", theme.DARK)):
    for fg, bg in (("fg", "bg"), ("fg", "surface"), ("fg", "hover"), ("fg", "odd"), ("fg", "chapter"),
                   ("sub", "bg"), ("read", "surface"), ("read", "odd"), ("sel_fg", "sel"),
                   ("accent_fg", "accent"), ("accent_fg", "accent_hover"), ("accent", "surface"),
                   ("bad_fg", "bad")):
        assert ratio(c[fg], c[bg]) >= 4.5, (name, fg, bg, round(ratio(c[fg], c[bg]), 2))
    assert ratio(c["read"], c["chapter"]) >= 4, (name, round(ratio(c["read"], c["chapter"]), 2))
print("명암비 OK")

v = viewer.Viewer(viewer.OUTPUT)
v.update()
for k, (title, _) in enumerate(HELP):
    w = v.help_window(title)
    v.update()
    assert w.sections.curselection() == (k,) and w.body.get("1.0", "1.end") == title
v.help_window("없는 제목")
assert v.help_win.sections.curselection() == (0,)
assert sum(isinstance(x, tk.Toplevel) for x in v.winfo_children()) == 1  # 창이 쌓이지 않음
v.help_win.destroy()
v.focus_force(); v.update(); v.event_generate("<F1>"); v.update(); assert v.help_win.winfo_exists()
v.help_win.destroy()
assert not any("# " == s[:2] and not s[2:].strip() for _, b in HELP for s in b.splitlines())
print("도움말 OK")

names = [w.cget("text") for w in v.frames["menu"].winfo_children() if w.winfo_class() == "TMenubutton"]
assert names == ["파일", "이동", "보기", "목록 뽑기", "도구", "도움말"], names
viewer.os.startfile = lambda p: opened.append(("folder", p))
help_menu = v.menus[5]
help_menu.invoke("기록 폴더 열기"); assert opened[-1] == ("folder", v.output)
v.menus[1].invoke("다음 글 열기"); assert len(opened) == 2
dark = v.dark.get(); v.menus[2].invoke("어두운 화면"); assert v.dark.get() != dark
v.menus[2].invoke("어두운 화면")
v.menus[0].invoke("URL로 인덱스 생성..."); v.update(); assert v.frames["line"].winfo_ismapped()
print("메뉴 OK")

h = v.frames["notice"].winfo_height()
v.notice.configure(text="알림"); v.update()
assert v.notice.winfo_ismapped() and v.frames["notice"].winfo_height() > 15
v.notice.configure(text=""); v.update(); assert v.frames["notice"].winfo_height() <= 2
v.toggle_mini(); v.update(); assert v.b_back.winfo_width() >= v.b_back.winfo_reqwidth()
v.focus_find(); v.update(); assert not v.mini and v.find_entry.winfo_ismapped()
for size in ("780x720", "900x800", "1000x980"):
    v.geometry(size); v.update(); v.update()
    assert v.tree.winfo_ismapped() and v.tree.winfo_height() >= 130, (size, v.tree.winfo_height())
    assert v.ai_text.winfo_height() > 20 and v.memo.winfo_height() > 15
assert int(v.ai_text["height"]) == 7 and int(v.memo["height"]) == 3
v.destroy()
print("ALL OK")
