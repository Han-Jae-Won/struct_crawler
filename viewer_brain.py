"""뷰어의 질문 창과 책 정리 창. 실제 처리는 brain.py(LangGraph)와 mcp_server.py가 한다."""
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace

import ai
import content
import reading
import study
from library import Library
from paths import ROOT, safe_name


class BrainBox:
    def setup_brain(self):
        self.ask_win, self.book_win = None, None
        self.cloud_all = bool(self.read_options().get("cloud_all"))

    def brain_options(self):
        return {"cloud_all": self.cloud_all}

    def brain_cloud(self, what):
        """Claude로 보내도 되는지. 글 하나를 보내는 동의와는 따로 묻는다."""
        if self.engine() != "claude" or self.cloud_all:
            return True
        if not messagebox.askyesno("Claude로 보내기", f"{what}을(를) Anthropic의 Claude로 보냅니다.\n"
                                   "계정의 사용량이 쓰입니다. 계속할까요?\n\n(다음부터는 묻지 않습니다)", parent=self):
            return False
        self.cloud_all = True
        self.save_option()
        return True

    def brain_job(self, kind, info):
        if self.ai_job:
            info.configure(text="다른 작업이 진행 중입니다.")
            return None
        job = ai.Job()
        job.shot, job.url, job.title, job.path, job.batch = kind, None, "", self.path, None
        job.model = self.ai_models[self.engine()]
        self.ai_job = job
        self.b_ai.configure(text="중지")
        return job

    def brain_run(self, job, kind, work):
        out = self.ai_out

        def go():
            try:
                out.put((kind, job, work(lambda s: out.put(("text", job, s)))))
            except ai.Cancelled:
                out.put(("stop", job, "중지했습니다."))
            except Exception as e:
                out.put(("stop", job, "중지했습니다." if job.stopped.is_set() else str(e) or type(e).__name__))
        threading.Thread(target=go, daemon=True).start()

    def brain_win(self, job):
        w = self.ask_win if job.shot == "ask" else self.book_win
        return w if w and w.winfo_exists() else None

    def brain_text(self, job, text):
        w = self.brain_win(job)
        if not w:
            self.auto_info.configure(text=text.splitlines()[0][:60] if text else "")
        elif job.shot == "book" or text.endswith("..."):
            w.info.configure(text=text.splitlines()[0][:70] if text else "")
        else:
            w.info.configure(text="답을 쓰는 중..." if not text.startswith("PDF 읽는 중") else text[:70])
            if not text.startswith("PDF 읽는 중"):
                self.brain_put(w, text)

    def brain_done(self, kind, job, value):
        w = self.brain_win(job)
        if w:
            w.go.configure(text="묻기" if job.shot == "ask" else "정리하기")
        if kind == "asked":
            self.asked(w, value)
        elif kind == "booked":
            self.booked(w, job, value)
        elif w:
            w.info.configure(text=value.splitlines()[0][:90])
            if job.shot == "ask":
                self.brain_put(w, "" if value.startswith("중지") else value)
        else:
            self.notice.configure(text="" if value.startswith("중지") else " ".join(value.split()))

    @staticmethod
    def brain_put(w, text):
        w.body.configure(state="normal")
        w.body.delete("1.0", "end")
        w.body.insert("1.0", text)
        w.body.configure(state="disabled")

    def brain_text_box(self, win, height):
        box = ttk.Frame(win, padding=(self.px(12), 0))
        win.body = tk.Text(box, wrap="word", height=height, state="disabled", padx=self.px(14),
                           pady=self.px(10), spacing3=self.px(4))
        sb = ttk.Scrollbar(box, command=win.body.yview)
        win.body.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        win.body.pack(fill="both", expand=True)
        return box

    # ---------- 내 자료에 질문 ----------
    def ask_window(self):
        if self.ask_win and self.ask_win.winfo_exists():
            self.ask_win.lift()
            self.ask_win.entry.focus_set()
            return self.ask_win
        px = self.px
        win = self.ask_win = tk.Toplevel(self)
        win.title("내 자료에 질문")
        win.geometry(f"{px(820)}x{px(640)}")
        win.bind("<Escape>", lambda e: win.destroy())
        top = ttk.Frame(win, padding=(px(12), px(10), px(12), px(6)))
        top.pack(fill="x")
        win.scope = tk.StringVar(value="이 책" if self.path else "모든 책")
        ttk.Combobox(top, state="readonly", width=8, textvariable=win.scope,
                     values=("이 책", "모든 책")).pack(side="left")
        win.question = tk.StringVar()
        win.entry = ttk.Entry(top, textvariable=win.question)
        win.entry.pack(side="left", fill="x", expand=True, padx=px(8))
        win.entry.bind("<Return>", lambda e: self.question_start())
        win.go = ttk.Button(top, text="묻기", style="Accent.TButton", command=self.ask_button)
        win.go.pack(side="left")
        win.info = ttk.Label(win, style="Sub.TLabel", padding=(px(12), 0, px(12), px(6)),
                             text="저장한 PDF, 요약, 메모에서 찾아 답합니다. 모델은 요약 칸에서 고른 것을 씁니다.")
        win.info.pack(fill="x")
        low = ttk.Frame(win, padding=(px(12), px(6), px(12), px(10)))
        low.pack(side="bottom", fill="x")
        ttk.Label(low, text="출처 (더블클릭하면 그 글로 이동)", style="Head.TLabel").pack(anchor="w")
        win.list = tk.Listbox(low, height=6, exportselection=False, activestyle="none")
        win.list.pack(fill="x", pady=(px(4), 0))
        win.list.bind("<Double-1>", lambda e: self.ask_go())
        win.list.bind("<Return>", lambda e: self.ask_go())
        win.sources = []
        self.brain_text_box(win, 14).pack(fill="both", expand=True)
        self.paint(win)
        win.entry.focus_set()
        return win

    def ask_button(self):
        if self.ai_job and self.ai_job.shot == "ask":
            self.ai_job.cancel()
        else:
            self.question_start()

    def library(self):
        return Library(self.output, [self.path] if self.path else [])

    def question_start(self):
        win = self.ask_win
        q = " ".join(win.question.get().split())[:500]
        if not q:
            win.info.configure(text="질문을 입력하세요.")
            return
        self.flush_memo()
        lib, book = self.library(), ""
        if win.scope.get() == "이 책" and self.path:
            book = next((b[0] for b in lib.books() if b[3].resolve() == self.path.resolve()), "")
            if not book:
                win.info.configure(text="지금 책을 찾지 못했습니다.")
                return
        if self.ai_job or not self.brain_cloud("질문과, 저장한 자료에서 찾은 관련 부분"):
            win.info.configure(text="다른 작업이 진행 중입니다." if self.ai_job else "")
            return
        job, engine = self.brain_job("ask", win.info), self.engine()
        win.go.configure(text="중지")
        win.sources = []
        win.list.delete(0, "end")
        self.brain_put(win, "")

        def work(on_text):
            on_text("준비하는 중...")
            import brain
            return brain.ask(engine, job.model, q, book, lib, job, on_text)
        self.brain_run(job, "asked", work)

    def asked(self, w, r):
        if not w:
            return
        self.brain_put(w, r["answer"])
        w.sources = r["sources"]
        for s in w.sources:
            w.list.insert("end", f"{'●' if s['used'] else '○'} [{s['ref']}] {s['book']} - "
                                 f"{s['number']}. {s['title']} ({s['kind']})")
        w.info.configure(text=" · ".join(x for x in (
            r["check"] and f"확인 필요: {r['check']}", r["unread"] and f"읽지 못한 PDF {r['unread']}개",
            "● 답에 쓴 출처" if w.sources else "") if x))

    def ask_go(self):
        w = self.ask_win
        sel = w.list.curselection()
        if not sel:
            return
        s = w.sources[sel[0]]
        b = next((b for b in self.library().books() if b[0] == s["book_id"]), None)
        if b:
            self.go_to(b[3], s["number"] - 1)  # 선택만 하고 열지는 않는다
            self.lift()

    # ---------- 책 전체 정리 ----------
    def book_window(self):
        if not self.path:
            self.auto_info.configure(text="책을 먼저 불러오세요.")
            return None
        if self.book_win and self.book_win.winfo_exists():
            self.book_win.destroy()
        import json
        px = self.px
        win = self.book_win = tk.Toplevel(self)
        win.title(f"책 전체 정리: {self.book}")
        win.geometry(f"{px(860)}x{px(700)}")
        win.bind("<Escape>", lambda e: win.destroy())
        win.path, win.book = self.path, self.book
        bar = ttk.Frame(win, padding=(px(12), px(10), px(12), px(6)))
        bar.pack(fill="x")
        ttk.Label(bar, text=self.book, style="Head.TLabel").pack(side="left")
        win.go = ttk.Button(bar, text="정리하기", style="Accent.TButton", command=self.book_button)
        win.go.pack(side="right")
        ttk.Button(bar, text="파일로 저장", command=self.book_save).pack(side="right", padx=px(6))
        ttk.Button(bar, text="복사", command=self.book_copy).pack(side="right")
        win.info = ttk.Label(win, style="Sub.TLabel", padding=(px(12), 0, px(12), px(6)))
        win.info.pack(fill="x")
        self.brain_text_box(win, 20).pack(fill="both", expand=True, pady=(0, px(12)))
        if self.ai_job and self.ai_job.shot == "book" and self.ai_job.path == self.path:
            win.go.configure(text="중지")
        self.paint(win)
        try:
            win.data = json.loads(self.path.with_name("book_summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            win.data = {}
        self.book_show(win)
        return win

    def book_show(self, win):
        d = win.data
        have = sum(i["url"] in self.note.summaries for i in self.items)
        if d.get("text"):
            self.brain_put(win, d["text"])
            bad = d.get("check") or []
            win.info.configure(text=f"{d.get('model', '')} · {d.get('at', '')} · 요약 {d.get('used', 0)}/{d.get('total', 0)}편 사용"
                               + (f" · 확인 필요 {len(bad)}곳" if bad else ""))
        else:
            self.brain_put(win, "[정리하기]를 누르면 글 요약을 장별로 모으고, 다시 책 전체로 정리합니다.\n"
                                "중간에 멈춰도 끝난 장은 저장되어 다음에 이어서 합니다.")
            win.info.configure(text=f"요약이 있는 글 {have}/{len(self.items)}편")

    def book_button(self):
        if self.ai_job and self.ai_job.shot == "book":
            self.ai_job.cancel()
            return
        win = self.book_win
        if self.path != win.path:
            win.info.configure(text="책이 바뀌었습니다. 이 창을 닫고 다시 여세요.")
            return
        if self.ai_job:
            win.info.configure(text="다른 작업이 진행 중입니다.")
            return
        have = sum(i["url"] in self.note.summaries for i in self.items)
        pdfs = [n for n, i in enumerate(self.items)
                if i["url"] not in self.note.summaries and self.note.pdf(i["url"])]
        if pdfs:
            a = messagebox.askyesnocancel("책 전체 정리", f"요약이 있는 글은 {have}편입니다.\n요약은 없지만 PDF가 있는 글 "
                                          f"{len(pdfs)}편을 먼저 요약할까요?\n\n글마다 시간이 걸리며 중간에 멈출 수 있습니다.",
                                          parent=win)
            if a is None:
                return
            pdfs = pdfs if a else []
        if not have and not pdfs:
            win.info.configure(text="정리할 요약이 없습니다. 먼저 글을 요약하거나 PDF를 저장하세요.")
        elif self.brain_cloud("이 책의 요약" + (f"과 PDF {len(pdfs)}편의 본문" if pdfs else "")):
            self.book_start(pdfs)

    def book_start(self, pdfs):
        win = self.book_win
        job, engine = self.brain_job("book", win.info), self.engine()
        if not job:
            return
        win.go.configure(text="중지")
        path, book, items = self.path, self.book, list(self.items)
        note, lib, out = reading.Reading(path, quiet=True), self.library(), self.ai_out

        def text_of(it):
            p = note.pdf(it["url"])
            return lib.pdf_text(p) if p else ""

        def on_article(it, value):
            out.put(("article", SimpleNamespace(url=it["url"], title=it["title"], path=path), value))

        def work(on_text):
            on_text("준비하는 중...")
            import brain
            return brain.summarize_book(engine, job.model, path, book, items, note, job, on_text,
                                        pdfs, text_of, on_article)
        self.brain_run(job, "booked", work)

    def booked(self, w, job, d):
        if w and w.path == job.path:
            w.data = d
            self.book_show(w)
            if d["check"]:
                self.text_window("확인이 필요한 곳", "다음은 원문과 비교해 확인하세요.\n\n" + "\n".join(d["check"]))
        else:
            self.auto_info.configure(text="책 전체 정리 완료")

    def book_copy(self):
        if self.book_win.data.get("text"):
            self.to_clipboard(self.book_win.data["text"])
            self.book_win.info.configure(text="복사했습니다.")

    def book_save(self):
        win, d = self.book_win, self.book_win.data
        if not d.get("text"):
            win.info.configure(text="저장할 내용이 없습니다.")
            return
        p = filedialog.asksaveasfilename(parent=win, initialdir=win.path.parent, defaultextension=".docx",
                                         initialfile=f"{safe_name(win.book)} 전체 정리",
                                         filetypes=[("Word", "*.docx"), ("텍스트", "*.txt"), ("마크다운", "*.md")])
        if not p:
            return
        try:
            study.save_text(p, f"{win.book} 전체 정리", f"AI 정리 ({d.get('model', '')} · {d.get('at', '')} · "
                            f"요약 {d.get('used', 0)}/{d.get('total', 0)}편)", d["text"])
        except OSError as e:
            win.info.configure(text=f"저장 실패: {e}")
            return
        win.info.configure(text=f"저장함: {Path(p).name}")
        self.saved_file(p)

    # ---------- MCP 안내 ----------
    def mcp_info(self):
        py = sys.executable if not getattr(sys, "frozen", False) else r"C:\Python312\python.exe"
        return self.text_window("MCP 서버 안내", f"""로컬 MCP 서버로 Claude Code 같은 프로그램이 뷰어의 자료를 읽을 수 있습니다.

- 이 PC 안에서만 동작하고 포트를 열지 않습니다.
- 읽기 전용입니다. 메모나 기록을 바꾸지 못하고, 글을 열거나 인터넷에 접속하지 않습니다.
- Claude가 읽은 내용은 Anthropic으로 전송됩니다. 로컬 LLM으로 [내 자료에 질문]을 쓰면 PC 밖으로 나가지 않습니다.

등록 위치
D:\\prj에서 연 Claude Code에서 쓸 수 있게 D:\\prj\\.mcp.json에 등록되어 있습니다.
처음 한 번은 Claude Code가 사용할지 묻습니다.

다른 곳에 등록할 때
claude mcp add index-viewer -- "{py}" "{ROOT / 'mcp_server.py'}"

도구
list_books        책 목록
get_toc           목차와 표시
get_progress      진도와 복습할 글
get_notes         메모, 별표, 태그, 요약
search            자료 찾기
read_article      글 하나의 본문, 메모, 요약
""")
