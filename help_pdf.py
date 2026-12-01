"""도움말을 PDF로 저장한다. 설치된 Chrome의 인쇄 기능을 쓰며 인터넷에 접속하지 않는다."""
import html
import subprocess
import tempfile
import threading
from pathlib import Path
from queue import Queue
from tkinter import filedialog, ttk

from cdp import CDPError, find_chrome
from help_text import HELP, VERSION

CSS = """
@page { size: A4; margin: 18mm 17mm; }
body { font: 11pt/1.7 'Malgun Gothic', sans-serif; color: #1f2328; margin: 0; }
h1 { font-size: 24pt; margin: 0 0 4pt; }
.sub { color: #555e6a; margin: 0 0 18pt; }
ol { margin: 0; padding-left: 20pt; columns: 2; }
ol a { color: #1f5fbf; text-decoration: none; }
section { break-inside: avoid; margin-top: 26pt; }
h2 { font-size: 18pt; margin: 0 0 8pt; padding-bottom: 4pt; border-bottom: 2px solid #1f5fbf; }
h3 { font-size: 12.5pt; color: #1f5fbf; margin: 14pt 0 2pt; break-after: avoid; }
p { margin: 0 0 2pt; }
.row { display: flex; break-inside: avoid; }
.row b { flex: 0 0 42mm; }
"""


def make_html():
    toc = "".join(f'<li><a href="#s{n}">{html.escape(t)}</a></li>' for n, (t, _) in enumerate(HELP))
    out = []
    for n, (title, body) in enumerate(HELP):
        out.append(f'<section id="s{n}"><h2>{html.escape(title)}</h2>')
        for line in body.splitlines():
            if not line.strip():
                continue
            if line.startswith("# "):
                out.append(f"<h3>{html.escape(line[2:])}</h3>")
            elif "\t" in line:
                a, b = line.split("\t", 1)
                out.append(f'<div class="row"><b>{html.escape(a)}</b><span>{html.escape(b)}</span></div>')
            else:
                out.append(f"<p>{html.escape(line)}</p>")
        out.append("</section>")
    return (f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>인덱스 뷰어 도움말</title>'
            f"<style>{CSS}</style><h1>인덱스 뷰어 도움말</h1><p class=\"sub\">버전 {VERSION}</p>"
            f"<ol>{toc}</ol>{''.join(out)}</html>")


def save(target):
    target = Path(target)
    with tempfile.TemporaryDirectory(prefix="viewer_help_", ignore_cleanup_errors=True) as d:
        page, made = Path(d) / "help.html", Path(d) / "help.pdf"
        page.write_text(make_html(), encoding="utf-8")
        try:
            subprocess.run(
                [find_chrome(), "--headless=new", "--disable-gpu", "--no-first-run",
                 "--disable-background-networking", f"--user-data-dir={Path(d) / 'profile'}",
                 "--no-pdf-header-footer", "--generate-pdf-document-outline",
                 f"--print-to-pdf={made}", page.as_uri()],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise ValueError("PDF를 만드는 시간이 초과되었습니다.")
        data = made.read_bytes() if made.exists() else b""
        if not data.startswith(b"%PDF"):
            raise ValueError("Chrome이 PDF를 만들지 못했습니다.")
        tmp = target.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(target)


class HelpPdf:
    def setup_help(self):
        self.help_out, self.help_busy = Queue(), False

    def help_button(self, win):
        """도움말 창 아래의 저장 버튼."""
        bar = ttk.Frame(win, padding=(self.px(12), 0, self.px(12), self.px(10)))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="PDF로 저장", command=self.help_save).pack(side="right")

    def help_save(self):
        if self.help_busy:
            return
        parent = self.help_win if self.help_win and self.help_win.winfo_exists() else self
        p = filedialog.asksaveasfilename(parent=parent, initialfile="인덱스 뷰어 도움말",
                                         defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        self.help_busy = True
        self.auto_info.configure(text="도움말 PDF를 만드는 중...")
        out = self.help_out

        def work():
            try:
                save(p)
                out.put((True, p))
            except (OSError, ValueError, CDPError) as e:
                out.put((False, str(e)))
        threading.Thread(target=work, daemon=True).start()

    def help_poll(self):
        while not self.help_out.empty():
            ok, text = self.help_out.get()
            self.help_busy = False
            self.auto_info.configure(text=f"도움말 저장함: {Path(text).name}" if ok else "")
            self.notice.configure(text="" if ok else f"도움말 저장 실패: {text}")
            if ok:
                self.saved_file(text)
