"""저장된 인덱스를 읽어, 고른 글을 기본 브라우저에서 하나씩 연다."""
import json
import os
import queue
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, ttk
from urllib.parse import urlsplit

import desktop
import export
import index_import
import reading
import study
import theme
import url_index
from cdp import CDPError
import onetab
from onetab import OneTab
from paths import ROOT
from url_index import NO_AUTO_HOSTS
from help_pdf import HelpPdf
from viewer_ai import AiBox
from viewer_files import FileBox
from viewer_more import More
from viewer_open import OpenBox
from viewer_shot import ShotBox

OUTPUT = ROOT / "output"
DEFAULT_SEC, MIN_SEC, MAX_SEC = 10, 5, 3600
FILTERS = ("전체", "안 읽은 글", "저장 안 한 글", "메모 있는 글", "PDF 있는 글",
           "별표", "복습할 글", "요약 있는 글")


def read_index(path):
    """index.json을 읽어 (책 이름, 항목들)을 돌려준다. 인덱스가 아니면 예외."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = [{"title": str(i["title"]), "url": str(i["url"]),
              "depth": int(i.get("depth", 0))} for i in data["items"]]
    if not all(i["url"].startswith(("http://", "https://")) for i in items):
        raise ValueError("웹 주소가 아닌 항목이 있습니다.")
    return str(data.get("book", "")), items


def find_indexes(folder):
    """폴더와 그 아래 3단계까지의 인덱스를 찾아 [(경로, 책 이름, 글 수)]를 돌려준다."""
    out = []
    for pattern in ("index.json", "*/index.json", "*/*/index.json", "*/*/*/index.json"):
        for p in sorted(Path(folder).glob(pattern)):
            try:
                book, items = read_index(p)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue  # 다른 프로그램의 index.json
            if items:
                out.append((p, book or p.parent.name, len(items)))
    return out


class Notice(ttk.Label):
    """내용이 있을 때만 나타나는 알림 띠."""

    def configure(self, *a, **k):
        r = super().configure(*a, **k)
        if "text" in k:
            if k["text"]:
                self.pack(fill="x", pady=(0, 8))
            else:
                self.pack_forget()
                self.master.configure(height=1)  # 빈 틀이 자리를 차지하지 않게 한다
        return r

    config = configure


class Viewer(More, AiBox, ShotBox, FileBox, HelpPdf, OpenBox, tk.Tk):
    read_index = staticmethod(read_index)

    def __init__(self, output=OUTPUT):
        super().__init__()
        self.title("인덱스 뷰어")
        self.k = self.winfo_fpixels("1i") / 96  # 화면 배율
        self.geometry(f"{self.px(1000)}x{min(self.px(980), self.winfo_screenheight() - self.px(90))}")
        self.minsize(self.px(660), self.px(200))
        self.output = Path(output)
        self.items, self.done, self.path, self.book = [], set(), None, ""
        self.note, self.visible, self.books, self.rows = None, [], [], 0
        self.memo_url, self.memo_job = None, None
        self.hot, self.keys = None, queue.Queue()
        self.setup_more()
        self.setup_ai()
        self.setup_shot()
        self.setup_help()
        self.setup_open()
        self.before = {}  # 나란히 배치하기 전의 창 위치 {창: (원래, 배치한 자리)}

        self.tabs, self.states = {}, queue.Queue()
        self.timer, self.waiting = None, False
        self.fresh = None  # 시작 번호로 골랐지만 아직 열지 않은 글
        self.fetched = queue.Queue()
        for name in ("one", "solo", "hot_on", "side"):
            key = {"one": "one_tab", "hot_on": "hotkey"}.get(name, name)
            setattr(self, name, tk.BooleanVar(value=self.read_option(key)))
        px, side = self.px, 12

        def row(top=0, bottom=0):
            return ttk.Frame(self, padding=(px(side), px(top), px(side), px(bottom)))

        # 책과 진도
        first = row(6, 8)
        line1 = ttk.Frame(first)
        line1.pack(fill="x")
        self.book_box = ttk.Combobox(line1, state="readonly", postcommand=self.fill_books)
        self.book_box.pack(side="left", fill="x", expand=True)
        self.book_box.bind("<<ComboboxSelected>>", self.on_book)
        ttk.Button(line1, text="HTML에서 추가", command=self.add_index).pack(side="left", padx=(px(8), 0))
        self.progress = ttk.Progressbar(first, maximum=100)
        self.progress.pack(fill="x", pady=(px(8), px(4)))
        self.info = ttk.Label(first, text="[파일] 메뉴에서 인덱스를 불러오세요.", style="Sub.TLabel")
        self.info.pack(anchor="w")

        # 열기 방식
        top = row(0, 6)
        for text, var, cmd in (("단독 브라우저", self.solo, self.toggle_solo),
                               ("한 개 탭에서 열기", self.one, self.toggle_one),
                               ("나란히 배치", self.side, self.toggle_side),
                               ("F7/F8 단축키", self.hot_on, self.toggle_hotkey)):
            ttk.Checkbutton(top, text=text, variable=var, command=cmd).pack(side="left", padx=(0, px(14)))

        line = row(0, 6)
        ttk.Label(line, text="URL", style="Sub.TLabel").pack(side="left")
        self.url = tk.StringVar()
        self.url_entry = ttk.Entry(line, textvariable=self.url)
        self.url_entry.pack(side="left", fill="x", expand=True, padx=px(8))
        self.url_entry.bind("<Return>", lambda e: self.make_index())
        self.b_url = ttk.Button(line, text="인덱스 생성", command=self.make_index)
        self.b_url.pack(side="left")

        auto = row(0, 6)
        ttk.Label(auto, text="주기(초)", style="Sub.TLabel").pack(side="left", padx=(0, px(6)))
        self.sec = tk.StringVar(value=str(self.read_sec()))
        ttk.Button(auto, text="−1", width=3, command=lambda: self.change_sec(-1)).pack(side="left")
        box = ttk.Spinbox(auto, from_=MIN_SEC, to=MAX_SEC, width=5, textvariable=self.sec,
                          command=self.apply_sec)
        box.pack(side="left", padx=px(4))
        # 직접 입력은 Enter를 누르거나 칸을 벗어날 때 반영한다
        box.bind("<Return>", lambda e: self.apply_sec())
        box.bind("<FocusOut>", lambda e: self.apply_sec())
        ttk.Button(auto, text="+1", width=3, command=lambda: self.change_sec(1)).pack(side="left")
        self.b_auto = ttk.Button(auto, text="자동 시작", command=self.toggle_auto)
        self.b_auto.pack(side="left", padx=px(8))
        ttk.Label(auto, text="시작 번호", style="Sub.TLabel").pack(side="left", padx=(px(10), px(6)))
        self.start_no = tk.StringVar(value="1")
        begin = ttk.Entry(auto, width=5, textvariable=self.start_no)
        begin.pack(side="left")
        begin.bind("<Return>", lambda e: self.go_start())
        ttk.Button(auto, text="지정", width=5, command=self.go_start).pack(side="left", padx=px(4))

        notice_box = ttk.Frame(self)
        self.notice = Notice(notice_box, style="Bad.TLabel")
        self.poll_job = self.after(150, self.poll)

        find = row(0, 8)
        ttk.Label(find, text="검색", style="Sub.TLabel").pack(side="left", padx=(0, px(6)))
        self.query = tk.StringVar()
        self.find_entry = ttk.Entry(find, textvariable=self.query)
        self.find_entry.pack(side="left", fill="x", expand=True)
        self.find_entry.bind("<Escape>", lambda e: self.clear_filter())
        self.filter = tk.StringVar(value=FILTERS[0])
        ttk.Combobox(find, state="readonly", width=13, values=FILTERS,
                     textvariable=self.filter).pack(side="left", padx=px(8))
        ttk.Button(find, text="해제", width=5, command=self.clear_filter).pack(side="left")
        self.found_info = ttk.Label(find, style="Sub.TLabel")
        self.found_info.pack(side="left", padx=(px(8), 0))

        mid = row()
        self.tree = ttk.Treeview(mid, columns=("fold", "no", "title", "star", "read", "memo", "ai", "pdf", "done"),
                                 show="headings", selectmode="browse")
        for c, text, width, anchor in (
                ("fold", "장", 76, "w"), ("no", "번호", 54, "e"), ("title", "제목", 420, "w"),
                ("star", "★", 44, "center"), ("read", "읽음", 54, "center"),
                ("memo", "메모", 54, "center"), ("ai", "요약", 54, "center"), ("pdf", "PDF", 54, "center"),
                ("done", "저장", 54, "center")):
            self.tree.heading(c, text=text, anchor=anchor)
            self.tree.column(c, width=px(width), minwidth=px(40), stretch=c == "title", anchor=anchor)
        sb = ttk.Scrollbar(mid, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Button-1>", self.on_click)
        # 습관적으로 더블클릭해도 두 번 열리지 않게 두 번째 클릭은 무시
        self.tree.bind("<Double-1>", lambda e: "break")
        self.tree.bind("<Return>", lambda e: self.open_selected())
        self.tree.bind("<space>", lambda e: self.toggle_done())

        note_frame = row(8, 0)
        self.memo_label = ttk.Label(note_frame, text="메모 (글을 선택하세요)", style="Head.TLabel")
        self.memo_label.pack(anchor="w", pady=(0, px(4)))
        self.memo = tk.Text(note_frame, height=3, undo=True, state="disabled", padx=px(8), pady=px(6))
        self.memo.pack(fill="x")
        self.memo.bind("<KeyRelease>", self.memo_later)
        self.memo.bind("<FocusOut>", lambda e: self.flush_memo())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_memo())
        self.query.trace_add("write", lambda *a: self.apply_filter())
        self.filter.trace_add("write", lambda *a: self.apply_filter())

        ai_frame = row(8, 0)
        self.build_ai(ai_frame)
        shot_frame = row(8, 0)
        self.build_shot(shot_frame)

        bar = row(8, 4)
        ttk.Button(bar, text="◀ 이전 글", command=lambda: self.step(-1)).pack(side="left")
        ttk.Button(bar, text="열기", command=self.open_selected).pack(side="left", padx=px(8))
        ttk.Button(bar, text="다음 글 ▶", style="Accent.TButton",
                   command=lambda: self.step(1)).pack(side="left")
        self.b_back = ttk.Button(bar, text="원래 크기", command=self.toggle_mini)
        ttk.Button(bar, text="저장함 표시", command=self.toggle_done).pack(side="right")
        ttk.Button(bar, text="★ 별표", command=self.toggle_star).pack(side="right", padx=px(8))
        status = ttk.Frame(self)
        self.auto_info = ttk.Label(status, style="Status.TLabel")
        self.auto_info.pack(fill="x")

        menubar = ttk.Frame(self, padding=(px(6), px(4), px(6), 0))
        self.build_menus(menubar)
        self.tree.bind("<Button-3>", self.on_right)
        self.frames = {"menu": menubar, "first": first, "top": top, "line": line, "auto": auto,
                       "find": find, "notice": notice_box, "mid": mid, "bar": bar,
                       "note": note_frame, "ai": ai_frame, "shot": shot_frame, "status": status}
        self.bind("<Configure>", self.fit)
        self.bind("<F1>", lambda e: self.help_window())
        self.bind("<Control-f>", lambda e: self.focus_find())
        self.bind("<Control-o>", lambda e: self.files_window())
        self.bind("<Control-m>", lambda e: self.toggle_mini())
        for key, d in (("plus", 1), ("equal", 1), ("minus", -1)):
            self.bind(f"<Control-{key}>", lambda e, d=d: self.change_font(d))
        self.apply_view()
        self.daily_backup()

        # 마지막에 보던 책, 없으면 가장 최근 인덱스를 자동으로 불러온다
        found = sorted(self.output.glob("*/*/index.json"), key=lambda p: p.stat().st_mtime)
        last = self.read_options().get("last_book")
        if isinstance(last, str) and Path(last).is_file():
            found.append(Path(last))
        if found:
            self.load(found[-1])
        if self.hot_on.get():
            self.toggle_hotkey()

    def px(self, v):
        return round(v * self.k)

    # ---------- 책 전환 ----------
    def fill_books(self):
        self.books = find_indexes(self.output)
        if self.path and all(p.resolve() != self.path.resolve() for p, _, _ in self.books):
            self.books.append((self.path, self.book or self.path.parent.name, len(self.items)))
        self.book_box["values"] = [f"{b}  ({n}개)" for _, b, n in self.books]
        for k, (p, _, _) in enumerate(self.books):
            if self.path and p.resolve() == self.path.resolve():
                self.book_box.current(k)

    def on_book(self, event=None):
        k = self.book_box.current()
        if 0 <= k < len(self.books):
            self.load(self.books[k][0])
        self.tree.focus_set()

    # ---------- 검색·필터 ----------
    def apply_filter(self):
        if not self.note:
            return
        words = [w for w in self.query.get().casefold().split() if w != "#"]
        kind = self.filter.get()
        self.visible, self.reach = [], []
        # 검색 중에는 접힌 장도 보여 준다
        plain = not words and kind == FILTERS[0]
        hidden = {k for c, kids in self.kids.items() if self.items[c]["url"] in self.collapsed
                  for k in kids} if plain else set()
        for n, it in enumerate(self.items):
            u, title = it["url"], it["title"].casefold()
            tags = [t.casefold() for t in self.note.tags.get(u, [])]
            ok = all(w[1:] in tags if w[0] == "#" else w in title for w in words) and {
                "별표": u in self.note.stars, "요약 있는 글": u in self.note.summaries, "복습할 글": study.review_due(self.note, u),
                "안 읽은 글": u not in self.note.read, "저장 안 한 글": u not in self.done,
                "메모 있는 글": u in self.note.notes, "PDF 있는 글": self.note.pdf(u) is not None,
            }.get(kind, True)
            if ok:
                self.reach.append(n)  # 접혀 있어도 다음 글로는 갈 수 있다
            if ok and n not in hidden:
                self.tree.move(str(n), "", len(self.visible))
                self.visible.append(n)
            else:
                self.tree.detach(str(n))
        cur = self.current()
        if cur is not None and cur not in self.visible:
            self.tree.selection_set(())  # 안 보이는 글이 Enter로 열리지 않게 한다
            if cur not in self.reach:
                self.fresh = None
            if self.waiting:
                self.stop_auto("선택한 글이 걸러져 알림을 멈췄습니다.")
        part = len(self.visible) < len(self.items)
        self.found_info.configure(text=f"{len(self.visible)}/{len(self.items)}개 표시" if part else "")

    def clear_filter(self):
        self.query.set("")
        self.filter.set(FILTERS[0])

    def neighbor(self, cur, d):
        """걸러진 목록 안에서 다음/이전 글."""
        if cur is None:
            return self.reach[0] if self.reach else None
        if d > 0:
            return next((n for n in self.reach if n > cur), None)
        return next((n for n in reversed(self.reach) if n < cur), None)

    # ---------- 표시 ----------
    def marks(self, n):
        u = self.items[n]["url"]
        for c, on in (("star", u in self.note.stars), ("read", u in self.note.read), ("memo", u in self.note.notes), ("ai", u in self.note.summaries),
                      ("pdf", self.note.pdf(u) is not None), ("done", u in self.done)):
            self.tree.set(str(n), c, ("★" if c == "star" else "✔") if on else "")
        self.tree.item(str(n), tags=[tag for tag, on in (
            ("chapter", n in self.kids), ("odd", n % 2 and n not in self.kids),
            ("read", u in self.note.read)) if on])

    def toggle_read(self):
        n = self.current()
        if n is not None:
            self.note.toggle_read(self.items[n]["url"])
            self.marks(n)
            self.show_info()

    # ---------- 메모 ----------
    def show_memo(self):
        self.flush_memo()
        n = self.current()
        self.memo_url = None if n is None else self.items[n]["url"]
        self.memo.configure(state="normal")
        self.memo.delete("1.0", "end")
        if n is None:
            self.memo_label.configure(text="메모 (글을 선택하세요)")
            self.memo.configure(state="disabled")
        else:
            self.memo_label.configure(text=f"메모: {n + 1}. {self.items[n]['title']}")
            self.memo.insert("1.0", self.note.notes.get(self.memo_url, ""))
        self.memo.edit_reset()
        if self.ai_url != self.memo_url or self.memo_url is None:
            self.ai_selected()

    def memo_later(self, event=None):
        if self.memo_job:
            self.after_cancel(self.memo_job)
        self.memo_job = self.after(800, self.flush_memo)

    def flush_memo(self):
        if self.memo_job:
            self.after_cancel(self.memo_job)
            self.memo_job = None
        if self.memo_url is None or self.note is None:
            return
        try:
            changed = self.note.set_note(self.memo_url, self.memo.get("1.0", "end"))
        except OSError as e:
            self.notice.configure(text=f"메모 저장 실패: {e}")
            return
        if changed:
            for n, it in enumerate(self.items):
                if it["url"] == self.memo_url:
                    self.marks(n)

    # ---------- PDF ----------
    def link_pdf(self, url, path):
        self.note.files[url] = str(path)
        self.done.add(url)  # 저장한 글로 표시

    def after_link(self):
        self.note.save()
        self.save_done()
        for n in range(len(self.items)):
            self.marks(n)
        self.show_info()

    def choose_pdf(self):
        n = self.current()
        p = n is not None and filedialog.askopenfilename(title="이 글을 저장한 PDF",
                                                         filetypes=[("PDF", "*.pdf")])
        if p:
            self.link_pdf(self.items[n]["url"], Path(p).resolve())
            self.after_link()

    def unlink_pdf(self):
        n = self.current()
        if n is not None and self.note.files.pop(self.items[n]["url"], None):
            self.note.save()  # 연결만 지우고 파일은 그대로 둔다
            self.marks(n)

    def open_pdf(self):
        n = self.current()
        if n is None:
            return
        p = self.note.pdf(self.items[n]["url"])
        if p:
            os.startfile(p)
        else:
            self.notice.configure(text="연결된 PDF가 없거나 파일이 옮겨졌습니다.")

    def choose_pdf_dir(self):
        d = self.items and filedialog.askdirectory(title="PDF를 저장한 폴더", mustexist=True)
        if d:
            self.match_pdf_dir(d)

    def match_pdf_dir(self, folder):
        linked = {u for u in self.note.files if self.note.pdf(u)}
        try:
            found = reading.match_pdfs(folder, self.items, self.book, linked)
        except OSError as e:
            self.notice.configure(text=f"폴더를 읽지 못했습니다: {e}")
            return
        for u, p in found.items():
            self.link_pdf(u, p)
        if found:
            self.after_link()
        self.notice.configure(text="")
        self.auto_info.configure(text=f"PDF {len(found)}개를 연결했습니다.")

    # ---------- 목차 비교 ----------
    def choose_compare(self):
        p = self.items and filedialog.askopenfilename(title="새로 저장한 책 페이지",
                                                      filetypes=[("HTML", "*.html *.htm")])
        if not p:
            return
        try:
            data = index_import.read_html(p)
        except (OSError, ValueError) as e:
            self.notice.configure(text=f"비교 실패: {e}")
            return
        self.compare(data)

    def compare(self, data):
        try:
            mine = json.loads(self.path.read_text(encoding="utf-8")).get("bookUrl")
        except (OSError, ValueError, AttributeError):
            mine = None
        if mine != data["bookUrl"]:
            self.notice.configure(text=f"다른 책입니다: {data['book']}. 책을 먼저 바꾼 뒤 비교하세요.")
            return
        self.notice.configure(text="")
        added, removed, renamed = reading.diff(self.items, data["items"])
        lines = [f"추가된 글 {len(added)}개"] + [f"  + {i['title']}" for i in added]
        lines += ["", f"빠진 글 {len(removed)}개 (반영해도 목록에 남깁니다)"] + [f"  - {i['title']}" for i in removed]
        lines += ["", f"제목이 바뀐 글 {len(renamed)}개"] + [f"  {a}  →  {i['title']}" for a, i in renamed]
        win = tk.Toplevel(self)
        win.title("목차 변경 비교")
        win.transient(self)
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        out = tk.Text(box, width=80, height=20)
        out.insert("1.0", "\n".join(lines))
        out.configure(state="disabled")
        out.pack(fill="both", expand=True, pady=(0, 8))

        def ok():
            win.destroy()
            self.import_index(data, 1)
        same_place = self.output.resolve() in self.path.resolve().parents
        ttk.Button(box, text="새 목차 반영", command=ok,
                   state="normal" if (added or renamed) and same_place else "disabled").pack(side="right")
        ttk.Button(box, text="닫기", command=win.destroy).pack(side="right", padx=6)
        if self.running():
            self.stop_auto()
        self.paint(win)
        win.grab_set()
        return "\n".join(lines), ok

    # ---------- 단축키와 창 배치 ----------
    def toggle_hotkey(self):
        if self.hot:
            self.hot.stop()
            self.hot = None
        if self.hot_on.get():
            self.hot = desktop.Hotkeys(self.keys.put)
            if self.hot.error:
                self.notice.configure(text=self.hot.error)
                self.hot = None
                self.hot_on.set(False)
        self.save_option()

    def toggle_side(self):
        self.save_option()
        self.auto_info.configure(text="")
        if not self.side.get():
            self.unarrange()
        elif not self.arrange():
            self.auto_info.configure(
                text="글을 열어 단독 브라우저가 뜨면 나란히 배치합니다." if self.solo.get() else
                "나란히 배치하려면 [단독 브라우저]를 켜세요.")

    def arrange(self):
        h = desktop.browser_window(onetab.SOLO_PROFILE)
        if not h:
            return False
        mine, gui = int(self.wm_frame(), 16), desktop.win32gui
        try:
            for w in (mine, h):
                # 이미 배치된 창이면 처음 기억한 원래 자리를 유지한다
                old = self.before.get(w)
                if not old or not desktop.same_rect(gui.GetWindowRect(w), old[1]):
                    self.before[w] = (desktop.placement(w), None)
            desktop.side_by_side(mine, h, min_width=self.px(700))
            for w in (mine, h):
                self.before[w] = (self.before[w][0], gui.GetWindowRect(w))
        except gui.error:
            self.before.pop(h, None)  # 그사이 창이 닫힘
            return False
        return True

    def unarrange(self):
        for w, (saved, arranged) in self.before.items():
            try:
                if arranged:
                    desktop.restore(w, saved, arranged)
            except desktop.win32gui.error:
                pass  # 이미 닫힌 창
        self.before.clear()

    def arrange_later(self, tries=20, again=2):
        """전용 창이 뜰 때까지 기다렸다가 배치한다.

        Chrome이 뜨면서 스스로 위치를 다시 잡을 수 있어 잠시 뒤 다시 확인한다.
        """
        if not (self.side.get() and self.solo.get()):
            return
        if not self.arrange():
            if tries:
                self.after(500, lambda: self.arrange_later(tries - 1, again))
        elif again:
            self.after(700, lambda: self.arrange_later(0, again - 1))

    def destroy(self):
        self.after_cancel(self.poll_job)
        if self.batch_job:
            self.after_cancel(self.batch_job)
        if self.ai_wait:
            self.after_cancel(self.ai_wait)
            self.ai_wait = None
        if self.ai_job:
            self.ai_job.cancel()
        self.flush_memo()
        self.clock_stop()
        if self.hot:
            self.hot.stop()
            self.hot = None
        super().destroy()

    def choose(self):
        p = filedialog.askopenfilename(
            initialdir=self.output if self.output.exists() else None,
            filetypes=[("인덱스", "index.json"), ("JSON", "*.json")])
        if p:
            self.load(Path(p))

    def choose_dir(self):
        d = filedialog.askdirectory(title="인덱스가 들어 있는 폴더 (상위 폴더도 가능)", mustexist=True,
                                    initialdir=self.output if self.output.exists() else None)
        if d:
            self.load_dir(d)

    def load_dir(self, folder):
        found = find_indexes(folder)
        self.notice.configure(text="" if found else
                              "이 폴더와 아래 3단계 안에서 인덱스를 찾지 못했습니다.")
        if len(found) == 1:
            self.load(found[0][0])
        elif found:
            return self.ask_book(found)

    def ask_book(self, found):
        win = tk.Toplevel(self)
        win.title("책 선택")
        win.transient(self)
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=f"인덱스 {len(found)}개를 찾았습니다. 불러올 책을 고르세요.").pack(anchor="w")
        lst = tk.Listbox(box, width=70, height=min(15, len(found)), exportselection=False)
        for p, book, n in found:
            lst.insert("end", f"{book}  ({n}개)  -  {p.parent.parent.name}")
        lst.selection_set(0)
        lst.pack(fill="both", expand=True, pady=8)

        def ok(event=None):
            sel = lst.curselection()
            if sel:
                win.destroy()
                self.load(found[sel[0]][0])
        lst.bind("<Double-1>", ok)
        lst.bind("<Return>", ok)
        ttk.Button(box, text="불러오기", command=ok).pack(side="right")
        ttk.Button(box, text="취소", command=win.destroy).pack(side="right", padx=6)
        if self.running():
            self.stop_auto()
        self.paint(win)
        win.grab_set()
        lst.focus_set()
        return lst, ok

    def to_clipboard(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update_idletasks()

    def export_items(self):
        self.flush_memo()
        return [{**i, "memo": self.note.notes.get(i["url"], "")} for i in self.items]

    def copy_list(self, make, label):
        if not self.items:
            self.auto_info.configure(text="뽑을 목록이 없습니다.")
            return
        self.to_clipboard(make(self.export_items()))
        self.auto_info.configure(text=f"{label}: {len(self.items)}개")

    def copy_one(self, key):
        n = self.current()
        if n is not None:
            self.to_clipboard(self.items[n][key])
            self.auto_info.configure(text=f"{n + 1}번 복사함")

    def on_right(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.select(int(row))  # 선택만 하고 열지 않는다
            self.popup.tk_popup(event.x_root, event.y_root)

    def save_list(self, make):
        if not self.items:
            self.auto_info.configure(text="뽑을 목록이 없습니다.")
            return
        types = [("텍스트", "*.txt")]
        if make in (export.as_both, export.as_memo):
            types += [("엑셀용 CSV", "*.csv"), ("마크다운", "*.md")]
        name = {export.as_text: "목록_텍스트", export.as_urls: "목록_URL",
                export.as_memo: "목록_메모"}.get(make, "목록_텍스트_URL")
        p = filedialog.asksaveasfilename(initialdir=self.path.parent, initialfile=name,
                                         defaultextension=".txt", filetypes=types)
        if not p:
            return
        try:
            items = self.export_items()
            if make is not export.as_memo:
                items = self.items  # 메모를 고르지 않았으면 넣지 않는다
            export.save(items, p, make)
        except OSError as e:
            self.notice.configure(text=f"저장 실패: {e}")
            return
        self.notice.configure(text="")
        self.auto_info.configure(text=f"{len(self.items)}개 저장함: {Path(p).name}")
        self.saved_file(p)

    def make_index(self):
        if str(self.b_url["state"]) == "disabled":
            return
        try:
            url = url_index.check_url(self.url.get())
        except ValueError as e:
            self.notice.configure(text=str(e))
            return
        if url_index.no_auto(url):
            self.open_url(url)
            self.notice.configure(text="이 사이트는 자동 접속을 거부합니다. 열린 페이지를 Ctrl+S로 저장한 뒤 "
                                       "[HTML에서 추가]를 누르세요.")
            return
        self.b_url.configure(state="disabled")
        self.notice.configure(text="읽는 중...")

        def work():
            try:
                self.fetched.put(url_index.fetch_index(url))
            except Exception as e:
                self.fetched.put(str(e))
        threading.Thread(target=work, daemon=True).start()

    def add_index(self):
        p = filedialog.askopenfilename(title="브라우저에서 Ctrl+S로 저장한 책 페이지",
                                       filetypes=[("HTML", "*.html *.htm")])
        if not p:
            return
        try:
            data = index_import.read_html(p)
        except (OSError, ValueError) as e:
            self.notice.configure(text=f"추가 실패: {e}")
            return
        self.ask_start(data)

    def ask_start(self, data):
        win = tk.Toplevel(self)
        win.title("시작 글 선택")
        win.transient(self)
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=f"{data['book']} - {len(data['items'])}개\n"
                            "고른 글부터 끝까지 목록에 추가합니다.").pack(anchor="w")
        combo = ttk.Combobox(box, state="readonly", width=60, values=[
            f"{i['no']}. {'    ' * i['depth']}{i['title']}" for i in data["items"]])
        combo.current(0)
        combo.pack(fill="x", pady=8)

        def ok():
            start = combo.current() + 1
            win.destroy()
            self.import_index(data, start)
        ttk.Button(box, text="추가", command=ok).pack(side="right")
        ttk.Button(box, text="취소", command=win.destroy).pack(side="right", padx=6)
        if self.running():
            self.stop_auto()
        self.paint(win)
        win.grab_set()
        return combo, ok

    def import_index(self, data, start):
        try:
            path, added = index_import.save(data, start, self.output)
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.notice.configure(text=f"추가 실패: {e}")
            return
        self.load(path)
        self.notice.configure(text="")
        self.auto_info.configure(text=f"{added}개 추가함")

    def go_start(self):
        """시작 번호의 글을 선택만 한다. 여는 것은 다음 글 열기나 자동 시작이 한다."""
        try:
            n = int(self.start_no.get()) - 1
        except ValueError:
            n = -1
        if not 0 <= n < len(self.items):
            self.auto_info.configure(text=f"시작 번호는 1~{len(self.items)} 사이로 입력하세요.")
            return
        if n not in self.reach:
            self.clear_filter()
        self.select(n)
        self.fresh = n
        self.auto_info.configure(text=f"{n + 1}번부터 시작합니다. [다음 글 ▶]를 누르세요.")

    def load(self, path):
        try:
            book, items = read_index(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.info.configure(text=f"불러오기 실패: {e}")
            return
        if self.running():
            self.stop_auto()
        if self.batch:
            if self.ai_job and self.ai_job.shot:
                self.ai_job.cancel()
            self.batch_stop("책이 바뀌어 멈춤")
        self.flush_memo()  # 이전 책의 메모와 시간을 먼저 저장
        self.clock_stop()
        self.memo_url = self.ai_url = None
        self.path, self.items, self.fresh = Path(path), items, None
        self.note = reading.Reading(self.path)
        try:
            self.done = set(json.loads(self.done_file().read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            self.done = set()
        self.book = book
        # 검색으로 숨긴 행은 get_children에 없으므로 번호로 모두 지운다
        self.tree.delete(*[str(n) for n in range(self.rows) if self.tree.exists(str(n))])
        self.rows = len(items)
        for n, it in enumerate(items):
            self.tree.insert("", "end", iid=str(n), values=(
                "", n + 1, "    " * it["depth"] + it["title"], "", "", "", "", "", ""))
        self.kids, self.collapsed = study.chapters(items), set()
        for n in range(len(items)):
            self.marks(n)
        self.clear_filter()
        self.apply_filter()
        self.show_info()
        self.fill_books()
        self.show_memo()
        self.save_option()
        # 이어 보기: 마지막에 연 글을 선택만 해 둔다
        last = next((n for n, it in enumerate(items) if it["url"] == self.note.last), None)
        if last is not None:
            self.select(last)
            self.start_no.set(str(last + 1))
            self.auto_info.configure(text=f"이어 보기: {last + 1}번")

    def done_file(self):
        return self.path.with_name("saved.json")

    def show_info(self):
        n = sum(i["url"] in self.done for i in self.items)
        total, r = len(self.items), sum(i["url"] in self.note.read for i in self.items)
        pct = r * 100 // total if total else 0
        self.progress.configure(value=pct)
        self.info.configure(text=f"읽음 {r}/{total}, {pct}%   저장함 {n}/{total}{self.plan_text()}")
        self.fold_marks()

    def current(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def select(self, n):
        self.unfold_to(n)
        self.tree.selection_set(str(n))
        self.tree.focus(str(n))
        self.tree.see(str(n))

    def on_click(self, event):
        # 제목줄이나 빈 곳을 클릭했을 때는 열지 않는다
        row = self.tree.identify_row(event.y)
        if not row or self.tree.identify_region(event.x, event.y) != "cell":
            return
        self.select(int(row))
        self.fresh = None
        # 제목과 번호 칸만 글을 연다. 나머지 칸은 그 칸의 일만 한다.
        column = self.tree.column(self.tree.identify_column(event.x), "id")
        if column == "memo":
            self.show_memo()
            self.after_idle(self.memo.focus_set)
        else:
            {"done": self.toggle_done, "ai": lambda: None, "read": self.toggle_read,
             "pdf": self.open_pdf, "star": self.toggle_star,
             "fold": self.toggle_fold}.get(column, self.open_selected)()

    def open_selected(self):
        n = self.current()
        if n is not None:
            self.fresh = None
            self.open_url(self.items[n]["url"])
            try:
                self.note.opened(self.items[n]["url"])
            except OSError as e:
                self.notice.configure(text=f"읽기 기록 저장 실패: {e}")
            self.clock_start(self.items[n]["url"])
            self.batch_opened()
            self.marks(n)
            self.show_info()
            if self.running():
                self.schedule()  # 글을 연 시점부터 주기를 다시 센다

    def running(self):
        return self.timer is not None or self.waiting

    def toggle_auto(self):
        if self.running():
            self.stop_auto("중지함")
            return
        if not self.items:
            return
        self.sec.set(str(self.read_sec_input()))
        self.save_option()
        self.b_auto.configure(text="자동 중지")
        # 브라우저로 포커스가 가도 [다음 글 열기]를 바로 누를 수 있게 항상 위에 둔다
        self.attributes("-topmost", True)
        self.tick()

    def stop_auto(self, text=""):
        if self.timer:
            self.after_cancel(self.timer)
        self.timer, self.waiting = None, False
        self.b_auto.configure(text="자동 시작")
        self.attributes("-topmost", self.mini)
        self.auto_info.configure(text=text)

    def schedule(self):
        if self.timer:
            self.after_cancel(self.timer)
        self.waiting = False
        self.started = time.monotonic()
        self.arm()

    def arm(self):
        """글을 연 시점 기준으로 남은 시간만큼 타이머를 건다."""
        if self.timer:
            self.after_cancel(self.timer)
        left = max(0, self.read_sec_input() - (time.monotonic() - self.started))
        self.timer = self.after(int(left * 1000), self.tick)
        self.auto_info.configure(text=f"{round(left)}초 뒤 다음 글")

    def change_sec(self, d):
        self.sec.set(str(self.read_sec_input() + d))
        self.apply_sec()

    def apply_sec(self):
        self.sec.set(str(self.read_sec_input()))
        self.save_option()
        if self.timer:
            self.arm()

    def tick(self):
        self.timer = None
        cur = self.current()
        n = cur if cur is not None and cur == self.fresh else self.neighbor(cur, 1)
        if n is None:
            self.stop_auto("마지막 글까지 끝났습니다.")
            return
        self.select(n)
        if urlsplit(self.items[n]["url"]).hostname in NO_AUTO_HOSTS:
            self.waiting = True  # 사용자가 열 때까지 다음으로 넘어가지 않는다
            self.auto_info.configure(text="자동으로 열지 않는 사이트입니다. [다음 글 ▶]를 누르세요.")
            self.tree.focus_set()
            self.bell()
        else:
            self.timer = ""  # open_selected가 주기를 예약하도록 실행 중으로 표시
            self.open_selected()

    def open_url(self, url):
        solo = self.solo.get()  # 단독 브라우저는 항상 탭 하나를 재사용한다
        if not solo and not self.one.get():
            webbrowser.open(url)
            return
        if solo not in self.tabs:
            # 다른 스레드에서 호출되므로 큐로 받는다
            self.tabs[solo] = OneTab(on_state=self.states.put, solo=solo)
        try:
            starting = solo and self.tabs[solo].clients == 0
            self.tabs[solo].open(url)
            if starting:
                self.arrange_later()
        except (OSError, CDPError) as e:
            self.notice.configure(text=f"단독 브라우저를 열지 못했습니다: {e}")

    def poll(self):
        self.ai_poll()
        self.help_poll()
        while not self.fetched.empty():
            r = self.fetched.get()
            self.b_url.configure(state="normal")
            self.notice.configure(text=f"생성 실패: {r}" if isinstance(r, str) else "")
            if isinstance(r, dict):
                self.ask_start(r)
        while not self.keys.empty():
            d = self.keys.get()
            if self.grab_current() is None:  # 대화상자가 떠 있으면 무시
                self.step(d)
        while not self.states.empty():
            ok = self.states.get()
            if not ok and self.timer is not None:
                self.stop_auto("탭 연결이 없어 자동을 멈췄습니다.")
            self.notice.configure(text="" if ok else
                                  "브라우저의 '인덱스 연결' 탭에서 [글 볼 탭 열기]를 눌러 주세요.")
        self.poll_job = self.after(150, self.poll)

    def option_file(self):
        return self.output / "viewer_option.json"

    def read_options(self):
        try:
            d = json.loads(self.option_file().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def read_option(self, key):
        return bool(self.read_options().get(key))

    def read_sec_input(self):
        try:
            return min(MAX_SEC, max(MIN_SEC, int(self.sec.get())))
        except ValueError:
            return DEFAULT_SEC

    def read_sec(self):
        try:
            return max(MIN_SEC, int(json.loads(
                self.option_file().read_text(encoding="utf-8"))["sec"]))
        except (OSError, ValueError, KeyError, TypeError):
            return DEFAULT_SEC

    def toggle_one(self):
        self.notice.configure(text="")
        self.save_option()

    def toggle_solo(self):
        self.toggle_one()
        if self.solo.get() and self.side.get():
            self.toggle_side()  # 이미 떠 있는 전용 창이 있으면 바로 배치

    def save_option(self):
        self.output.mkdir(parents=True, exist_ok=True)
        self.option_file().write_text(json.dumps({
            "one_tab": self.one.get(), "solo": self.solo.get(), "sec": self.read_sec_input(),
            "hotkey": self.hot_on.get(), "side": self.side.get(),
            **self.more_options(), **self.ai_options(), "recent": self.recent,
            "last_book": str(self.path.resolve()) if self.path else None,
        }, ensure_ascii=False), encoding="utf-8")

    def step(self, d):
        if not self.items:
            return
        cur = self.current()
        n = self.neighbor(cur, d)
        if d == 1 and cur is not None and (self.waiting or cur == self.fresh):
            n = cur  # 다음 글이 이미 선택된 상태이므로 건너뛰지 않는다
        if n is not None:
            self.select(n)
            self.open_selected()

    def toggle_done(self):
        n = self.current()
        if n is None:
            return
        self.done ^= {self.items[n]["url"]}
        self.marks(n)
        self.save_done()
        self.show_info()

    def save_done(self):
        self.done_file().write_text(json.dumps(sorted(self.done), indent=2), encoding="utf-8")


sharp = theme.sharp

if __name__ == "__main__":
    sharp()
    Viewer().mainloop()
