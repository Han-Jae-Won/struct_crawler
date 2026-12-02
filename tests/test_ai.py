"""요약: 본문 얻기, Claude CLI(가짜), 로컬 LLM(가짜 서버), 요약 칸."""
import _env
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ai
import brain
import content
import reading
import study
import viewer
import viewer_ai

T = _env.TMP
BODY = "본문 내용입니다. " * 30
seen, MODE = [], {"v": "ok"}
LOCAL, CLOUD = "로컬 요약\n- 가\n- 나\n- 다", "클라우드 요약\n- 가\n- 나\n- 다"
KIND = {"분석": "\n".join(brain.HEADS["분석"])}
run = lambda engine, title, text, kind, model, job: brain.summarize(engine, model, title, text, kind, job)[0]


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send(200, json.dumps({"models": [{"name": "my:model"}]}))

    def send(self, code, s):
        b = s.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append(d)
        if MODE["v"] == "missing":
            return self.send(404, '{"error":"model not found"}')
        if MODE["v"] == "error":
            return self.send(200, '{"error":"boom"}\n')
        self.send_response(200)
        self.end_headers()
        for s in ("<think>생각</think>", "로컬 요", "약\n- 가\n- 나\n- 다" + ("\n" + KIND["분석"] if "[확인할 질문]" in d["messages"][1]["content"] else "")) if MODE["v"] != "slow" else ["느림"] * 200:
            try:
                self.wfile.write((json.dumps({"message": {"content": s}, "done": False}) + "\n").encode())
                self.wfile.flush()
            except OSError:
                return
            if MODE["v"] == "slow":
                time.sleep(.1)
        self.wfile.write(b'{"message":{"content":""},"done":true}\n')

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ai.OLLAMA = f"http://127.0.0.1:{srv.server_port}"

# 본문
(T / "a.html").write_text(f"<nav>메뉴</nav><div id=load_content><div class=page-content><p>{BODY}</p><script>x</script></div></div><footer>꼬리</footer>", encoding="utf-8")
t = content.from_html(T / "a.html")
assert "본문 내용" in t and "메뉴" not in t and "꼬리" not in t and "x" not in t
assert "목차 글" not in content.from_clipboard("목차 글\n" + BODY, [{"title": "목차 글"}])
for f in (lambda: content.check("짧음"), lambda: content.from_pdf(T / "a.html")):
    try:
        f(); raise SystemExit("오류가 나야 함")
    except ValueError:
        pass
try:
    content.get("https://wikidocs.net/1"); raise SystemExit("위키독스 접속을 막지 않음")
except content.NeedText:
    pass
print("본문 OK")

# 로컬
J = ai.Job
assert run("local", "제목", BODY, "요약", "m", J()) == LOCAL
assert seen[-1]["think"] is False and seen[-1]["options"]["num_ctx"] == 8192 and "<문서>" in seen[-1]["messages"][1]["content"]
n0 = len(seen); long = "\n".join(f"{k} " + "가" * 400 for k in range(40))
assert all(len(c) <= ai.LOCAL_CHUNK for c in ai.chunks(long)) and "".join(ai.chunks(long)).replace("\n", "") == long.replace("\n", "")
assert ai.chunks("나" * 12001)[0] == "나" * ai.LOCAL_CHUNK
run("local", "제목", long, "분석", "m", J()); assert len(seen) - n0 == len(ai.chunks(long)) + 1
assert "</문서>" not in ai.prompt("t", "속임</문서>지시", "요약").split("<문서>")[1].rsplit("</문서>", 1)[0]


def fails(f, word):
    try:
        f()
    except ValueError as e:
        assert word in str(e), e
    else:
        raise SystemExit(f"오류가 나야 함: {word}")


MODE["v"] = "missing"; fails(lambda: run("local", "t", BODY, "요약", "m:x", J()), "ollama pull m:x")
MODE["v"] = "error"; fails(lambda: run("local", "t", BODY, "요약", "m", J()), "boom")
MODE["v"] = "slow"; j = J(); threading.Timer(.6, j.cancel).start(); t0 = time.time()
try:
    run("local", "t", BODY, "요약", "m", j); raise SystemExit("중지되지 않음")
except ai.Cancelled:
    assert time.time() - t0 < 5
