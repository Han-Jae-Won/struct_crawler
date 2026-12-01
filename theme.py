"""색과 모양. 글자와 배경의 명암비는 4.5:1 이상을 지킨다 (tests/test_theme.py)."""
import ctypes
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

LIGHT = {"bg": "#f3f5f8", "surface": "#ffffff", "fg": "#1f2328", "sub": "#555e6a",
         "line": "#d3d9e0", "hover": "#e6ebf1", "accent": "#1f5fbf", "accent_hover": "#184d9c",
         "accent_fg": "#ffffff", "sel": "#cfe0fa", "sel_fg": "#0b2752", "odd": "#f8f9fb",
         "chapter": "#e9eef5", "read": "#66707c", "bad": "#fdecea", "bad_fg": "#a1180f",
         "off": "#8b949e"}
DARK = {"bg": "#1b1d21", "surface": "#24272c", "fg": "#e8eaed", "sub": "#b0b8c2",
        "line": "#3d434b", "hover": "#343941", "accent": "#8ab4f8", "accent_hover": "#aecbfa",
        "accent_fg": "#10233f", "sel": "#2f4f80", "sel_fg": "#ffffff", "odd": "#282b31",
        "chapter": "#31363e", "read": "#9ba4af", "bad": "#4a2220", "bad_fg": "#ffb4ab",
        "off": "#767e88"}
FAMILY = "Malgun Gothic"


