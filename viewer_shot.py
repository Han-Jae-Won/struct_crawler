"""뷰어의 캡처 기능: 그림 저장, PDF 저장, 연속 저장, 요약 크게 보기."""
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import ai
import capture
import url_index
from paths import safe_name

FORMATS = {"PDF": "pdf", "그림": "png"}
OPEN_WAIT = 30      # 연속 저장에서 글이 열리기를 기다리는 시간(초)
PAINT_MS = 1500     # 글을 연 뒤 캡처하기까지


class ShotBox:
    def setup_shot(self):
        self.batch, self.batch_job, self.big = None, None, None
        self.shot_kind = tk.StringVar(value="PDF")

    def build_shot(self, row):
        px = self.px
        ttk.Label(row, text="캡처", style="Head.TLabel").pack(side="left", padx=(0, px(8)))
        ttk.Button(row, text="그림 저장", command=lambda: self.shot_button("png")).pack(side="left")
        ttk.Button(row, text="PDF 저장", command=lambda: self.shot_button("pdf")).pack(
            side="left", padx=px(6))
        ttk.Combobox(row, state="readonly", width=5, values=list(FORMATS),
                     textvariable=self.shot_kind).pack(side="left", padx=(px(10), px(4)))
        self.b_batch = ttk.Button(row, text="연속 저장", command=self.batch_button)
        self.b_batch.pack(side="left")
        ttk.Button(row, text="PDF 합치기", command=self.merge_book).pack(side="left", padx=(px(6), 0))
        ttk.Button(row, text="저장된 파일", command=self.files_window).pack(side="left", padx=(px(6), 0))
        self.shot_info = ttk.Label(row, style="Sub.TLabel")
        self.shot_info.pack(side="left", padx=px(8))

    # ---------- 한 편 저장 ----------
    def shot_path(self, n, ext):
        folder = self.path.parent / ("pdf" if ext == "pdf" else "captures")
        return folder / f"{n + 1:03d}_{safe_name(self.items[n]['title'])}.{ext}"

    def shot_button(self, ext):
        n = self.current()
        if n is None:
            self.shot_info.configure(text="글을 먼저 선택하세요.")
        elif self.ai_job:
            self.shot_info.configure(text="다른 작업이 진행 중입니다.")
        elif not self.shot_path(n, ext).exists() or messagebox.askyesno(
                "다시 저장", f"이미 저장한 파일이 있습니다. 바꿀까요?\n\n{self.shot_path(n, ext).name}", parent=self):
            self.shot(n, ext)

    def shot(self, n, ext, wait=0):
        """열어 둔 글을 캡처해 저장한다. wait초 동안 창이 나타나기를 기다린다."""
        it = self.items[n]
        job = ai.Job()
        job.shot, job.url, job.title, job.path, job.model = ext, it["url"], it["title"], self.path, ""
        job.target, job.batch = self.shot_path(n, ext), self.batch
        self.ai_job = job
        self.b_ai.configure(text="중지")
        self.shot_info.configure(text="브라우저 창을 찾는 중...")
        out = self.ai_out

        def text(s):
            out.put(("text", job, s))

        def work():
            try:
                end = time.time() + wait
                while True:
                    try:
                        capture.select_window(job.title)
                        break
                    except capture.NoWindow:
                        job.check()
                        if time.time() > end:
                            raise
                        time.sleep(0.5)
                if wait:
                    time.sleep(PAINT_MS / 1000)
                try:
                    images, note = capture.capture_images(job.title, job.check, text)
                finally:
                    text(None)
                job.check()
                text("저장하는 중...")
                (capture.save_pdf if ext == "pdf" else capture.save_png)(images, job.target)
                out.put(("saved", job, note))
            except ai.Cancelled:
                out.put(("stop", job, "중지했습니다."))
            except Exception as e:
                out.put(("stop", job, "중지했습니다." if job.stopped.is_set() else str(e)))
        threading.Thread(target=work, daemon=True).start()

    def shot_saved(self, job, note):
        if job.shot == "pdf":
            try:
                self.shot_link(job)
            except OSError as e:
                self.notice.configure(text=f"기록 저장 실패: {e}")
        self.shot_info.configure(text=f"저장함: {job.target.name}" + (f" (확인 필요: {note})" if note else ""))
        self.saved_file(job.target)
        if self.batch and job.batch is self.batch:
            self.batch["saved"] += 1
            if note:
                self.batch["check"].append(job.title)
            self.batch_next()

    def shot_link(self, job):
        """저장한 PDF를 글에 연결한다. 그사이 책을 바꿨으면 원래 책의 기록에 남긴다."""
        import reading
        if self.path == job.path:
            self.link_pdf(job.url, job.target)
            self.after_link()
        else:
            note = reading.Reading(job.path)
            note.files[job.url] = str(job.target)
            note.save()

    def shot_failed(self, job, text):
        self.shot_info.configure(text=text.splitlines()[0])
        self.notice.configure(text="" if text.startswith("중지") else " ".join(text.split()))
        if self.batch and job.batch is self.batch:
            self.batch_stop("중지함" if text.startswith("중지") else "오류로 멈춤")

    # ---------- 연속 저장 ----------
    def batch_button(self):
        if self.batch:
            if self.ai_job and getattr(self.ai_job, "shot", None):
                self.ai_job.cancel()
            self.batch_stop("중지함")
            return
        if not self.reach or self.ai_job:
            self.shot_info.configure(text="다른 작업이 진행 중입니다." if self.ai_job else "목록이 없습니다.")
            return
        start = self.current()
        start = self.reach[0] if start is None else start
        ext = FORMATS[self.shot_kind.get()]
        left = [n for n in self.reach if n >= start and not self.batch_done(n, ext)]
        manual = any(url_index.no_auto(self.items[n]["url"]) for n in left)
        how = ("이 사이트는 자동 접속을 거부하므로 글을 자동으로 열지 않습니다.\n"
               "F8이나 [다음 글 ▶]으로 열 때마다 캡처와 저장을 자동으로 합니다." if manual else
               f"글을 {self.read_sec_input()}초 간격으로 자동으로 열고 저장합니다.\n"
               "사이트가 자동 열람과 저장을 허용하는지 확인하고 쓰세요.")
        if not left:
            self.shot_info.configure(text="저장할 글이 없습니다. (모두 저장됨)")
        elif messagebox.askyesno("연속 저장", f"{start + 1}번부터 {len(left)}편을 {self.shot_kind.get()}로 "
                                 f"저장합니다.\n\n{how}\n\n저장한 파일은 개인 보관용으로만 쓰세요.", parent=self):
            self.batch_start(start, ext)

    def batch_done(self, n, ext):
        return self.shot_path(n, ext).exists()

    def batch_start(self, start, ext):
        if self.running():
            self.stop_auto()
        self.batch = {"ext": ext, "n": None, "saved": 0, "check": [], "wait": False, "path": self.path}
        self.b_batch.configure(text="연속 중지")
        self.batch_go(start)

    def batch_next(self):
        n = self.neighbor(self.batch["n"], 1)
        if n is None:
            self.batch_stop("끝")
            return
        # 자동으로 여는 사이트는 주기만큼 쉰다
        delay = 0 if url_index.no_auto(self.items[n]["url"]) else self.read_sec_input() * 1000
        self.batch_job = self.after(delay, lambda: self.batch_go(n))

    def batch_go(self, n):
        self.batch_job = None
        while n is not None and self.batch_done(n, self.batch["ext"]):
            n = self.neighbor(n, 1)
        if n is None:
            self.batch_stop("끝")
            return
        self.select(n)
        self.batch.update(n=n, wait=True)
        if url_index.no_auto(self.items[n]["url"]):
            self.fresh = n  # 다음 글 ▶이 이 글을 건너뛰지 않게 한다
            self.shot_info.configure(text=f"{n + 1}번: [다음 글 ▶]이나 F8을 누르면 저장합니다.")
            self.bell()
        else:
            self.open_selected()

    def batch_opened(self):
        """연속 저장 중에 글이 열렸을 때."""
        if self.batch and self.batch["wait"] and not self.ai_job:
            self.batch.update(n=self.current(), wait=False)
            self.batch_job = self.after(300, self.batch_shot)

    def batch_shot(self):
        self.batch_job = None
        if self.ai_job:
            self.batch_job = self.after(500, self.batch_shot)
        elif self.batch["path"] != self.path:
            self.batch_stop("책이 바뀌어 멈춤")
        else:
            self.shot(self.batch["n"], self.batch["ext"], wait=OPEN_WAIT)

    def batch_stop(self, why):
        if self.batch_job:
            self.after_cancel(self.batch_job)
            self.batch_job = None
        b, self.batch = self.batch, None
        self.b_batch.configure(text="연속 저장")
        self.shot_info.configure(text=f"연속 저장 {why}: {b['saved']}편 저장")
        if b["check"]:
            self.text_window("확인이 필요한 글", "일부가 빠졌을 수 있으니 파일을 확인하세요.\n\n" + "\n".join(b["check"]))

    # ---------- 요약 크게 보기 ----------
    def big_summary(self):
        if self.big and self.big.winfo_exists():
            self.big.lift()
            return self.big
        win = self.big = tk.Toplevel(self)
        win.geometry(f"{self.px(900)}x{self.px(720)}")
        win.bind("<Escape>", lambda e: win.destroy())
        bar = ttk.Frame(win, padding=(self.px(12), self.px(8)))
        bar.pack(fill="x")
        win.head = ttk.Label(bar, style="Head.TLabel")
        win.head.pack(side="left")
        ttk.Button(bar, text="복사", command=self.ai_copy).pack(side="right")
        ttk.Button(bar, text="파일로 저장", command=self.summary_save).pack(side="right", padx=(self.px(6), self.px(6)))
        ttk.Button(bar, text="글자 +", command=lambda: self.big_font(1)).pack(side="right", padx=self.px(6))
        ttk.Button(bar, text="글자 −", command=lambda: self.big_font(-1)).pack(side="right")
        win.size = self.font_size + 4
        win.body = tk.Text(win, wrap="word", padx=self.px(20), pady=self.px(16), spacing3=self.px(6))
        sb = ttk.Scrollbar(win, command=win.body.yview)
        win.body.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        win.body.pack(fill="both", expand=True, padx=(self.px(12), 0), pady=(0, self.px(12)))
        self.paint(win)
        self.big_font(0)
        self.big_update(self.ai_text.get("1.0", "end-1c"))
        return win

    def big_font(self, d):
        import theme
        self.big.size = min(32, max(9, self.big.size + d))
        self.big.body.configure(font=(theme.FAMILY, self.big.size))

    def big_update(self, text):
        if not (self.big and self.big.winfo_exists()):
            return
        n = self.current()
        title = "요약" if n is None else f"{n + 1}. {self.items[n]['title']}"
        self.big.title(f"요약: {title}")
        self.big.head.configure(text=title)
        self.big.body.configure(state="normal")
        self.big.body.delete("1.0", "end")
        self.big.body.insert("1.0", text)
        self.big.body.configure(state="disabled")
