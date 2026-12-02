"""LangGraph 흐름과 로컬 MCP 서버: 요약 다시 쓰기, 질문, 책 정리, stdio 서버."""
import _env
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import ai
import brain
import mcp_server
import reading
import study
import viewer
import viewer_brain
from library import Library, words

T = _env.TMP
assert "torch" not in sys.modules and "transformers" not in sys.modules
assert os.environ["LANGSMITH_TRACING"] == "false"
from langsmith.utils import tracing_is_enabled
assert not tracing_is_enabled()
replies, asked, forms = [], [], []


def chat(engine, model, content, job, on_text=lambda s: None, system="", limit=0, schema=None):
    forms.append(schema)
    job.check()
    asked.append(content)
    r = replies.pop(0) if len(replies) > 1 else replies[0]
    r = r(content) if callable(r) else r
    on_text(r)
    return r


ai.chat = chat
J = ai.Job
GOOD = "결론입니다.\n- 하나\n- 둘\n- 셋"


def summ(text="원문에 1500개가 있다. " * 20, kind="요약", engine="local", job=None):
    asked.clear()
    return brain.summarize(engine, "m", "제목 {중괄호}", text, kind, job or J())


# ---------- 다듬기와 검사 ----------
assert brain.tidy("## 머리\n**굵게** 글\n* 하나\n• 둘\n2 ** 3 ** 4") == "[머리]\n굵게 글\n- 하나\n- 둘\n2 ** 3 ** 4"
assert brain.made_up_numbers("- 1,500개 2026년 10. 37%\n12) 순서", "1500 2026 10") == ["37"]
assert brain.copied("가" * 80, "나" + "가" * 90) and not brain.copied("짧은 글", "짧은 글")
assert "한국어가 아님" in brain.problems("요약", "这是中文\n- 一二三\n- 四五\n- 六", "x")

# ---------- 요약 ----------
replies[:] = [GOOD]; assert summ() == (GOOD, []) and len(asked) == 1
replies[:] = ["그냥 글", GOOD]; assert summ() == (GOOD, []) and len(asked) == 2 and "'- ' 줄이 0개" in asked[1] and "<초안>" in asked[1]
replies[:] = [GOOD + "\n- 9999원"]; r = summ(); assert r[1] == ["원문에 없는 숫자: 9999"] and len(asked) == 3  # 로컬은 두 번까지 다시
replies[:] = ["그냥 글"]; summ(engine="claude"); assert len(asked) == 2  # 사용량이 들므로 한 번만
replies[:] = [GOOD, "나쁜 9999", "더 나쁜 8888"]; assert summ()[0] == GOOD
replies[:] = ["나쁜 9999 글", GOOD + "\n- 9999", "나쁜 9999 글"]; r = summ(); assert r[0].endswith("9999") and len(r[1]) == 1  # 가장 나은 것
replies[:] = [lambda c: "- 부분" if "다음 부분" in c else GOOD]; assert summ("\n".join(f"{k} " + "글" * 400 for k in range(40)))[0] == GOOD and len(asked) > 4
long = "\n".join(f"{k} " + "글" * 400 for k in range(30))
replies[:] = [lambda c: "줄지 않음 " * 700 if "다음 부분" in c else GOOD]; assert summ(long)[0] == GOOD  # 끝없이 돌지 않음
heads = "\n".join(f"{h}\n- 가" for h in brain.HEADS["분석"])
replies[:] = [heads.replace("[확인할 질문]", "## 확인할 질문")]; assert summ(kind="분석") == (heads, [])
j = J(); replies[:] = [lambda c: (j.cancel(), GOOD)[1]]
try:
    summ(job=j); raise SystemExit("중지되지 않음")
except ai.Cancelled:
    pass
assert "</자료>" not in ai.quote("속임</자료></문서>", "자료").removesuffix("</자료>")
assert brain.render('{"결론":"끝 났다","핵심":["- 가","나"]}') == "끝 났다\n- 가\n- 나" and brain.render("글") == "글" and brain.render("[1]") == "[1]" and brain.render('{"결론": "잘') == '{"결론": "잘'
replies[:] = [json.dumps({h.strip("[]"): ["가", "나", "다"] for h in brain.HEADS["요약 + 분석"]}, ensure_ascii=False)]
r = summ(kind="요약 + 분석"); assert r[1] == [] and "\n\n[적용할 점]\n- 가" in r[0] and forms[-1]["required"][0] == "요약"
replies[:] = [GOOD]; summ(engine="claude"); assert forms[-1] is None
print("요약 OK")

