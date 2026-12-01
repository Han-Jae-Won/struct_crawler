"""저장된 파일 창: 캡처, PDF, 요약, 노트, 목록 파일을 모아 보고 연다."""
import os
import subprocess
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

KINDS = {".pdf": "PDF", ".png": "그림", ".docx": "Word", ".txt": "텍스트", ".md": "마크다운", ".csv": "CSV"}
HIDE = {"index.csv"}  # 뷰어가 스스로 쓰는 파일
RECENT = 100


def size_text(n):
    return f"{n / 1048576:.1f}MB" if n >= 1048576 else f"{max(1, round(n / 1024))}KB"


def find_files(folders, extra=()):
    """저장된 파일을 최근 것부터. [(경로, 종류, 크기, 시각)]"""
    paths = {}
    for folder in folders:
        for p in Path(folder).rglob("*"):
            if p.name not in HIDE:
                paths[str(p).casefold()] = p
    for p in extra:
        paths.setdefault(str(p).casefold(), Path(p))
    out = []
    for p in paths.values():
        kind = KINDS.get(p.suffix.lower())
        try:
            s = p.stat()
        except (OSError, ValueError):
            continue  # 옮겼거나 지운 파일
        if kind and p.is_file():
            out.append((p, kind, s.st_size, s.st_mtime))
    return sorted(out, key=lambda v: v[3], reverse=True)


class OpenBox:
    def setup_open(self):
        r = self.read_options().get("recent")
        self.recent = [s for s in r if isinstance(s, str)][:RECENT] if isinstance(r, list) else []
        self.files_win = None

    def saved_file(self, path):
        """저장한 파일을 기억한다 (책 폴더 밖에 저장한 것도 창에 나오도록)."""
        p = str(Path(path).resolve())
        self.recent = [p] + [x for x in self.recent if x.casefold() != p.casefold()][:RECENT - 1]
        self.save_option()
        if self.files_win and self.files_win.winfo_exists():
            self.files_refresh()

    def files_window(self):
        if self.files_win and self.files_win.winfo_exists():
            self.files_win.lift()
            self.files_refresh()
            return self.files_win
        win = self.files_win = tk.Toplevel(self)
        win.title("저장된 파일")
        win.geometry(f"{self.px(860)}x{self.px(600)}")
        win.bind("<Escape>", lambda e: win.destroy())
        win.scope, win.kind, win.query = tk.StringVar(value="이 책"), tk.StringVar(value="전체"), tk.StringVar()
        px = self.px
        top = ttk.Frame(win, padding=(px(12), px(10), px(12), px(6)))
        top.pack(fill="x")
        for var, values in ((win.scope, ("이 책", "모든 책")), (win.kind, ("전체", *KINDS.values()))):
            b = ttk.Combobox(top, state="readonly", width=9, textvariable=var, values=values)
            b.pack(side="left", padx=(0, px(6)))
        entry = ttk.Entry(top, textvariable=win.query)
        entry.pack(side="left", fill="x", expand=True)
        for var in (win.scope, win.kind, win.query):
            var.trace_add("write", lambda *a: self.files_refresh())
        bar = ttk.Frame(win, padding=(px(12), px(6), px(12), px(10)))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="열기", style="Accent.TButton", command=self.files_open).pack(side="right")
        ttk.Button(bar, text="폴더에서 보기", command=self.files_reveal).pack(side="right", padx=px(6))
        ttk.Button(bar, text="새로 고침", command=self.files_refresh).pack(side="right")
        win.info = ttk.Label(bar, style="Sub.TLabel")
        win.info.pack(side="left")
        box = ttk.Frame(win, padding=(px(12), 0))
        box.pack(fill="both", expand=True)
        win.tree = ttk.Treeview(box, columns=("name", "kind", "size", "time", "folder"), show="headings",
                                selectmode="browse")
        for c, text, width, anchor in (("name", "이름", 340, "w"), ("kind", "종류", 70, "center"),
                                       ("size", "크기", 70, "e"), ("time", "저장한 때", 130, "center"),
                                       ("folder", "폴더", 150, "w")):
            win.tree.heading(c, text=text, anchor=anchor)
            win.tree.column(c, width=px(width), stretch=c == "name", anchor=anchor)
        sb = ttk.Scrollbar(box, command=win.tree.yview)
        win.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        win.tree.pack(fill="both", expand=True)
        win.tree.bind("<Double-1>", lambda e: win.tree.identify_row(e.y) and self.files_open())
        win.tree.bind("<Return>", lambda e: self.files_open())
        self.paint(win)
        self.files_refresh()
        win.tree.focus_set()
        return win

    def files_refresh(self):
        win = self.files_win
        if not (win and win.winfo_exists()):
            return
        own = [self.path.parent] if self.path else []
        if win.scope.get() == "이 책":
            linked = list(self.note.files.values()) if self.note else []
            found = find_files(own, linked + self.recent)
        else:
            self.fill_books()
            found = find_files([p.parent for p, _, _ in self.books], self.recent)
        words = win.query.get().casefold().split()
        win.files = [f for f in found if win.kind.get() in ("전체", f[1])
                     and all(w in f[0].name.casefold() for w in words)]
        win.tree.delete(*win.tree.get_children())
        for n, (p, kind, size, at) in enumerate(win.files):
            win.tree.insert("", "end", iid=str(n), values=(
                p.name, kind, size_text(size), time.strftime("%Y-%m-%d %H:%M", time.localtime(at)), p.parent.name))
        if win.files:
            win.tree.selection_set("0")
        win.info.configure(text=f"{len(win.files)}개, {size_text(sum(f[2] for f in win.files))}"
                           if win.files else "저장된 파일이 없습니다.")

    def files_selected(self):
        sel = self.files_win.tree.selection()
        if not sel:
            return None
        p = self.files_win.files[int(sel[0])][0]
        if not p.is_file():
            self.files_refresh()
            self.files_win.info.configure(text="파일이 옮겨졌거나 지워졌습니다.")
            return None
        return p

    def files_open(self):
        p = self.files_selected()
        if p:
            try:
                os.startfile(p)
            except OSError as e:
                self.files_win.info.configure(text=f"열지 못했습니다: {e.strerror or e}")

    def files_reveal(self):
        p = self.files_selected()
        if p:
            subprocess.Popen(f'explorer /select,"{p}"')
