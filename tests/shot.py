"""화면 확인용: 가짜 책으로 뷰어를 띄워 뷰어 창만 그림으로 저장한다.

  python tests/shot.py 저장폴더
"""
import _env
import ctypes
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import win32gui
import win32ui
from PIL import Image

import viewer

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
viewer.webbrowser.open = lambda u: None
if hasattr(viewer, "sharp"):
    viewer.sharp()


def grab(win, name):
    win.update()
    time.sleep(.3)
    win.update()
    h = int(win.wm_frame(), 16)
    x0, y0, x1, y1 = win32gui.GetWindowRect(h)
    dc = win32ui.CreateDCFromHandle(win32gui.GetWindowDC(h))
    mem, bmp = dc.CreateCompatibleDC(), win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(dc, x1 - x0, y1 - y0)
    mem.SelectObject(bmp)
    ctypes.windll.user32.PrintWindow(h, mem.GetSafeHdc(), 2)
    i = bmp.GetInfo()
    Image.frombuffer("RGB", (i["bmWidth"], i["bmHeight"]), bmp.GetBitmapBits(True),
                     "raw", "BGRX", 0, 1).save(out / f"{name}.png")


v = viewer.Viewer(viewer.OUTPUT)
v.bell = lambda: None
v.set_goal(5)
for n in (0, 1, 2, 3, 6):
    v.select(n)
    v.open_selected()
v.note.read_at[v.items[0]["url"]] = (date.today() - timedelta(days=2)).isoformat()
for n in (1, 4):
    v.select(n)
    v.toggle_star()
v.select(2)
v.toggle_done()
v.note.set_note(v.items[2]["url"], "메모 예시입니다.\n둘째 줄입니다.")
v.note.set_tags(v.items[2]["url"], "중요")
for n in range(len(v.items)):
    v.marks(n)
v.show_info()
v.note.set_summary(v.items[2]["url"], {"text": "한 문장 결론 예시입니다.\n- 첫째 핵심\n- 둘째 핵심\n- 셋째 핵심", "kind": "요약", "model": "sonnet", "source": "붙여넣은 본문", "at": "2026-11-30 17:00"})
v.marks(2)
v.select(2)
v.ai_url = None
v.show_memo()
v.side.set(True)
v.hot_on.set(True)
v.notice.configure(text="알림 띠 예시입니다.")
v.auto_info.configure(text="이어 보기: 3번")
grab(v, "light")
w = v.big_summary()
grab(w, "big")
w.destroy()
v.dark.set(True)
v.change_view()
grab(v, "dark")
for name, size in (("001_가짜 글.pdf", 820000), ("002_가짜 글.pdf", 640000), ("가짜 책 요약.docx", 14000), ("001_가짜 글.png", 2100000)):
    f = v.path.parent / ("pdf" if name.endswith("pdf") else "captures" if name.endswith("png") else "") / name
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(b"0" * size)
w = v.files_window()
grab(w, "files_dark")
w.destroy()
v.notice.configure(text="")
v.side.set(False)
v.hot_on.set(False)
if hasattr(v, "help_window"):
    w = v.help_window()
    grab(w, "help_dark")
    w.destroy()
    v.dark.set(False)
    v.change_view()
    w = v.help_window()
    grab(w, "help_light")
    w.destroy()
v.dark.set(False)
v.change_view()
v.toggle_mini()
grab(v, "mini")
v.toggle_mini()
v.geometry("780x700")
grab(v, "narrow")
v.destroy()