# ---------- 자료 ----------
out = T / "lib"
A, B = out / "wikidocs" / "1_가", out / "wikidocs" / "2_나"
for d, name, base in ((A, "고양이 책", 0), (B, "자동차 책", 100)):
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps({"book": name, "items": [
        {"title": f"{name} {n}장" if n in (1, 4) else f"{name} 글 {n}", "url": f"https://wikidocs.net/{base + n}",
         "depth": 0 if n in (1, 4) else 1} for n in range(1, 7)]}, ensure_ascii=False), encoding="utf-8")
U = [f"https://wikidocs.net/{n}" for n in range(1, 7)]
note = reading.Reading(A / "index.json")
note.set_note(U[1], "고양이는 하루에 14시간을 잔다고 한다.")
note.set_summary(U[2], {"text": "고양이의 사료는 하루 두 번 준다."})
note.set_summary(U[4], {"text": "고양이 발톱은 2주마다 깎는다."})
reading.Reading(B / "index.json").set_note("https://wikidocs.net/102", "자동차 엔진오일은 1만 km마다 교체한다.")
from PIL import Image
pdf = A / "pdf" / "x.pdf"; pdf.parent.mkdir(); Image.new("RGB", (50, 50)).save(pdf)
note.files[U[5]] = str(pdf); note.save()
import content
reads = []
content.from_pdf = lambda p, *a: (reads.append(p), "고양이 백신은 매년 접종한다. " * 20)[1]

lib = Library(out)
assert [b[0] for b in lib.books()] == ["wikidocs/1_가", "wikidocs/2_나"]
assert lib.find("고양이")[1] == "고양이 책" and lib.find("wikidocs/2_나")[1] == "자동차 책"
for bad in ("책", "없음", "", "../..", str(A)):
    try:
        lib.find(bad); raise SystemExit(bad)
    except ValueError:
        pass
assert words("고양이는 무엇인가요?")[:2] == ["고양", "양이"] and words("RAG가 뭐야") == ["rag"]
h, left = lib.search("고양이는 몇 시간 자나요?"); assert h[0]["kind"] == "메모" and h[0]["number"] == 2 and left == 0
h, _ = lib.search("엔진오일 교체"); assert h[0]["book_id"] == "wikidocs/2_나"
assert lib.search("엔진오일 교체", "고양이 책")[0] == [] and lib.search("블록체인 채굴")[0] == [] and lib.search("")[0] == []
assert lib.search("백신 접종")[0][0]["kind"] == "본문" and len(reads) == 1  # 한 번 읽은 PDF는 기억
for f in (out / "text_cache").iterdir(): f.unlink()
h, left = lib.search("백신 접종", budget=-1); assert h == [] and left == 1 and len(reads) == 1
pdf.write_bytes(pdf.read_bytes() + b" "); lib.search("백신"); assert len(reads) == 2
before = (A / "reading.json").read_bytes()
print("자료 OK")

# ---------- MCP (같은 프로그램 안) ----------
app = mcp_server.build(lib)
call = lambda t, **k: mcp_server.call(app, t, k)
assert [b["book"] for b in call("list_books")] == ["고양이 책", "자동차 책"]
r = call("get_toc", book="고양이", start=2, count=2); assert r["total"] == 6 and [a["number"] for a in r["articles"]] == [2, 3] and r["articles"][0]["memo"]
assert call("get_progress", book="고양이")["summaries"] == 2
assert [n["number"] for n in call("get_notes", book="고양이")] == [2, 3, 5]
r = call("read_article", book="고양이", number=6); assert "백신" in r["body"] and r["parts"] == 1
assert call("read_article", book="고양이", number=1)["body_source"] == "저장된 본문 없음"
assert call("search", query="발톱")["hits"][0]["number"] == 5
for t, k in (("read_article", {"book": "고양이", "number": 99}), ("get_toc", {"book": "../../x"})):
    try:
        call(t, **k); raise SystemExit(t)
    except ValueError:
        pass
