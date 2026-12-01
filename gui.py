"""화면 실행: 주소 입력 → 인덱스 추출 → (선택) → 캡처."""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from crawler import OUTPUT, Crawler


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("구조별 크롤러 - 위키독스")
        self.geometry("820x680")
        self.q = queue.Queue()
        self.stop = threading.Event()
        self.worker = None
        self.out = OUTPUT
        self.loaded_url = None

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="책 주소").pack(side="left")
        self.url = tk.StringVar(value="https://wikidocs.net/book/22343")
        ttk.Entry(top, textvariable=self.url).pack(side="left", fill="x", expand=True, padx=6)
        self.b_index = ttk.Button(top, text="1. 인덱스 추출", command=self.do_index)
        self.b_index.pack(side="left")

        opt = ttk.Frame(self, padding=(8, 0))
        opt.pack(fill="x")
        self.force = tk.BooleanVar(value=False)
        self.delay = tk.DoubleVar(value=2.0)
        ttk.Checkbutton(opt, text="이미 받은 글도 다시", variable=self.force).pack(side="left", padx=8)
        ttk.Label(opt, text="글 사이 대기(초)").pack(side="left")
        ttk.Spinbox(opt, from_=1, to=30, increment=0.5, width=5,
                    textvariable=self.delay).pack(side="left", padx=4)

        mid = ttk.Frame(self, padding=8)
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("title", "state"), show="headings",
                                 selectmode="extended")
        self.tree.heading("title", text="인덱스 (Ctrl/Shift+클릭으로 일부 선택)")
        self.tree.heading("state", text="상태")
        self.tree.column("title", width=620)
        self.tree.column("state", width=90, stretch=False, anchor="center")
        sb = ttk.Scrollbar(mid, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        bar = ttk.Frame(self, padding=(8, 0))
        bar.pack(fill="x")
        self.b_all = ttk.Button(bar, text="2. 전체 캡처", command=lambda: self.do_capture(False))
        self.b_sel = ttk.Button(bar, text="선택만 캡처", command=lambda: self.do_capture(True))
        self.b_stop = ttk.Button(bar, text="중지", command=self.stop.set)
        for w in (self.b_all, self.b_sel, self.b_stop):
            w.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="폴더 열기", command=self.open_dir).pack(side="right")

        self.logbox = tk.Text(self, height=9, state="disabled")
        self.logbox.pack(fill="x", padx=8, pady=8)
        self.set_busy(False)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll)

    def set_busy(self, busy):
        for w in (self.b_index, self.b_all, self.b_sel):
            w.configure(state="disabled" if busy else "normal")
        self.b_stop.configure(state="normal" if busy else "disabled")

    def log(self, text):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", text + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def open_dir(self):
        self.out.mkdir(parents=True, exist_ok=True)
        os.startfile(self.out)

    def do_index(self):
        self.start(index_only=True)

    def do_capture(self, selected):
        select = None
        if selected:
            select = {int(i) for i in self.tree.selection()}
            if not select:
                self.log("캡처할 항목을 먼저 선택하세요.")
                return
            if self.url.get().strip() != self.loaded_url:
                self.log("주소가 바뀌었습니다. 인덱스를 다시 추출하세요.")
                return
        self.start(select=select)

    def start(self, select=None, index_only=False):
        # tkinter 값은 메인 스레드에서만 읽는다
        try:
            url, delay = self.url.get().strip(), max(1.0, self.delay.get())
            c = Crawler(url, 2, delay, self.force.get(),
                        log=lambda s: self.q.put(("log", s)),
                        should_stop=self.stop.is_set,
                        on_item=lambda it, st: self.q.put(("item", it["no"], st)))
        except (ValueError, tk.TclError) as e:
            self.log(f"오류: {e}")
            return
        self.stop.clear()
        self.set_busy(True)

        extract = c._extract_index

        def extract_and_show(b):
            extract(b)
            self.q.put(("index", url, c.index["items"], c.out))
        c._extract_index = extract_and_show

        def work():
            try:
                c.run(select, index_only)
            except Exception as e:
                self.q.put(("log", f"오류: {e}"))
            self.q.put(("done",))
        self.worker = threading.Thread(target=work)
        self.worker.start()

    def poll(self):
        while not self.q.empty():
            m = self.q.get()
            if m[0] == "log":
                self.log(m[1])
            elif m[0] == "index":
                _, self.loaded_url, items, self.out = m
                keep = self.tree.selection()
                self.tree.delete(*self.tree.get_children())
                for it in items:
                    state = "받음" if (self.out / it["file"]).exists() else ""
                    self.tree.insert("", "end", iid=str(it["no"]),
                                     values=("    " * it["depth"] + it["title"], state))
                self.tree.selection_set([i for i in keep if self.tree.exists(i)])
            elif m[0] == "item" and self.tree.exists(str(m[1])):
                self.tree.set(str(m[1]), "state", m[2])
                self.tree.see(str(m[1]))
            elif m[0] == "done":
                self.set_busy(False)
        self.after(100, self.poll)

    def on_close(self):
        # 작업 중이면 멈추게 하고, 브라우저가 정리된 뒤 닫는다
        self.stop.set()
        if self.worker and self.worker.is_alive():
            self.after(200, self.on_close)
        else:
            self.destroy()


if __name__ == "__main__":
    App().mainloop()
