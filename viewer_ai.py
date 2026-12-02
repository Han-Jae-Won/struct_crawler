"""뷰어의 요약 칸: 본문을 얻어 Claude 또는 로컬 LLM으로 요약·분석한다."""
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from tkinter import filedialog, messagebox, ttk

import ai
import capture
import content
import url_index
import reading
from glob import escape as glob_escape

ENGINES = {"Claude (클라우드)": "claude", "로컬 LLM": "local"}
AUTO_MS = 1500


class AiBox:
    def setup_ai(self):
        o = self.read_options()
        self.ai_engine = tk.StringVar(value=o.get("ai_engine") if o.get("ai_engine") in ENGINES
                                      else "Claude (클라우드)")
        saved = o.get("ai_models") if isinstance(o.get("ai_models"), dict) else {}
        self.ai_models = {"claude": saved.get("claude") if saved.get("claude") in ai.CLAUDE_MODELS
                          else ai.CLAUDE_MODELS[0],
                          "local": saved.get("local") if isinstance(saved.get("local"), str)
                          else ai.LOCAL_MODELS[0]}
        self.ai_kind = tk.StringVar(value=o.get("ai_kind") if o.get("ai_kind") in ai.KINDS else "요약")
        self.ai_auto = tk.BooleanVar(value=bool(o.get("ai_auto")))
        self.cloud_ok = bool(o.get("cloud_ok"))
        self.ai_job, self.ai_url, self.ai_wait = None, None, None
        self.ai_out = queue.Queue()
        self.ai_texts = {}  # 이번 실행 동안만 쓰는 본문 {url: (글, 출처)}

    def ai_options(self):
        return {"ai_engine": self.ai_engine.get(), "ai_models": self.ai_models,
                "ai_kind": self.ai_kind.get(), "ai_auto": self.ai_auto.get(),
                "cloud_ok": self.cloud_ok}

    def build_ai(self, box):
        px = self.px
        head = ttk.Frame(box)
        head.pack(fill="x", pady=(0, px(4)))
        ttk.Label(head, text="요약", style="Head.TLabel").pack(side="left", padx=(0, px(8)))
        e = ttk.Combobox(head, state="readonly", width=15, values=list(ENGINES), textvariable=self.ai_engine)
        e.pack(side="left")
        e.bind("<<ComboboxSelected>>", lambda ev: self.ai_engine_changed())
        self.ai_model = ttk.Combobox(head, state="readonly", width=24, postcommand=self.ai_fill_models)
        self.ai_model.pack(side="left", padx=px(6))
        self.ai_model.bind("<<ComboboxSelected>>", lambda ev: self.ai_model_changed())
        k = ttk.Combobox(head, state="readonly", width=10, values=list(ai.KINDS), textvariable=self.ai_kind)
        k.pack(side="left")
        k.bind("<<ComboboxSelected>>", lambda ev: self.save_option())
        self.b_ai = ttk.Button(head, text="요약하기", style="Accent.TButton", command=self.ai_button)
        self.b_ai.pack(side="right")
        ttk.Button(head, text="크게 보기", command=self.big_summary).pack(side="right", padx=px(6))
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(0, px(4)))
        self.b_ai_pdf = ttk.Button(row, text="PDF 요약하기", command=lambda: self.ai_button("pdf"))
        self.b_ai_pdf.pack(side="right")
        self.b_ai_cap = ttk.Button(row, text="캡처 요약하기", command=lambda: self.ai_button("capture"))
        self.b_ai_cap.pack(side="right", padx=px(6))
        ttk.Button(row, text="본문 붙여넣기", command=self.ai_paste).pack(side="left")
        ttk.Button(row, text="파일에서", command=self.ai_file).pack(side="left", padx=px(6))
        ttk.Checkbutton(row, text="선택하면 자동 요약", variable=self.ai_auto,
                        command=self.save_option).pack(side="left", padx=px(6))
        self.ai_info = ttk.Label(row, style="Sub.TLabel")
        self.ai_info.pack(side="left", padx=px(6))
        area = ttk.Frame(box)
        area.pack(fill="both", expand=True)
        self.ai_text = tk.Text(area, height=7, wrap="word", state="disabled", padx=px(8), pady=px(6))
        sb = ttk.Scrollbar(area, command=self.ai_text.yview)
        self.ai_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.ai_text.pack(fill="both", expand=True)
        self.ai_text.bind("<Double-1>", lambda ev: self.big_summary())
        self.ai_fill_models(check=False)

    # ---------- 선택 ----------
    def engine(self):
        return ENGINES[self.ai_engine.get()]

    def ai_fill_models(self, check=True):
        kind = self.engine()
        if kind == "claude":
            names = list(ai.CLAUDE_MODELS)
        else:
            have = ai.local_models() if check else None
            names = list(dict.fromkeys((have or []) + list(ai.LOCAL_MODELS)))
            if check:
                self.ai_info.configure(text="Ollama가 실행 중이 아닙니다." if have is None else
                                       f"설치된 로컬 모델 {len(have)}개")
        self.ai_model["values"] = names
        self.ai_model.set(self.ai_models[kind])

    def ai_engine_changed(self):
        self.ai_fill_models()
        self.save_option()

    def ai_model_changed(self):
        self.ai_models[self.engine()] = self.ai_model.get()
        self.save_option()

    # ---------- 표시 ----------
    def ai_show(self, text, info=""):
        self.ai_text.configure(state="normal")
        self.ai_text.delete("1.0", "end")
        self.ai_text.insert("1.0", text)
        self.ai_text.configure(state="disabled")
        self.ai_info.configure(text=info)
        self.big_update(text)

    def ai_selected(self):
        """글을 선택했을 때 저장된 요약을 보여 주고, 켜져 있으면 자동 요약을 예약한다."""
        if self.ai_wait:
            self.after_cancel(self.ai_wait)
            self.ai_wait = None
        url = self.memo_url
        self.ai_url = url
        s = self.note.summaries.get(url) if self.note and url else None
        if s:
            self.ai_show(s.get("text", ""), " · ".join(x for x in (s.get("kind"), s.get("model"),
                                                                  s.get("source"), s.get("at"),
                                                                  s.get("check") and f"확인 필요: {s['check']}") if x))
        elif self.ai_job and self.ai_job.url == url and not self.ai_job.shot:
            self.ai_show("요약하는 중...")
        else:
            self.ai_show("")
            if url and self.ai_auto.get():
                self.ai_wait = self.after(AUTO_MS, self.ai_auto_start)

    def ai_auto_start(self):
        self.ai_wait = None
        if self.ai_job or not self.ai_url or not self.show_row["ai"].get() or self.mini:
            return
        # 자동으로는 물어보는 창을 띄우지 않는다
        if self.engine() == "claude" and not self.cloud_ok:
            self.ai_show("Claude로 자동 요약하려면 먼저 [요약하기]를 한 번 눌러 동의해 주세요.")
            return
        self.ai_start()

    # ---------- 본문 넣기 ----------
    def ai_current(self):
        n = self.current()
        if n is None:
            self.ai_info.configure(text="글을 먼저 선택하세요.")
        return n

    def ai_put(self, n, text, source):
        """선택한 글의 본문인지 확인하고 이번 실행 동안 기억한 뒤 요약한다."""
        it = self.items[n]
        if reading._key(it["title"]) not in reading._key(text) and not messagebox.askyesno(
                "본문 확인", f"넣은 글에 제목이 보이지 않습니다.\n\n{it['title']}\n\n이 글의 본문이 맞나요?",
                parent=self):
            return
        self.ai_texts[it["url"]] = (text, source)
        self.ai_start()

    def ai_paste(self):
        n = self.ai_current()
        if n is None:
            return
        try:
            raw = self.clipboard_get()
        except tk.TclError:
            raw = ""
        try:
            text = content.from_clipboard(raw, self.items)
        except ValueError as e:
            self.ai_show(f"{e}\n\n글을 열고 브라우저에서 Ctrl+A, Ctrl+C를 누른 뒤 다시 시도하세요.")
            return
        # 목차 줄을 빼면서 이 글의 제목도 빠질 수 있어, 원래 복사본에서 제목을 확인한다
        if reading._key(self.items[n]["title"]) in reading._key(raw):
            text = f"{self.items[n]['title']}\n{text}"
        self.ai_put(n, text, "붙여넣은 본문")

    def ai_file(self):
        n = self.ai_current()
        p = n is not None and filedialog.askopenfilename(
            title="이 글을 저장한 파일", filetypes=[("HTML·PDF", "*.html *.htm *.pdf")])
        if not p:
            return
        try:
            text = content.from_pdf(p) if p.lower().endswith(".pdf") else content.from_html(p)
        except (OSError, ValueError) as e:
            self.ai_show(f"파일을 읽지 못했습니다: {e}")
            return
        if reading._key(self.items[n]["title"]) in reading._key(Path(p).stem):
            text = f"{self.items[n]['title']}\n{text}"
        self.ai_put(n, text, "저장한 파일")

    # ---------- 실행 ----------
    def ai_button(self, mode="screen"):
        """요약하기: 지금 화면을 캡처해 글자를 읽는다. 캡처·PDF 요약하기: 저장한 파일을 읽고, 없으면 캡처해 저장한다."""
        if self.ai_job:
            if mode == "screen":
                self.ai_job.cancel()
            else:
                self.ai_info.configure(text="다른 작업이 진행 중입니다.")
            return
        if self.ai_current() is not None:
            self.ai_start(screen=True, mode=mode)

    def ai_start(self, screen=False, mode="screen"):
        # screen: 버튼을 직접 눌렀을 때만 브라우저 화면을 캡처한다 (자동 요약은 하지 않음)
        if self.ai_job:
            self.ai_info.configure(text="다른 요약이 진행 중입니다.")
            return
        n = self.current()
        if n is None:
            return
        engine = self.engine()
        if engine == "claude" and not self.cloud_ok:
            if not messagebox.askyesno("Claude로 보내기", "선택한 글의 본문을 Anthropic의 Claude로 보내 요약합니다.\n"
                                       "계정의 사용량이 쓰입니다. 계속할까요?\n\n(다음부터는 묻지 않습니다)", parent=self):
                return
            self.cloud_ok = True
            self.save_option()
        it = self.items[n]
        job = ai.Job()
        job.shot = None
        job.url, job.path, job.title, job.kind = it["url"], self.path, it["title"], self.ai_kind.get()
        job.model, job.pdf, job.ready = self.ai_models[engine], self.note.pdf(it["url"]), self.ai_texts.get(it["url"])
        job.screen, job.items, job.mode = screen, list(self.items), mode
        job.png, job.pdf_target, job.output = self.shot_path(n, "png"), self.shot_path(n, "pdf"), self.output
        self.ai_job = job
        self.b_ai.configure(text="중지")
        self.ai_show("본문을 읽는 중...", job.model)
        out = self.ai_out

        def work():
            try:
                text, source = self.ai_source(job, lambda s: out.put(("text", job, s)))
                job.check()
                import brain  # 무거워서 처음 쓸 때 불러온다
                result, bad = brain.summarize(engine, job.model, job.title, text, job.kind, job,
                                              lambda s: out.put(("text", job, s)))
                out.put(("done", job, {"text": result, "kind": job.kind, "model": job.model, "source": source,
                                       "at": time.strftime("%Y-%m-%d %H:%M"), "check": ", ".join(bad)}))
            except ai.Cancelled:
                out.put(("stop", job, "중지했습니다."))
            except Exception as e:
                out.put(("stop", job, "중지했습니다." if job.stopped.is_set() else str(e)))
        threading.Thread(target=work, daemon=True).start()

    def ai_source(self, job, on_text):
        """본문과 출처.

        요약하기: 열어 둔 브라우저 화면 → (창이 없으면) 붙여넣은 글, 연결한 PDF, 웹페이지
        캡처 요약하기: 저장한 캡처 그림 → (없으면) 화면을 캡처해 그림으로 저장
        PDF 요약하기: 연결한 PDF → (없으면) 화면을 캡처해 PDF로 저장하고 연결
        자동 요약: 붙여넣은 글, 연결한 PDF, 웹페이지 (화면은 캡처하지 않음)
        """
        if job.screen and job.mode == "capture":
            return self.ai_from_capture(job, on_text)
        if job.screen and job.mode == "pdf":
            return self.ai_from_pdf(job, on_text)
        if job.ready and not job.screen:
            return job.ready
        if job.screen:
            try:
                try:
                    text, note = capture.capture_text(job.title, job.check, on_text, job.on_cancel)
                finally:
                    on_text(None)  # 앞으로 올라온 브라우저 위로 뷰어를 다시 올린다
                return (content.from_ocr(text, job.items, job.title),
                        "화면 캡처(OCR)" + (f", {note}" if note else ""))
            except capture.NoWindow:
                if job.ready:
                    return job.ready
                # PDF가 있거나 자동 접속을 허용하는 사이트면 거기서 읽는다
                if not job.pdf and url_index.no_auto(job.url):
                    raise
        if job.pdf:
            return self.ai_pdf_text(job, job.pdf, on_text), "연결한 PDF"
        return content.get(job.url, job.pdf)

    @staticmethod
    def ai_pngs(png):
        """저장한 캡처 그림. 길어서 나뉜 것(_2, _3...)도 순서대로."""
        if not png.exists():
            return []
        more = []
        for p in png.parent.glob(f"{glob_escape(png.stem)}_*.png"):
            tail = p.stem[len(png.stem) + 1:]
            if tail.isdigit():
                more.append((int(tail), p))
        return [png] + [p for _, p in sorted(more)]

    def ai_grab(self, job, on_text):
        """지금 화면을 캡처한다. → (그림들, 안내)"""
        try:
            return capture.capture_images(job.title, job.check, on_text)
        finally:
            on_text(None)  # 앞으로 올라온 브라우저 위로 뷰어를 다시 올린다

    def ai_read(self, job, images, on_text):
        text = capture.read_images(images, job.check, job.on_cancel, on_text)
        return content.from_ocr(text, job.items, job.title)

    def ai_from_capture(self, job, on_text):
        pngs = self.ai_pngs(job.png)
        if pngs:
            from PIL import Image
            images = []
            for p in pngs:
                with Image.open(p) as im:
                    images.append(im.convert("RGB"))
            return self.ai_read(job, images, on_text), "저장한 캡처 그림"
        images, note = self.ai_grab(job, on_text)
        job.check()
        capture.save_png(images, job.png)
        self.ai_out.put(("made", job, SimpleNamespace(target=job.png, url=job.url, path=job.path, pdf=False)))
        return self.ai_read(job, images, on_text), "화면 캡처(그림 저장)" + (f", {note}" if note else "")

    def ai_from_pdf(self, job, on_text):
        pdf = job.pdf or (job.pdf_target if job.pdf_target.exists() else None)
        if pdf:
            return self.ai_pdf_text(job, pdf, on_text), "저장한 PDF"
        images, note = self.ai_grab(job, on_text)
        job.check()
        capture.save_pdf(images, job.pdf_target)
        self.ai_out.put(("made", job, SimpleNamespace(target=job.pdf_target, url=job.url, path=job.path, pdf=True)))
        return self.ai_read(job, images, on_text), "화면 캡처(PDF 저장)" + (f", {note}" if note else "")

    @staticmethod
    def ai_pdf_text(job, pdf, on_text):
        """PDF의 글자. 한 번 읽은 것은 기억해 두어 다음에는 바로 쓴다."""
        from library import Library
        text = Library(job.output).pdf_text(pdf, check=job.check, on_text=on_text)
        if not text:
            raise ValueError("PDF에서 글자를 찾지 못했습니다.")
        return content.from_ocr(text, job.items, job.title)

    def ai_poll(self):
        last = None
        while not self.ai_out.empty():
            kind, job, value = self.ai_out.get()
            if kind == "article":
                self.ai_store(job, value)
                continue
            if kind == "made":
                self.ai_made(value)
                continue
            if kind == "text":
                if value is None:
                    self.lift()
                else:
                    last = (job, value)
                continue
            last = None
            self.ai_job = None
            self.b_ai.configure(text="요약하기")
            if kind in ("asked", "booked") or job.shot in ("ask", "book"):
                self.brain_done(kind, job, value)
            elif kind == "merged":
                self.merge_done(job, value)
            elif kind == "saved":
                self.shot_saved(job, value)
            elif job.shot:
                self.shot_failed(job, value)
            elif kind == "done":
                self.ai_store(job, value)
            elif job.url == self.ai_url:
                # 이전 요약이 있으면 실패해도 지우지 않고 알림으로만 알린다
                if self.note and job.url in self.note.summaries:
                    self.ai_selected()
                    self.notice.configure(text=value.replace("\n", " "))
                else:
                    self.ai_show(value)
        if last and last[0].shot in ("ask", "book"):
            self.brain_text(last[0], last[1])
        elif last and last[0].shot:
            self.shot_info.configure(text=last[1].splitlines()[0][:60])
        elif last and last[0].url == self.ai_url and last[0] is self.ai_job:
            self.ai_show(last[1], last[0].model)
            self.ai_text.see("end")

    def ai_made(self, made):
        """요약하면서 캡처해 저장한 파일을 기록한다. PDF는 그 글에 연결한다."""
        try:
            if made.pdf:
                self.shot_link(made)
        except OSError as e:
            self.notice.configure(text=f"기록 저장 실패: {e}")
        self.shot_info.configure(text=f"저장함: {made.target.name}")
        self.saved_file(made.target)

    def ai_store(self, job, value):
        # 그사이 책을 바꿨으면 그 책의 기록을 새로 읽어 저장한다
        same = self.path == job.path
        note = self.note if same else reading.Reading(job.path)
        try:
            note.set_summary(job.url, value)
        except OSError as e:
            self.notice.configure(text=f"요약 저장 실패: {e}")
        if same:
            for n, it in enumerate(self.items):
                if it["url"] == job.url:
                    self.marks(n)
            if job.url == self.ai_url:
                self.ai_selected()
            else:
                self.auto_info.configure(text=f"요약 완료: {job.title}")

    def ai_copy(self):
        s = self.note and self.note.summaries.get(self.ai_url)
        if s:
            self.to_clipboard(s["text"])
            self.auto_info.configure(text="요약을 복사했습니다.")

    def ai_delete(self):
        if self.note and self.note.summaries.pop(self.ai_url, None):
            self.note.save()
            self.ai_selected()
            for n, it in enumerate(self.items):
                if it["url"] == self.ai_url:
                    self.marks(n)