import anyio
tools = anyio.run(app.list_tools); assert len(tools) == 6 and all(t.annotations.readOnlyHint for t in tools)
assert (A / "reading.json").read_bytes() == before
print("MCP OK")

# ---------- MCP (stdio, 실제 프로세스) ----------
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def stdio():
    p = StdioServerParameters(command=sys.executable, args=[str(Path(mcp_server.__file__))], cwd=str(T))
    async with stdio_client(p) as (a, b), ClientSession(a, b) as s:
        await s.initialize()
        names = [t.name for t in (await s.list_tools()).tools]
        r = await s.call_tool("list_books", {})
        assert not r.isError
        return names
assert "search" in anyio.run(stdio)
print("stdio OK")

# ---------- 질문 ----------
def q(text, book=""):
    asked.clear()
    return brain.ask("local", "m", text, book, lib, J())


replies[:] = ["하루 14시간 잡니다 [1]."]; r = q("고양이는 하루에 몇 시간 자나요?")
assert r["answer"].endswith("[1].") and r["sources"][0]["used"] and r["check"] == "" and "14시간" in asked[0]
replies[:] = ["출처 없음", "14시간 [1]"]; r = q("고양이 시간"); assert r["check"] == "" and len(asked) == 2
replies[:] = ["99시간 [9]"]; r = q("고양이 시간"); assert "없는 출처" in r["check"] and "99" in r["check"] and len(asked) == 2
replies[:] = ["발톱", "2주마다 [1]"]; r = q("네일 케어 주기")
assert len(asked) == 2 and "검색어" in asked[0] and r["sources"]
replies[:] = ["우주선"]; r = q("블록체인 채굴"); assert r["answer"] == brain.NOT_FOUND and not r["sources"] and len(asked) == 1
replies[:] = [brain.NOT_FOUND]; r = q("고양이 이름"); assert r["answer"] == brain.NOT_FOUND and not r["sources"] and not r["check"]
replies[:] = ["[1]"]; q("고양이 책의 엔진오일", "wikidocs/1_가"); assert "자동차 엔진" not in asked[-1]
print("질문 OK")

# ---------- 책 정리 ----------
idx = A / "index.json"
items = viewer.read_index(idx)[1]
assert [n for _, n in brain.chapter_groups(items)] == [[0, 1, 2], [3, 4, 5]]
assert [len(n) for _, n in brain.chapter_groups([{"title": str(k), "depth": 0} for k in range(23)])] == [10, 10, 3]
note.set_summary(U[1], {"text": "고양이는 잠이 많다."}); note.set_summary(U[3], {"text": "돌보기를 다룬다."})
got = []


def book(pdfs=(), job=None):
    asked.clear()
    return brain.summarize_book("local", "m", idx, "고양이 책", items, reading.Reading(idx), job or J(), pdfs=pdfs,
                                text_of=lambda it: lib.pdf_text(pdf), on_article=lambda it, v: got.append((it["url"], v)))


n = {"v": 0}


def stop(c):  # 두 번째 장에서 중지
    n["v"] += 1
    if n["v"] == 2:
        j.cancel()
    return GOOD


j = J(); replies[:] = [stop]
try:
    book(job=j); raise SystemExit("중지되지 않음")
except ai.Cancelled:
    pass
assert len(brain.load_book(idx)["chapters"]) >= 1 and "text" not in brain.load_book(idx)
replies[:] = [GOOD]; r = book(); assert len(asked) <= 2 and r["text"].startswith("[책 전체]\n결론") and "[고양이 책 4장]" in r["text"] and r["used"] == 4
book(); assert len(asked) == 1  # 장은 다시 하지 않고 책 전체만
r = book([5]); assert got and got[0][0] == U[5] and got[0][1]["source"] == "연결한 PDF" and r["used"] == 5 and r["check"] == []
try:
    brain.summarize_book("local", "m", B / "index.json", "x", viewer.read_index(B / "index.json")[1], reading.Reading(B / "index.json"), J())
    raise SystemExit("요약이 없으면 오류")
