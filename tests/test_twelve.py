"""백업, 오늘 분량, 별표·태그, 검색, 장 접기, 복습, 시간, 노트, 작은 모드, 화면."""
import _env
import json
import tempfile
import xml.dom.minidom
import zipfile
from datetime import date, timedelta
from pathlib import Path

import backup
import reading
import study
import viewer
import viewer_more

opened = []
viewer.webbrowser.open = opened.append
TODAY = date.today()


def make_book(out, key, name, depths):
    d = out / "wikidocs" / f"{key}_{name}"
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps({"book": name, "bookUrl": f"https://wikidocs.net/book/{key}",
        "items": [{"id": str(key + n), "no": n, "depth": x, "title": f"{n:02d} {name} 글",
                   "url": f"https://wikidocs.net/{key + n}"} for n, x in enumerate(depths, 1)]},
        ensure_ascii=False), encoding="utf-8")
    return d / "index.json"


with tempfile.TemporaryDirectory(dir=_env.TMP, ignore_cleanup_errors=True) as t:
    out = Path(t) / "output"
    b = make_book(out, 2000, "나책", [0, 0])
    a = make_book(out, 1000, "가책", [0, 1, 1, 0, 1, 2, 1, 0])
    v = viewer.Viewer(out)
    v.bell = lambda: None
    v.load(a)
    v.update()
    U = [i["url"] for i in v.items]

    def click(n, col):
        x, y, _, _ = v.tree.bbox(str(n), col)
        v.tree.event_generate("<Button-1>", x=x + 8, y=y + 5)
        v.tree.event_generate("<ButtonRelease-1>", x=x + 8, y=y + 5)
        v.update()

    # 5 장 접기와 진도
    assert v.kids == {0: [1, 2], 3: [4, 5, 6], 4: [5]}, v.kids
    v.select(1); v.open_selected()
    assert v.tree.set("0", "fold") == "▼ 1/2" and v.tree.set("3", "fold") == "▼ 0/3"
    click(3, "fold")
    assert v.visible == [0, 1, 2, 3, 7] and v.tree.set("3", "fold").startswith("▶") and len(opened) == 1
    v.step(1); assert opened[-1] == U[4] and v.current() == 4 and 4 in v.visible  # 접힌 글도 건너뛰지 않음
    v.fold_all(True); assert v.visible == [0, 3, 7]
    v.query.set("06"); assert v.visible == [5]
    v.query.set(""); v.fold_all(False); assert len(v.visible) == 8
    print("5 장 접기/진도 OK")

    # 2 오늘 분량
    v.set_goal(5)
    assert "오늘 2/5 (남음 3)" in v.info.cget("text"), v.info.cget("text")
    assert study.today_plan(v.items, v.note, 5) == (2, 3, TODAY + timedelta(days=1))
    assert study.today_plan(v.items, v.note, 8)[2] == TODAY
    assert study.today_plan(v.items, v.note, 0)[2] is None
    v.set_goal(2); assert "오늘 2/2 완료" in v.info.cget("text")
    print("2 오늘 분량 OK")

    # 3 별표·태그
    click(2, "star"); assert v.tree.set("2", "star") == "★" and U[2] in v.note.stars
    v.filter.set("별표"); assert v.visible == [2]; v.clear_filter()
    viewer_more.simpledialog.askstring = lambda *a, **k: " #중요, 다시 볼 글 ,중요"
    v.select(6); v.ask_tags(); assert v.note.tags[U[6]] == ["중요", "다시_볼_글"]
    v.query.set("#중요"); assert v.visible == [6]
    v.query.set("#중"); assert v.visible == []
    v.query.set("#"); assert len(v.visible) == 8; v.query.set("")
    print("3 별표·태그 OK")

    # 6 복습
    v.note.read_at[U[1]] = (TODAY - timedelta(days=1)).isoformat()
    v.show_info(); assert "복습 1" in v.info.cget("text")
    v.filter.set("복습할 글"); assert v.visible == [1]; v.clear_filter()
    v.select(1); v.review_done(); assert "복습" not in v.info.cget("text") and v.note.reviews[U[1]] == 1
    v.review_done(); assert v.note.reviews[U[1]] == 1  # 차례가 아니면 늘지 않음
    v.note.read_at[U[1]] = (TODAY - timedelta(days=7)).isoformat()
    assert study.review_due(v.note, U[1]); v.review_done()
    v.note.read_at[U[1]] = (TODAY - timedelta(days=40)).isoformat(); v.review_done()
    assert v.note.reviews[U[1]] == 3 and not study.review_due(v.note, U[1])
    print("6 복습 OK")

    # 7 읽은 시간
    clock = [1000.0]
    viewer_more.time.monotonic = lambda: clock[0]
    v.clock_stop(); v.note.time.clear(); v.note.days.clear()
    v.clock_start(U[0]); clock[0] += 15; v.clock_sample()
    assert v.note.time[U[0]] == 15
    viewer_more.desktop.idle_seconds = lambda: 500
    clock[0] += 15; v.clock_sample(); assert v.note.time[U[0]] == 15  # 자리 비움
    viewer_more.desktop.idle_seconds = lambda: 0
    clock[0] += 5000; v.clock_sample(); assert v.note.time[U[0]] == 15  # 너무 오래 켜 둠
    v.clock_start(U[1]); clock[0] += 20; v.load(b)
    assert json.loads(a.with_name("reading.json").read_text(encoding="utf-8"))["time"][U[1]] == 20 and not v.note.time
    v.load(a); s = study.stats(v.book, v.items, v.note); assert "0분 35초" in s
    w = v.show_stats(); v.update(); w.destroy()
    print("7 읽은 시간 OK")

    # 4 전체 검색
    v.select(2); v.update(); v.memo.insert("1.0", "사과 <메모> & 둘째\n줄"); v.flush_memo()
    q, find, lst, go = v.search_dialog()
    q.set("사과"); find(); assert lst.size() == 1 and lst.get(0).startswith("[메모] 가책")
    q.set("#중요"); find(); assert lst.get(0).startswith("[태그]")
    q.set("나책"); find(); assert lst.size() == 2
    n0 = len(opened); lst.selection_set(1); go(); v.update()
    assert v.book == "나책" and v.current() == 1 and len(opened) == n0
    bad = b.with_name("reading.json"); bad.write_text("{x", encoding="utf-8")
    study.search_all([(b, "나책", v.items)], "나책"); assert bad.read_text(encoding="utf-8") == "{x"; bad.unlink()
    v.load(a)
    print("4 전체 검색 OK")

    # 8 공부 노트
    rows = [i["url"] for i in study.note_rows(v.items, v.note)]
    assert rows == [U[0], U[2], U[3], U[6]], rows  # 속한 장까지
    for ext in ("docx", "md"):
        p = Path(t) / f"n.{ext}"
        viewer_more.filedialog.asksaveasfilename = lambda **k: str(p)
        v.save_note_doc(); assert p.exists()
    assert "★ 03 가책 글" in p.read_text(encoding="utf-8")
    with zipfile.ZipFile(Path(t) / "n.docx") as z:
        for n in z.namelist():
            xml.dom.minidom.parseString(z.read(n))
        assert "사과 &lt;메모&gt; &amp; 둘째" in z.read("word/document.xml").decode()
    print("8 공부 노트 OK")

    # 1 백업·복원
    v.backup_now(); z1 = next(backup.folder(out).glob("manual-*.zip"))
    v.select(2); v.update(); v.memo.delete("1.0", "end"); v.memo.insert("1.0", "바뀐 메모"); v.flush_memo()
    v.restore(z1); v.update()
    assert v.note.notes[U[2]].startswith("사과") and list(backup.folder(out).glob("before-restore-*.zip"))
    v.flush_memo(); assert reading.Reading(a).notes[U[2]].startswith("사과")
    keep = a.read_bytes()
    for name, body in (("../x/reading.json", "{}"), ("a/b/evil.exe", "{}"), ("a/../reading.json", "{}"),
                       ("wikidocs/b/reading.json", "{broken")):
        e = Path(t) / "e.zip"
        with zipfile.ZipFile(e, "w") as z:
            z.writestr(name, body)
        try:
            backup.restore(out, e); raise SystemExit(f"거부하지 않음: {name}")
        except ValueError:
            pass
    (Path(t) / "bad.zip").write_bytes(b"zz"); v.restore(Path(t) / "bad.zip"); assert "복원 실패" in v.notice.cget("text")
    assert a.read_bytes() == keep
    assert backup.daily(out) and backup.daily(out) is None
    for k in range(40):
        (backup.folder(out) / f"auto-2020-01-{k:02d}.zip").write_bytes(b"")
    next(backup.folder(out).glob(f"auto-{TODAY.isoformat()}.zip")).unlink(); backup.daily(out)
    assert len(list(backup.folder(out).glob("auto-*"))) == 30 and z1.exists()
    print("1 백업·복원 OK")

    # 9 작은 모드
    v.update(); g = v.winfo_width()
    v.toggle_mini(); v.update()
    assert not v.tree.winfo_ismapped() and v.memo.winfo_ismapped() and v.attributes("-topmost") and v.winfo_height() < 400
    n0 = len(opened); v.step(1); assert len(opened) == n0 + 1
    v.toggle_mini(); v.update(); assert v.tree.winfo_ismapped() and not v.attributes("-topmost") and abs(v.winfo_width() - g) < 5
    print("9 작은 모드 OK")

    # 10 화면
    v.dark.set(True); v.show_row["line"].set(False); v.change_view(); v.change_font(3); v.update()
    assert not v.frames["line"].winfo_ismapped() and v.frames["find"].winfo_ismapped() and v.font_size == 13
    for _ in range(20):
        v.change_font(1)
    assert v.font_size == 20; v.font_size = 13; v.save_option()
    v.destroy()
    v = viewer.Viewer(out); v.update()
    assert v.dark.get() and not v.frames["line"].winfo_ismapped() and v.font_size == 13 and v.goal == 2
    v.dark.set(False); v.change_view(); v.update(); v.destroy()
    (out / "viewer_option.json").write_text('{"goal":"x","font":true,"hidden":5}', encoding="utf-8")
    v = viewer.Viewer(out); assert (v.goal, v.font_size) == (0, 10); v.destroy()
    # 예전 형식의 기록
    a.with_name("reading.json").write_text(json.dumps({"last": U[0], "read": [U[0]], "notes": {}, "files": {}}), encoding="utf-8")
    r = reading.Reading(a); assert r.read == {U[0]} and not study.review_due(r, U[0])
    print("10 화면/예전 기록 OK")
print("ALL OK")