def sharp():
    """배율이 100%보다 큰 모니터에서 글자가 흐려지지 않게 한다. 창을 만들기 전에 부른다."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def fonts(root, size):
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name, root=root).configure(family=FAMILY, size=size, weight="normal")


def style(root, c, size, k):
    """ttk 위젯 모양. k는 화면 배율."""
    s = ttk.Style(root)
    if s.theme_use() != "clam":
        s.theme_use("clam")
    px = lambda v: round(v * k)  # noqa: E731
    flat = {"bordercolor": c["line"], "lightcolor": c["surface"], "darkcolor": c["surface"]}
    s.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["surface"],
                troughcolor=c["bg"], insertcolor=c["fg"], selectbackground=c["sel"],
                selectforeground=c["sel_fg"], focuscolor=c["accent"], arrowcolor=c["sub"], **flat)
    s.map(".", foreground=[("disabled", c["off"])])
    for name in ("TFrame", "TLabel", "TCheckbutton"):
        s.configure(name, background=c["bg"])
    s.configure("Card.TFrame", background=c["surface"])
    s.configure("Card.TLabel", background=c["surface"])
    s.configure("Sub.TLabel", foreground=c["sub"])
    s.configure("Status.TLabel", foreground=c["sub"], padding=(px(12), px(2)))
    s.configure("Head.TLabel", font=(FAMILY, size, "bold"))
    s.configure("Bad.TLabel", background=c["bad"], foreground=c["bad_fg"],
                padding=(px(12), px(6)))
    s.configure("TButton", background=c["surface"], foreground=c["fg"], padding=(px(12), px(5)),
                relief="raised", borderwidth=1, width=-6, **flat)
    s.map("TButton", background=[("active", c["hover"])], lightcolor=[("active", c["hover"])],
          darkcolor=[("active", c["hover"])], foreground=[("disabled", c["off"])],
          bordercolor=[("focus", c["accent"])])
    a = {"background": c["accent"], "lightcolor": c["accent"], "darkcolor": c["accent"],
         "bordercolor": c["accent"]}
    s.configure("Accent.TButton", foreground=c["accent_fg"], font=(FAMILY, size, "bold"), **a)
    hot = [("active", c["accent_hover"])]
    s.map("Accent.TButton", background=hot, lightcolor=hot, darkcolor=hot, bordercolor=hot,
          foreground=[("disabled", c["off"])])
    s.configure("Menu.TMenubutton", background=c["bg"], foreground=c["fg"], relief="flat",
                padding=(px(10), px(4)), borderwidth=0, arrowsize=0, width=0)
    s.layout("Menu.TMenubutton", [("Menubutton.border", {"sticky": "nswe", "children": [
        ("Menubutton.padding", {"sticky": "we", "children": [
            ("Menubutton.label", {"sticky": ""})]})]})])
    s.map("Menu.TMenubutton", background=[("active", c["hover"]), ("pressed", c["hover"])])
    s.configure("TMenubutton", background=c["surface"], padding=(px(12), px(5)), relief="flat",
                arrowcolor=c["sub"], **flat)
    s.map("TMenubutton", background=[("active", c["hover"])])
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(name, fieldbackground=c["surface"], foreground=c["fg"], padding=px(4),
                    background=c["surface"], arrowsize=px(12), **flat)
        s.map(name, bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["accent"])],
              fieldbackground=[("readonly", c["surface"])], foreground=[("readonly", c["fg"])],
              selectbackground=[("readonly", c["surface"])],
              selectforeground=[("readonly", c["fg"])])
    check_boxes(root, s, c, px(16))
    s.configure("TCheckbutton", padding=(px(2), px(2)))
    s.map("TCheckbutton", background=[("active", c["bg"])], foreground=[("disabled", c["off"])])
    s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"],
                foreground=c["fg"], borderwidth=0, relief="flat",
                rowheight=tkfont.nametofont("TkDefaultFont", root=root).metrics("linespace") + px(9),
                **{**flat, "bordercolor": c["line"]})
    s.map("Treeview", background=[("selected", c["sel"])], foreground=[("selected", c["sel_fg"])])
    s.configure("Treeview.Heading", background=c["bg"], foreground=c["sub"], relief="flat",
                padding=(px(6), px(5)), font=(FAMILY, size, "bold"), bordercolor=c["line"],
                lightcolor=c["bg"], darkcolor=c["bg"])
    s.map("Treeview.Heading", background=[("active", c["hover"])])
    s.configure("Vertical.TScrollbar", background=c["line"], troughcolor=c["surface"], width=px(12),
                arrowsize=px(12), gripcount=0, bordercolor=c["surface"], lightcolor=c["line"],
                darkcolor=c["line"])
    s.map("Vertical.TScrollbar", background=[("active", c["off"]), ("disabled", c["surface"])],
          lightcolor=[("disabled", c["surface"])], darkcolor=[("disabled", c["surface"])])
    s.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor=c["line"],
                thickness=px(6), bordercolor=c["line"], lightcolor=c["accent"],
                darkcolor=c["accent"])


def check_boxes(root, s, c, n):
    """체크 칸을 직접 그린다. clam 테마의 X 표시는 꺼진 것처럼 보이기 때문이다."""
    if not hasattr(root, "check_images"):
        root.check_images = [tk.PhotoImage(master=root, width=n, height=n) for _ in range(2)]
        off, on = root.check_images
        s.element_create("Box.indicator", "image", off, ("selected", on), sticky="w", width=n + n // 3)
        s.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Box.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nswe"})]})])
    off, on = root.check_images
    edge = max(1, n // 14)
    for img, border, fill in ((off, c["sub"], c["surface"]), (on, c["accent"], c["accent"])):
        img.put(border, to=(0, 0, n, n))
        img.put(fill, to=(edge, edge, n - edge, n - edge))
    # 꺾인 선: 왼쪽 가운데 → 아래 → 오른쪽 위
    pts, w = ((.22, .52), (.42, .72), (.78, .30)), max(2, n // 8)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        for i in range(n * 2 + 1):
            x = round((x0 + (x1 - x0) * i / (n * 2)) * n - w / 2)
            y = round((y0 + (y1 - y0) * i / (n * 2)) * n - w / 2)
            on.put(c["accent_fg"], to=(x, y, x + w, y + w))


def title_bar(win, dark):
    """제목 표시줄도 어둡게."""
    try:
        v = ctypes.c_int(int(dark))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(win.wm_frame(), 16), 20, ctypes.byref(v), 4)
    except (AttributeError, OSError, ValueError):
        pass


def paint(w, c):
    """ttk가 아닌 위젯(Text, Listbox, Toplevel)의 색."""
    kind = w.winfo_class()
    if kind in ("Text", "Listbox"):
        w.configure(background=c["surface"], foreground=c["fg"], selectbackground=c["sel"],
                    selectforeground=c["sel_fg"], relief="flat", borderwidth=0,
                    highlightthickness=1, highlightbackground=c["line"],
                    highlightcolor=c["accent"], font="TkTextFont")
        if kind == "Text":
            w.configure(insertbackground=c["fg"])
    elif kind == "Toplevel":
        w.configure(background=c["bg"])
    elif kind == "Menu":
        w.configure(background=c["surface"], foreground=c["fg"], activebackground=c["sel"],
                    activeforeground=c["sel_fg"], selectcolor=c["fg"], borderwidth=0,
                    disabledforeground=c["off"])
    elif kind == "TCombobox":
        try:
            pop = w.tk.call("ttk::combobox::PopdownWindow", w)
            w.tk.call(f"{pop}.f.l", "configure", "-background", c["surface"], "-foreground", c["fg"],
                      "-selectbackground", c["sel"], "-selectforeground", c["sel_fg"],
                      "-font", "TkTextFont")
        except Exception:
            pass  # 목록 색만 기본값으로 남는다
    for child in w.winfo_children():
        paint(child, c)
