"""뷰어의 파일 만들기: 요약 저장, PDF 합치기."""
import threading
from pathlib import Path
from tkinter import filedialog

import ai
import pdf_merge
import study
from paths import safe_name


class FileBox:
    # ---------- 요약 저장 ----------
    def summary_save(self, everything=False):
        if not self.note:
            return
        if everything:
            rows = [i for i in self.items if i["url"] in self.note.summaries]
            name = f"{safe_name(self.book)} 요약"
        else:
            n = self.current()
            rows = [self.items[n]] if n is not None and self.items[n]["url"] in self.note.summaries else []
            name = f"{n + 1:03d}_{safe_name(rows[0]['title'])} 요약" if rows else ""
        if not rows:
            self.auto_info.configure(text="저장할 요약이 없습니다." if everything else
                                     "이 글에는 저장된 요약이 없습니다.")
            return
        p = filedialog.asksaveasfilename(
            initialdir=self.path.parent, initialfile=name, defaultextension=".docx",
            filetypes=[("Word", "*.docx"), ("텍스트", "*.txt"), ("마크다운", "*.md")])
        if not p:
            return
        try:
            study.save_summaries(p, self.book, rows, self.note)
        except OSError as e:
            self.notice.configure(text=f"요약 저장 실패: {e}")
            return
        self.notice.configure(text="")
        self.auto_info.configure(text=f"요약 {len(rows)}편 저장함: {Path(p).name}")
        self.saved_file(p)

    # ---------- PDF 합치기 ----------
    def merge_book(self):
        """화면 목록(검색·필터 적용)에서 PDF가 연결된 글을 목차 순서로 합친다."""
        if not self.reach:
            self.shot_info.configure(text="목록이 없습니다.")
            return
        parts, missing = [], []
        for n in self.reach:
            it = self.items[n]
            pdf = self.note.pdf(it["url"])
            if pdf:
                parts.append((f"{n + 1}. {it['title']}", pdf))
            else:
                missing.append(f"{n + 1}. {it['title']}")
        if not parts:
            self.shot_info.configure(text="연결된 PDF가 없습니다. 먼저 PDF를 저장하거나 연결하세요.")
            return
        self.merge_ask(parts, missing, self.path.parent, safe_name(self.book))

    def merge_files(self):
        files = filedialog.askopenfilenames(title="합칠 PDF (이름 순서로 합칩니다)",
                                            filetypes=[("PDF", "*.pdf")])
        if files:
            paths = sorted(map(Path, files), key=lambda p: p.name.casefold())
            self.merge_ask([(p.stem, p) for p in paths], [], paths[0].parent, "합친 파일")

    def merge_ask(self, parts, missing, folder, name):
        if self.ai_job:
            self.shot_info.configure(text="다른 작업이 진행 중입니다.")
            return
        p = filedialog.asksaveasfilename(initialdir=folder, initialfile=name, defaultextension=".pdf",
                                         filetypes=[("PDF", "*.pdf")])
        if p:
            self.merge_start(parts, missing, Path(p))

    def merge_start(self, parts, missing, target):
        job = ai.Job()
        job.shot, job.url, job.title, job.path, job.model = "merge", None, target.name, self.path, ""
        job.batch, job.target, job.missing = None, target, missing
        self.ai_job = job
        self.b_ai.configure(text="중지")
        out = self.ai_out

        def work():
            try:
                result = pdf_merge.merge(parts, target, job.check, lambda n, total: out.put(
                    ("text", job, f"PDF 합치는 중... {n}/{total}")))
                out.put(("merged", job, result))
            except ai.Cancelled:
                out.put(("stop", job, "중지했습니다."))
            except Exception as e:
                out.put(("stop", job, str(e)))
        threading.Thread(target=work, daemon=True).start()

    def merge_done(self, job, result):
        done, pages, bad = result
        self.notice.configure(text="")
        self.shot_info.configure(text=f"합침: {job.target.name} ({done}편, {pages}쪽)")
        self.saved_file(job.target)
        if bad or job.missing:
            lines = [f"{job.target.name}: {done}편, {pages}쪽", ""]
            if bad:
                lines += [f"읽지 못해 빠진 PDF {len(bad)}개"] + [f"  {t} - {why}" for t, why in bad] + [""]
            if job.missing:
                lines += [f"PDF가 없어 빠진 글 {len(job.missing)}편"] + [f"  {t}" for t in job.missing]
            self.text_window("빠진 글", "\n".join(lines))