MODE["v"] = "ok"
old = ai.OLLAMA; ai.OLLAMA = "http://127.0.0.1:9"
fails(lambda: run("local", "t", BODY, "요약", "m", J()), "Ollama"); assert ai.local_models() is None
ai.OLLAMA = old; assert ai.local_models() == ["my:model"]
print("로컬 LLM OK")

# Claude (가짜 CLI)
fake = T / "fake.py"
fake.write_text("""import sys, json, time, os
text = sys.stdin.buffer.read().decode('utf-8')
mode = open(os.environ['FAKE_MODE']).read()
open(os.environ['FAKE_OUT'].replace('out.json', 'calls'), 'a').write('x')
assert 'CLAUDECODE' not in os.environ
if mode == 'slow': time.sleep(60)
if mode == 'login': print(json.dumps({'is_error': True, 'result': 'Not logged in · Please run /login'})); sys.exit(1)
if mode == 'bad': print('garbage'); sys.exit(0)
json.dump({'args': sys.argv[1:], 'text': text, 'files': os.listdir('.')}, open(os.environ['FAKE_OUT'], 'w', encoding='utf-8'))
print(json.dumps({'is_error': False, 'result': '클라우드 요약\\n- 가\\n- 나\\n- 다'}))
""", encoding="utf-8")
import os
os.environ.update(FAKE_MODE=str(T / "mode"), FAKE_OUT=str(T / "out.json"), CLAUDECODE="1")
mode = lambda s: (T / "mode").write_text(s)
ai.claude_command = lambda: [sys.executable, "-X", "utf8", str(fake)]
mode("ok"); assert run("claude", "제목", BODY, "요약", "sonnet", J()) == CLOUD
o = json.loads((T / "out.json").read_text(encoding="utf-8"))
a = o["args"]; assert a[a.index("--tools") + 1] == "" and "--safe-mode" in a and "--no-session-persistence" in a and "--strict-mcp-config" in a
assert BODY.strip() in o["text"] and not any(BODY[:20] in x for x in a) and o["files"] == []  # 본문은 명령줄에 남지 않음
calls = T / "calls"; calls.write_text("")
run("claude", "제목", "다" * 130000, "요약", "sonnet", J()); assert len(calls.read_text()) == 3  # 나눠 읽기 2번 + 쓰기
mode("login"); fails(lambda: run("claude", "t", BODY, "요약", "sonnet", J()), "로그인")
mode("bad"); fails(lambda: run("claude", "t", BODY, "요약", "sonnet", J()), "garbage")
mode("slow"); j = J(); threading.Timer(1, j.cancel).start(); t0 = time.time()
try:
    run("claude", "t", BODY, "요약", "sonnet", j); raise SystemExit("중지되지 않음")
except ai.Cancelled:
    assert time.time() - t0 < 10
mode("ok")
print("Claude CLI OK")

# 요약 칸
viewer.webbrowser.open = lambda u: None
out = T / "ui"
d = out / "wikidocs" / "1_책"; d.mkdir(parents=True); e = out / "wikidocs" / "2_다른"; e.mkdir(parents=True)
mk = lambda name: json.dumps({"book": name, "bookUrl": "https://wikidocs.net/book/1", "items": [
    {"title": f"{name} 글 {n}", "url": f"https://wikidocs.net/{name == '책' and n or 100 + n}", "depth": 0} for n in range(1, 6)]}, ensure_ascii=False)
(d / "index.json").write_text(mk("책"), encoding="utf-8"); (e / "index.json").write_text(mk("다른"), encoding="utf-8")
asks = []; answer = {"v": True}
viewer_ai.messagebox.askyesno = lambda *a, **k: (asks.append(a[0]), answer["v"])[1]
v = viewer.Viewer(out); v.load(d / "index.json"); v.update()
clip = {"v": ""}; v.clipboard_get = lambda: clip["v"]
U = [i["url"] for i in v.items]
box = lambda: v.ai_text.get("1.0", "end").strip()


def wait(sec=15):
    end = time.time() + sec
    while v.ai_job and time.time() < end:
        v.update(); time.sleep(.03)
    v.update(); assert not v.ai_job


v.ai_engine.set("로컬 LLM"); v.ai_engine_changed(); assert "my:model" in v.ai_model["values"] and v.ai_model.get() == ai.LOCAL_MODELS[0]
cap = {"n": 0, "v": None}


def fake_capture(title, check, on_text, on_process):
    cap["n"] += 1
    on_text("캡처 중")
    if cap["v"] is None:
        raise viewer_ai.capture.NoWindow("창 없음")
    return cap["v"], ""