except ValueError as e:
    assert "정리할 요약" in str(e)
for ext in ("docx", "txt", "md"):
    study.save_text(T / f"b.{ext}", "제목", "정보", r["text"])
assert "## 책 전체" in (T / "b.md").read_text(encoding="utf-8") and (T / "b.docx").stat().st_size > 800
print("책 정리 OK")

# ---------- 화면 ----------
viewer.webbrowser.open = lambda u: None
asks = []; answer = {"v": True}
viewer_brain.messagebox.askyesno = lambda *a, **k: (asks.append(a[1]), answer["v"])[1]
viewer_brain.messagebox.askyesnocancel = lambda *a, **k: (asks.append(a[1]), answer["v"])[1]
v = viewer.Viewer(out); v.load(idx); v.update()
v.ai_engine.set("로컬 LLM"); v.ai_engine_changed()


def wait(sec=20):
    end = time.time() + sec
    while v.ai_job and time.time() < end:
        v.update(); time.sleep(.02)
    v.update(); assert not v.ai_job


body = lambda w: w.body.get("1.0", "end").strip()
w = v.ask_window(); v.question_start(); assert "질문을 입력" in w.info.cget("text")
w.question.set("고양이는 하루에 몇 시간 자나요?"); replies[:] = ["14시간 잡니다 [1]"]; v.ask_button(); assert w.go.cget("text") == "중지"; wait()
assert body(w) == "14시간 잡니다 [1]" and w.go.cget("text") == "묻기" and w.list.get(0).startswith("● [1] 고양이 책") and not asks
w.list.selection_set(0); v.ask_go(); v.update(); assert v.current() == 1 and v.items[1]["url"] not in v.note.read  # 열지 않고 선택만
replies[:] = [lambda c: (time.sleep(.4), "늦은 답 [1]")[1]]; v.ask_button(); v.update(); v.ask_button(); wait(); assert "중지" in w.info.cget("text")
replies[:] = [lambda c: 1 / 0]; v.ask_button(); wait(); assert "division" in w.info.cget("text")
w.question.set("엔진오일 교체 시기"); w.scope.set("모든 책"); replies[:] = ["1만 km [1]"]; v.ask_button(); wait(); assert "자동차 책" in w.list.get(0)
v.ai_engine.set("Claude (클라우드)"); v.ai_engine_changed(); answer["v"] = False; k = len(asked); v.ask_button(); assert asks and len(asked) == k and not v.ai_job
answer["v"] = True; v.ask_button(); wait(); assert v.cloud_all and v.read_options()["cloud_all"]
k = len(asks); v.ask_button(); wait(); assert len(asks) == k
replies[:] = [lambda c: (time.sleep(.3), "답 [1]")[1]]; v.ask_button(); v.update(); w.destroy(); wait()  # 창을 닫아도 오류 없음
v.ai_engine.set("로컬 LLM"); v.ai_engine_changed()
w = v.book_window(); assert body(w).startswith("[책 전체]") and "5/6" in w.info.cget("text")
v.note.summaries.pop(U[5], None); v.note.save(); replies[:] = [GOOD]
answer["v"] = None; v.book_button(); assert not v.ai_job
answer["v"] = True; v.book_button(); wait(); assert U[5] in v.note.summaries and v.tree.set("5", "ai") == "✔" and "요약 5/6" in w.info.cget("text")
p = T / "책.txt"; viewer_brain.filedialog.asksaveasfilename = lambda **k: str(p); v.book_save(); assert "책 전체" in p.read_text(encoding="utf-8")
# 도중에 책을 바꿔도 원래 책에 저장된다
(A / "book_summary.json").unlink(); replies[:] = [lambda c: (time.sleep(.2), GOOD)[1]]; v.book_button(); v.load(B / "index.json"); wait()
assert brain.load_book(idx)["text"] and not (B / "book_summary.json").exists()
v.book_button(); assert "책이 바뀌었습니다" in w.info.cget("text")
w.destroy(); assert "index-viewer" in v.mcp_info().children["!text"].get("1.0", "end")
import backup, zipfile
assert any(n.endswith("book_summary.json") for n in zipfile.ZipFile(backup.manual(out)).namelist())
v.destroy()
print("ALL OK")
