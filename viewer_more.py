"""뷰어 추가 기능: 백업, 오늘 분량, 별표·태그, 전체 검색, 장 접기, 복습, 시간, 노트, 작은 모드, 화면."""
import os
import time
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

import backup
import desktop
import export
import study
import theme
from help_text import HELP, VERSION
from paths import safe_name

IDLE_SEC, OPEN_LIMIT, SAMPLE_SEC = 120, 1800, 15
ROWS = (("top", "열기 방식 줄"), ("line", "URL 줄"), ("auto", "주기 줄"), ("find", "검색 줄"), ("note", "메모 칸"), ("ai", "요약 칸"), ("shot", "캡처 줄"))


class More:
    # ---------- 준비 ----------
    def setup_more(self):
        o = self.read_options()

        def number(key, default, lo, hi):
            v = o.get(key)
            return min(hi, max(lo, v)) if isinstance(v, int) and not isinstance(v, bool) else default
        self.goal = number("goal", 0, 0, 999)
        self.font_size = number("font", 10, 8, 20)
        self.dark = tk.BooleanVar(value=bool(o.get("dark")))
        hidden = o.get("hidden") if isinstance(o.get("hidden"), list) else ["line"]
        self.show_row = {k: tk.BooleanVar(value=k not in hidden) for k, _ in ROWS}
        self.mini, self.normal_geometry = False, None
        self.collapsed, self.reach, self.kids = set(), [], {}
        self.clock, self.clock_job, self.unsaved = None, None, 0
        self.help_win = None

    def more_options(self):
        return {"goal": self.goal, "font": self.font_size, "dark": self.dark.get(),
                "hidden": [k for k, v in self.show_row.items() if not v.get()]}

    def build_menus(self, bar):
        sep = None
        copies = [(s, lambda m=m, s=s: self.copy_list(m, s)) for s, m in (
            ("텍스트 복사", export.as_text), ("URL 복사", export.as_urls),
            ("텍스트 + URL 복사", export.as_both), ("텍스트 + URL + 메모 복사", export.as_memo))]
        saves = [(s, lambda m=m: self.save_list(m)) for s, m in (
            ("텍스트 저장...", export.as_text), ("URL 저장...", export.as_urls),
            ("텍스트 + URL 저장... (txt, csv, md)", export.as_both),
            ("텍스트 + URL + 메모 저장... (txt, csv, md)", export.as_memo))]
        self.menus = []
        for name, entries in (
            ("파일", [("HTML에서 인덱스 추가...", self.add_index), ("URL로 인덱스 생성...", self.show_url),
                    sep, ("인덱스 불러오기...", self.choose), ("폴더로 불러오기...", self.choose_dir),
                    sep, ("저장된 파일 열기...\tCtrl+O", self.files_window),
                    sep, ("기록 백업", self.backup_now), ("기록 복원...", self.choose_restore),
                    sep, ("끝내기", self.destroy)]),
            ("이동", [("이전 글 열기", lambda: self.step(-1)), ("선택한 글 열기", self.open_selected),
                    ("다음 글 열기", lambda: self.step(1)), sep, ("검색\tCtrl+F", self.focus_find),
                    ("검색과 필터 해제", self.clear_filter)]),
            ("보기", [("작은 모드\tCtrl+M", self.toggle_mini), sep,
                    ("글자 크게\tCtrl++", lambda: self.change_font(1)),
                    ("글자 작게\tCtrl+-", lambda: self.change_font(-1)),
                    ("어두운 화면", self.change_view, self.dark), sep]
             + [(text, self.change_view, self.show_row[k]) for k, text in ROWS]
             + [sep, ("장 모두 접기", lambda: self.fold_all(True)),
                ("장 모두 펼치기", lambda: self.fold_all(False))]),
            ("목록 뽑기", copies + [sep] + saves),
            ("도구", [("내 자료에 질문...\tCtrl+K", self.ask_window), ("책 전체 정리...", self.book_window), sep,
                    ("전체 책 검색...", self.search_dialog), ("목차 변경 비교(HTML)...", self.choose_compare),
                    ("PDF 폴더 짝 맞추기...", self.choose_pdf_dir), sep,
                    ("요약하기 / 중지", self.ai_button),
                    ("캡처 요약하기", lambda: self.ai_button("capture")), ("PDF 요약하기", lambda: self.ai_button("pdf")), ("요약 크게 보기", self.big_summary), ("요약 복사", self.ai_copy),
                    ("요약을 파일로 저장...", self.summary_save),
                    ("책 전체 요약 저장...", lambda: self.summary_save(True)),
                    ("요약 지우기", self.ai_delete), sep,
                    ("화면을 그림으로 저장", lambda: self.shot_button("png")),
                    ("화면을 PDF로 저장", lambda: self.shot_button("pdf")),
                    ("연속 저장 / 중지", self.batch_button), sep,
                    ("책의 PDF 합치기...", self.merge_book), ("PDF 파일 골라 합치기...", self.merge_files), sep,
                    ("오늘 읽을 분량...", self.ask_goal), ("읽은 시간 통계", self.show_stats),
                    ("공부 노트 만들기... (docx, md)", self.save_note_doc)]),
            ("도움말", [("도움말 보기\tF1", self.help_window),
                     ("단축키", lambda: self.help_window("단축키")),
                     ("문제 해결", lambda: self.help_window("문제 해결")),
                     ("도움말 PDF로 저장...", self.help_save), sep,
                     ("MCP 서버 안내", self.mcp_info),
                     ("기록 폴더 열기", self.open_data), ("프로그램 정보", self.about)])):
            b = ttk.Menubutton(bar, text=name, style="Menu.TMenubutton")
            b["menu"] = self.make_menu(b, entries)
            b.pack(side="left")
        # 글 하나에 쓰는 오른쪽 클릭 메뉴
        self.popup = self.make_menu(self, [
            ("이 글의 텍스트 복사", lambda: self.copy_one("title")),
            ("이 글의 URL 복사", lambda: self.copy_one("url")), sep,
            ("PDF 열기", self.open_pdf), ("PDF 연결...", self.choose_pdf),
            ("PDF 연결 해제", self.unlink_pdf), sep, ("별표 켜기/끄기", self.toggle_star),
            ("태그...", self.ask_tags), ("복습 완료", self.review_done)])

    def make_menu(self, parent, entries):
        m = tk.Menu(parent, tearoff=False)
        for e in entries:
            if e is None:
                m.add_separator()
                continue
            text, _, key = e[0].partition("\t")
            if len(e) == 3:
                m.add_checkbutton(label=text, command=e[1], variable=e[2], accelerator=key)
            else:
                m.add_command(label=text, command=e[1], accelerator=key)
        self.menus.append(m)
        return m

    def focus_find(self):
        if self.mini:
            self.toggle_mini()
        if not self.show_row["find"].get():
            self.show_row["find"].set(True)
            self.change_view()
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")

    def show_url(self):
        self.show_row["line"].set(True)
        self.change_view()
        self.url_entry.focus_set()

    # ---------- 도움말 ----------
    def help_window(self, section=None):
        if self.help_win and self.help_win.winfo_exists():
            self.help_win.destroy()
        win = self.help_win = tk.Toplevel(self)
        win.title("도움말")
        win.transient(self)
        win.geometry(f"{self.px(780)}x{self.px(560)}")
        win.bind("<Escape>", lambda e: win.destroy())
        self.help_button(win)
        lst = tk.Listbox(win, width=18, exportselection=False, activestyle="none")
        lst.pack(side="left", fill="y", padx=(self.px(12), 0), pady=self.px(12))
        out = tk.Text(win, wrap="word", padx=self.px(18), pady=self.px(14), spacing1=self.px(2),
                      spacing3=self.px(3), tabs=(self.px(130),))
        sb = ttk.Scrollbar(win, command=out.yview)
        out.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=self.px(12), padx=(0, self.px(12)))
        out.pack(fill="both", expand=True, padx=(self.px(10), 0), pady=self.px(12))
        for title, _ in HELP:
            lst.insert("end", "  " + title)
        self.paint(win)
        c, size = self.colors(), self.font_size
        out.tag_configure("title", font=(theme.FAMILY, size + 6, "bold"), spacing3=self.px(8))
        out.tag_configure("sub", font=(theme.FAMILY, size + 1, "bold"), foreground=c["accent"],
                          spacing1=self.px(10))

        def show(event=None):
            sel = lst.curselection()
            if not sel:
                return
            title, body = HELP[sel[0]]
            out.configure(state="normal")
            out.delete("1.0", "end")
            out.insert("end", title + "\n", "title")
            for s in body.splitlines():
                out.insert("end", (s[2:] if s.startswith("# ") else s) + "\n",
                           "sub" if s.startswith("# ") else ())
            out.configure(state="disabled")
        lst.bind("<<ListboxSelect>>", show)
        names = [t for t, _ in HELP]
        lst.selection_set(names.index(section) if section in names else 0)
        show()
        lst.focus_set()
        win.body, win.sections, win.show = out, lst, show
        return win

    def open_data(self):
        self.output.mkdir(parents=True, exist_ok=True)
        os.startfile(self.output)

    def about(self):
        messagebox.showinfo("프로그램 정보", f"인덱스 뷰어 {VERSION}\n\n기록 위치: {self.output}", parent=self)

    def text_window(self, title, text):
        win = tk.Toplevel(self)
        win.title(title)
        win.transient(self)
        out = tk.Text(win, width=80, height=24)
        out.insert("1.0", text)
        out.configure(state="disabled")
        out.pack(fill="both", expand=True, padx=12, pady=12)
        self.paint(win)
        return win

    # ---------- 1 백업·복원 ----------
    def daily_backup(self):
        try:
            backup.daily(self.output)
        except OSError as e:
            self.notice.configure(text=f"자동 백업 실패: {e}")

    def backup_now(self):
        self.flush_memo()
        self.clock_flush()
        try:
            p = backup.manual(self.output)
        except OSError as e:
            self.notice.configure(text=f"백업 실패: {e}")
            return
        self.auto_info.configure(text=f"백업함: {p.name}" if p else "백업할 기록이 없습니다.")

    def choose_restore(self):
        d = backup.folder(self.output)
        p = filedialog.askopenfilename(title="되돌릴 백업", filetypes=[("백업", "*.zip")],
                                       initialdir=d if d.exists() else None)
        if p and messagebox.askyesno("기록 복원", f"{Path(p).name}의 기록으로 되돌립니다.\n"
                                     "현재 기록은 먼저 따로 백업합니다. 계속할까요?", parent=self):
            self.restore(p)

    def restore(self, path):
        self.flush_memo()
        self.clock_stop()
        if self.running():
            self.stop_auto()
        try:
            n = backup.restore(self.output, path)
        except (OSError, ValueError) as e:
            self.notice.configure(text=f"복원 실패: {e}")
            return
        self.memo_url = None  # 화면의 메모가 되돌린 기록을 덮어쓰지 않게 한다
        if self.path:
            self.load(self.path)
        self.notice.configure(text="")
        self.auto_info.configure(text=f"기록 파일 {n}개를 되돌렸습니다.")

    # ---------- 2 오늘 분량 ----------
    def ask_goal(self):
        n = simpledialog.askinteger("오늘 읽을 분량", "하루에 몇 편 읽을까요? (0이면 끔)", parent=self,
                                    minvalue=0, maxvalue=999, initialvalue=self.goal)
        if n is not None:
            self.set_goal(n)

    def set_goal(self, n):
        self.goal = n
        self.save_option()
        if self.note:
            self.show_info()

    def plan_text(self):
        due = sum(study.review_due(self.note, i["url"]) for i in self.items)
        text = f"   복습 {due}" if due else ""
        if self.goal:
            done, left, end = study.today_plan(self.items, self.note, self.goal)
            text += f"   오늘 {done}/{self.goal}" + (f" (남음 {left})" if left else " 완료")
            text += f", {end:%m/%d} 완독 예상" if end else ""
        return text

    # ---------- 3 별표·태그 ----------
    def toggle_star(self):
        n = self.current()
        if n is not None:
            self.note.toggle_star(self.items[n]["url"])
            self.marks(n)

    def ask_tags(self):
        n = self.current()
        if n is None:
            return
        old = ", ".join(self.note.tags.get(self.items[n]["url"], []))
        s = simpledialog.askstring("태그", "쉼표로 구분해 입력하세요. 검색 칸에 #태그로 찾습니다.",
                                   parent=self, initialvalue=old)
        if s is not None:
            self.note.set_tags(self.items[n]["url"], s)
            self.marks(n)

    # ---------- 4 전체 검색 ----------
    def search_books(self):
        out = []
        self.fill_books()
        for p, book, _ in self.books:
            try:
                out.append((p, book, self.read_index(p)[1]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        return out

    def search_dialog(self):
        self.flush_memo()
        win = tk.Toplevel(self)
        win.title("전체 책 검색")
        win.transient(self)
        q = tk.StringVar()
        entry = ttk.Entry(win, textvariable=q, width=70)
        entry.pack(fill="x", padx=12, pady=(12, 6))
        lst = tk.Listbox(win, width=90, height=18, exportselection=False)
        lst.pack(fill="both", expand=True, padx=12)
        info = ttk.Label(win, text="제목, 메모, #태그를 찾습니다. Enter로 검색, 더블클릭으로 이동합니다.")
        info.pack(anchor="w", padx=12, pady=8)
        found = []

        def find(event=None):
            found[:] = study.search_all(self.search_books(), q.get())
            lst.delete(0, "end")
            for _, n, book, title, where in found:
                lst.insert("end", f"[{where}] {book} - {n + 1}. {title}")
            info.configure(text=f"{len(found)}개 찾음")

        def go(event=None):
            sel = lst.curselection()
            if sel:
                path, n = found[sel[0]][:2]
                win.destroy()
                self.go_to(path, n)
        entry.bind("<Return>", find)
        lst.bind("<Double-1>", go)
        lst.bind("<Return>", go)
        self.paint(win)
        entry.focus_set()
        return q, find, lst, go

    def go_to(self, path, n):
        """책을 바꾸고 글을 선택만 한다."""
        if not self.path or Path(path).resolve() != self.path.resolve():
            self.load(path)
        self.clear_filter()
        if n < len(self.items):
            self.select(n)

    # ---------- 5 장 접기 ----------
    def fold_marks(self):
        for c, kids in self.kids.items():
            r = sum(self.items[k]["url"] in self.note.read for k in kids)
            arrow = "▶" if self.items[c]["url"] in self.collapsed else "▼"
            self.tree.set(str(c), "fold", f"{arrow} {r}/{len(kids)}")

    def toggle_fold(self):
        n = self.current()
        if n in self.kids:
            self.collapsed ^= {self.items[n]["url"]}
            self.apply_filter()
            self.fold_marks()

    def fold_all(self, on):
        self.collapsed = {self.items[c]["url"] for c in self.kids} if on else set()
        self.apply_filter()
        self.fold_marks()

    def unfold_to(self, n):
        """접힌 장 안의 글이면 그 장을 펼친다."""
        up = {self.items[c]["url"] for c, kids in self.kids.items() if n in kids}
        if up & self.collapsed:
            self.collapsed -= up
            self.apply_filter()
            self.fold_marks()

    # ---------- 6 복습 ----------
    def review_done(self):
        n = self.current()
        if n is None:
            return
        u = self.items[n]["url"]
        if not study.review_due(self.note, u):
            self.auto_info.configure(text="아직 복습할 차례가 아닙니다.")
            return
        self.note.review(u)
        self.show_info()
        left = len(study.REVIEW_DAYS) - self.note.reviews[u]
        self.auto_info.configure(text=f"복습 완료 (남은 복습 {left}번)")

    # ---------- 7 읽은 시간 ----------
    def clock_start(self, url):
        self.clock_stop()
        now = time.monotonic()
        self.clock = [url, now, now]
        self.clock_job = self.after(SAMPLE_SEC * 1000, self.clock_tick)

    def clock_tick(self):
        self.clock_job = None
        if self.clock:
            self.clock_sample()
            self.unsaved += 1
            if self.unsaved >= 4:
                self.clock_flush()
            self.clock_job = self.after(SAMPLE_SEC * 1000, self.clock_tick)

    def clock_sample(self):
        """자리를 비웠거나 한 글을 30분 넘게 켜 두면 더하지 않는다."""
        url, start, last = self.clock
        now = time.monotonic()
        self.clock[2] = now
        if desktop.idle_seconds() < IDLE_SEC and now - start <= OPEN_LIMIT:
            self.note.add_time(url, min(now - last, SAMPLE_SEC * 2), date.today().isoformat())

    def clock_flush(self):
        self.unsaved = 0
        if self.note and self.clock:
            try:
                self.note.save()
            except OSError as e:
                self.notice.configure(text=f"시간 기록 저장 실패: {e}")

    def clock_stop(self):
        if self.clock_job:
            self.after_cancel(self.clock_job)
            self.clock_job = None
        if self.clock:
            self.clock_sample()
            self.clock_flush()
        self.clock = None

    def show_stats(self):
        if self.note:
            if self.clock:
                self.clock_sample()
            return self.text_window("읽은 시간", study.stats(self.book, self.items, self.note))

    # ---------- 8 공부 노트 ----------
    def save_note_doc(self):
        if not self.items:
            return
        self.flush_memo()
        if not study.note_rows(self.items, self.note):
            self.auto_info.configure(text="메모, 별표, 태그, 요약이 있는 글이 없습니다.")
            return
        p = filedialog.asksaveasfilename(initialdir=self.path.parent, defaultextension=".docx",
                                         initialfile=safe_name(self.book) + " 공부 노트",
                                         filetypes=[("Word", "*.docx"), ("마크다운", "*.md")])
        if not p:
            return
        try:
            if p.lower().endswith(".md"):
                Path(p).write_text(study.note_markdown(self.book, self.items, self.note),
                                   encoding="utf-8")
            else:
                study.save_docx(p, self.book, self.items, self.note)
        except OSError as e:
            self.notice.configure(text=f"노트 저장 실패: {e}")
            return
        self.auto_info.configure(text=f"공부 노트 저장함: {Path(p).name}")
        self.saved_file(p)

    # ---------- 9 작은 모드 ----------
    def toggle_mini(self):
        self.mini = not self.mini
        if self.mini:
            self.normal_geometry = self.geometry()
            self.b_back.pack(side="right", padx=self.px(8))
        else:
            self.b_back.pack_forget()
        self.layout()
        self.attributes("-topmost", self.mini or self.running())
        if self.mini:
            self.update_idletasks()
            self.geometry(f"{max(self.px(660), self.frames['bar'].winfo_reqwidth())}x{self.winfo_reqheight()}")
        else:
            self.geometry(self.normal_geometry)

    def layout(self):
        """보일 줄만 다시 놓는다. 메모와 아래 버튼은 작은 모드에서도 남긴다."""
        for f in self.frames.values():
            f.pack_forget()
        self.frames["status"].pack(side="bottom", fill="x")
        self.frames["bar"].pack(side="bottom", fill="x")
        if not self.mini and self.show_row["shot"].get():
            self.frames["shot"].pack(side="bottom", fill="x")
        if not self.mini and self.show_row["ai"].get():
            self.frames["ai"].pack(side="bottom", fill="x")
        if self.mini or self.show_row["note"].get():
            self.frames["note"].pack(side="bottom", fill="x")
        for k in ("menu", "first", "top", "line", "auto", "notice", "find"):
            if k == "notice" or not self.mini and (k not in self.show_row or self.show_row[k].get()):
                self.frames[k].pack(fill="x")
        if not self.mini:
            self.frames["mid"].pack(fill="both", expand=True)
        self.after_idle(self.fit)

    def fit(self, event=None):
        """창이 낮으면 요약 칸과 메모 칸을 줄여 목록이 다섯 줄은 보이게 한다."""
        if event is not None and event.widget is not self:
            return
        line = tkfont.nametofont("TkTextFont", root=self).metrics("linespace")
        memo, size = int(self.memo["height"]), int(self.ai_text["height"])
        used = sum(f.winfo_reqheight() for k, f in self.frames.items()
                   if k != "mid" and f.winfo_manager()) - memo * line
        if self.frames["ai"].winfo_manager():
            used -= size * line
        room = (self.winfo_height() - used - (line + self.px(9)) * 5 - self.px(50)) // line
        new_memo = 3 if self.mini or room >= 5 else 1
        new_size = min(7, max(2, room - new_memo))
        if (new_memo, new_size) != (memo, size):
            self.memo.configure(height=new_memo)
            self.ai_text.configure(height=new_size)

    # ---------- 10 화면 ----------
    def change_font(self, d):
        self.font_size = min(20, max(8, self.font_size + d))
        self.change_view()

    def change_view(self):
        self.save_option()
        self.apply_view()

    def colors(self):
        return theme.DARK if self.dark.get() else theme.LIGHT

    def paint(self, win):
        theme.paint(win, self.colors())
        win.update_idletasks()
        theme.title_bar(win, self.dark.get())

    def apply_view(self):
        c = self.colors()
        theme.fonts(self, self.font_size)
        theme.style(self, c, self.font_size, self.k)
        self.configure(background=c["bg"])
        self.tree.tag_configure("odd", background=c["odd"])
        self.tree.tag_configure("read", foreground=c["read"])
        self.tree.tag_configure("chapter", background=c["chapter"],
                                font=(theme.FAMILY, self.font_size, "bold"))
        self.layout()
        self.paint(self)