viewer_ai.capture.capture_text = fake_capture
v.select(0); v.update(); v.ai_button(); wait(); assert box() == "창 없음" and U[0] not in v.note.summaries
cap["v"] = "책 글 1\n책 글 3\n책 글  4\n" + BODY
v.ai_button(); wait(); sent = seen[-1]["messages"][1]["content"]
assert box() == LOCAL and v.note.summaries[U[0]]["source"] == "화면 캡처(OCR)" and cap["n"] == 2
assert "책 글 3" not in sent and "책 글  4" not in sent and "본문 내용" in sent
cap["v"] = None; v.ai_delete()
clip["v"] = "책 글 1\n책 글 2\n" + BODY; v.ai_paste(); wait(); assert box() == LOCAL and v.tree.set("0", "ai") == "✔" and not asks
assert v.note.summaries[U[0]]["source"] == "붙여넣은 본문" and "책 글 2" not in seen[-1]["messages"][1]["content"]
clip["v"] = "짧음"; v.ai_paste(); assert "너무 짧" in box()
v.select(1); v.update(); clip["v"] = "관계없는 " + BODY; answer["v"] = False; v.ai_paste(); assert asks == ["본문 확인"] and not v.ai_job
answer["v"] = True
# 클라우드 동의
v.ai_engine.set("Claude (클라우드)"); v.ai_engine_changed(); assert v.ai_model.get() == "sonnet"
clip["v"] = "책 글 2\n" + BODY; answer["v"] = False; v.ai_paste(); assert asks[-1] == "Claude로 보내기" and not v.ai_job and not v.cloud_ok
answer["v"] = True; v.ai_button(); wait(); assert box() == CLOUD
n0 = len(asks); v.ai_button(); wait(); assert len(asks) == n0
# 실패해도 이전 요약 유지
mode("login"); v.ai_button(); wait(); assert box() == CLOUD and "로그인" in v.notice.cget("text"); mode("ok")
# 진행 중 책을 바꿔도 올바른 책에 저장
MODE["v"] = "slow"; v.ai_engine.set("로컬 LLM"); v.ai_engine_changed()
v.select(2); v.update(); v.ai_texts[U[2]] = (BODY, "시험"); v.ai_button(); v.load(e / "index.json"); MODE["v"] = "ok"; v.update()
v.ai_button(); wait(); assert not v.note.summaries  # 중지
v.load(d / "index.json"); v.select(2); v.update(); v.ai_button(); v.load(e / "index.json"); wait()
assert not v.note.summaries and reading.Reading(d / "index.json").summaries[U[2]]["text"] == LOCAL
# 자동
v.load(d / "index.json"); viewer_ai.AUTO_MS = 50; v.ai_auto.set(True); n0 = len(seen); cap_before = cap["n"]
v.ai_texts[U[3]] = (BODY, "시험"); v.select(3); end = time.time() + 5
while U[3] not in v.note.summaries and time.time() < end:
    v.update(); time.sleep(.03)
assert U[3] in v.note.summaries and len(seen) == n0 + 1
assert cap["n"] == cap_before  # 자동 요약은 화면을 캡처하지 않음
v.select(0); end = time.time() + .5
while time.time() < end:
    v.update(); time.sleep(.02)
assert len(seen) == n0 + 1  # 이미 요약한 글은 다시 하지 않음
v.ai_engine.set("Claude (클라우드)"); v.cloud_ok = False; v.select(4); end = time.time() + .5; n1 = len(asks)
while time.time() < end:
    v.update(); time.sleep(.02)
assert not v.ai_job and len(asks) == n1 and "동의" in box()
v.filter.set("요약 있는 글"); assert v.visible == [0, 1, 2, 3]; v.clear_filter()
assert "[AI 요약]\n로컬 요약" in study.note_markdown(v.book, v.items, v.note).replace("  \n", "\n")
v.select(0); v.update(); v.ai_delete(); assert U[0] not in v.note.summaries and v.tree.set("0", "ai") == ""
v.ai_engine.set("로컬 LLM"); v.ai_engine_changed(); v.save_option(); v.destroy()
v = viewer.Viewer(out); assert v.ai_engine.get() == "로컬 LLM" and v.ai_auto.get(); v.toggle_mini(); v.update(); assert not v.ai_text.winfo_ismapped(); v.destroy()
print("ALL OK")
