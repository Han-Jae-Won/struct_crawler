"""LangChain·LangGraph 흐름: 글 요약, 내 자료에 질문, 책 전체 정리.

모델은 로컬 LLM(Ollama)이나 Claude CLI를 그대로 쓰고, 자료 찾기는 로컬 MCP 서버를 거친다.
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, TypedDict

# 글 내용이 LangSmith로 전송되지 않게 추적을 끈다. langchain을 불러오기 전에 해야 한다.
for _k in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_k] = "false"

# langchain은 transformers(torch)가 있으면 토큰을 세려고 불러온다. 쓰지 않고 10초 넘게 걸려 막는다.
_block = "transformers" not in sys.modules
if _block:
    sys.modules["transformers"] = None

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402

if _block:
    del sys.modules["transformers"]

import ai  # noqa: E402
import study  # noqa: E402

TRIES = {"local": 2, "claude": 1}       # 검사에서 걸렸을 때 다시 쓰는 횟수
HEADS = {"분석": ("[주장과 근거]", "[빠진 점과 한계]", "[적용할 점]", "[확인할 질문]"),
         "요약 + 분석": ("[요약]", "[주장과 근거]", "[빠진 점과 한계]", "[적용할 점]")}
CHAPTER = ("한 장에 속한 글들의 요약입니다. 장 전체의 흐름이 보이게 합쳐서 정리하세요. 첫 줄에는 이 장의 결론을 "
           "한 문장으로 쓰고, 다음 줄부터 '- '로 시작하는 줄 3~7개로 핵심을 쓰세요.")
BOOK = ("책의 장별 정리입니다. 책 전체를 정리하세요. 첫 줄에는 이 책의 결론을 한 문장으로 쓰고, 다음 줄부터 "
        "'- '로 시작하는 줄 4~7개로 장들이 어떻게 이어지는지와 핵심을 쓰세요.")
ASK = ("<자료>만 근거로 질문에 한국어로 답하세요. 근거가 된 자료의 번호를 문장 끝에 [1]처럼 쓰세요. "
       "자료에 답이 없으면 다른 말 없이 '자료에서 찾지 못했습니다.'라고만 쓰세요.")
NOT_FOUND = "자료에서 찾지 못했습니다."


def _list(low, high):
    return {"type": "array", "items": {"type": "string"}, "minItems": low, "maxItems": high}


def schema(kind):
    """작은 로컬 모델은 말로 한 형식 지시를 잘 지키지 않아 출력 틀을 강제한다."""
    if kind in HEADS:
        props = {h.strip("[]"): _list(3, 7) if h == "[요약]" else _list(1, 5) for h in HEADS[kind]}
    else:
        props = {"결론": {"type": "string"}, "핵심": _list(3, 7)}
    return {"type": "object", "properties": props, "required": list(props)}


def render(text):
    """틀에 맞춘 JSON을 읽기 좋은 글로 바꾼다. JSON이 아니면 그대로."""
    try:
        d = json.loads(text)
        out = []
        for k, v in d.items():
            if isinstance(v, str):
                out.append(" ".join(v.split()))
                continue
            if k != "핵심":
                out += [""] * bool(out) + [f"[{k}]"]
            out += ["- " + re.sub(r"^[-*•]\s*", "", " ".join(x.split())) for x in v]
        return "\n".join(out)
    except (ValueError, AttributeError, TypeError):
        return text


class Model(BaseChatModel):
    """Claude CLI나 Ollama를 LangChain 모델로 쓴다. 중지와 진행 표시는 기존 방식 그대로다."""
    engine: str
    llm: str
    job: Any = None
    on_text: Any = None
    limit: int = 1200
    form: Any = None

    @property
    def _llm_type(self):
        return "index-viewer"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        system = "\n".join(m.content for m in messages if m.type == "system")
        content = "\n\n".join(m.content for m in messages if m.type != "system")
        text = ai.chat(self.engine, self.llm, content, self.job, self.on_text or (lambda s: None),
                       system, self.limit, schema=self.form)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


def chain(engine, model, job, on_text=None, limit=1200, form=None):
    # 글에 중괄호가 있어도 되도록 내용은 값으로만 넣는다
    prompt = ChatPromptTemplate.from_messages([("system", "{system}"), ("human", "{content}")])
    llm = Model(engine=engine, llm=model, job=job, on_text=on_text, limit=limit, form=form)
    run = prompt | llm | StrOutputParser()
    return lambda content: run.invoke({"system": ai.SYSTEM, "content": content})


# ---------- 답 다듬기와 검사 ----------
def tidy(text):
    """모델이 지시와 다르게 쓴 마크다운을 고친다."""
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"\1", text)
    out = []
    for s in text.strip().splitlines():
        s = s.rstrip()
        m = re.match(r"#{1,6}\s+(.*?)\s*#*$", s)
        if m:
            s = m[1] if m[1].startswith("[") else f"[{m[1]}]"
        out.append(re.sub(r"^(\s*)[*•·]\s+", r"\1- ", s))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def made_up_numbers(draft, source):
    body = re.sub(r"(?m)^\s*(?:-\s*)?\d+[.)]\s", "", draft)
    body = re.sub(r"\[[\d,\s]+\]", "", body)  # 출처 번호
    return sorted(n for n in numbers(body) - numbers(source) if len(n) > 1 and n not in source.replace(",", ""))


def copied(draft, source, size=70):
    """원문을 그대로 길게 옮긴 곳이 있는지."""
    a, b = " ".join(draft.split()), " ".join(source.split())
    return any(a[i:i + size] in b for i in range(0, max(0, len(a) - size) + 1, 5)) if len(a) >= size else False


def problems(kind, draft, source, given=None):
    """요약에서 고칠 점. source는 전체 원문, given은 모델에 실제로 준 글."""
    out = []
    if kind in HEADS:
        lost = [h for h in HEADS[kind] if h not in draft]
        if lost:
            out.append("빠진 소제목: " + " ".join(lost))
    else:
        n = sum(s.lstrip().startswith("- ") for s in draft.splitlines())
        if not 3 <= n <= 9:
            out.append(f"'- ' 줄이 {n}개 (3~7개여야 함)")
    bad = made_up_numbers(draft, source + (given or ""))
    if bad:
        out.append("원문에 없는 숫자: " + " ".join(bad[:5]))
    letters = re.findall(r"[^\W\d_]", draft)
    if letters and sum("가" <= c <= "힣" for c in letters) < len(letters) * .3:
        out.append("한국어가 아님")
    if copied(draft, source):
        out.append("원문을 길게 옮김")
    return out


# ---------- 글 요약 ----------
class Sum(TypedDict, total=False):
    parts: list
    notes: list
    given: str
    draft: str
    bad: list
    best: tuple
    tries: int


def summarize(engine, model, title, text, kind, job, on_text=lambda s: None):
    """나눠 읽기 → 쓰기 → 검사 → (문제가 있으면) 다시 쓰기. → (요약, 남은 문제)"""
    size = ai.CLAUDE_CHUNK if engine == "claude" else ai.LOCAL_CHUNK
    read = chain(engine, model, job, limit=500)
    form = schema(kind) if engine == "local" else None
    write = chain(engine, model, job, (lambda s: on_text(f"쓰는 중... ({len(s)}자)")) if form else on_text, 1500, form)

    def split(s):
        return {"parts": ai.chunks(text, size), "notes": [], "tries": 0}

    def read_part(s):
        job.check()
        k = len(s["notes"])
        on_text(f"긴 글이라 나눠서 읽는 중... {k + 1}/{len(s['parts'])}")
        note = read("다음 부분의 핵심만 5개 이하의 '- ' 줄로 정리하세요. 중요한 숫자는 그대로 쓰세요.\n\n"
                    + ai.quote(s["parts"][k]))
        return {"notes": s["notes"] + [note]}

    def join(s):
        joined = "\n".join(s["notes"])
        parts = ai.chunks(joined, size)
        if len(parts) > 1 and len(joined) >= sum(map(len, s["parts"])) * .9:
            parts = parts[:1]  # 더 줄지 않으면 끝없이 돌지 않게 한다
        return {"parts": parts, "notes": []}

    def write_draft(s):
        job.check()
        given = s["parts"][0] if s["parts"] else ""
        ask = ai.prompt(title, given, kind)
        if s.get("bad"):
            ask += (f"\n\n앞서 쓴 초안에 문제가 있습니다: {'; '.join(s['bad'])}\n"
                    f"문제를 고쳐 처음부터 다시 쓰세요. 결과만 쓰세요.\n{ai.quote(s['draft'], '초안')}")
            on_text("형식과 숫자를 고쳐 다시 쓰는 중...")
        if form:
            ask += "\n\n결과는 JSON으로만 쓰세요."
        return {"draft": tidy(render(write(ask))), "given": given}

    def check(s):
        bad = problems(kind, s["draft"], text, s["given"])
        best = s.get("best")
        if best is None or len(bad) < len(best[1]):
            best = (s["draft"], bad)
        return {"bad": bad, "best": best, "tries": s["tries"] + 1}

    g = StateGraph(Sum)
    for name, f in (("split", split), ("read", read_part), ("join", join), ("write", write_draft), ("check", check)):
        g.add_node(name, f)
    g.add_edge(START, "split")
    more = lambda s: "read" if len(s["parts"]) > 1 else "write"  # noqa: E731
    g.add_conditional_edges("split", more, ["read", "write"])
    g.add_conditional_edges("read", lambda s: "read" if len(s["notes"]) < len(s["parts"]) else "join",
                            ["read", "join"])
    g.add_conditional_edges("join", more, ["read", "write"])
    g.add_edge("write", "check")
    g.add_conditional_edges("check", lambda s: "write" if s["bad"] and s["tries"] <= TRIES[engine] else END,
                            ["write", END])
    end = g.compile().invoke({}, {"recursion_limit": 60 + 4 * len(ai.chunks(text, size))})
    job.check()
    return end["best"]


# ---------- 내 자료에 질문 ----------
class Ask(TypedDict, total=False):
    query: str
    hits: list
    unread: int
    tries: int
    draft: str
    bad: list


def ask(engine, model, question, book, library, job, on_text=lambda s: None):
    """찾기(MCP) → 답 쓰기 → 출처 검사. 못 찾으면 검색어를 한 번 바꿔 본다."""
    import mcp_server
    app = mcp_server.build(library, job.check, on_text, budget=600)
    small, write = chain(engine, model, job, limit=80), chain(engine, model, job, on_text)

    def search(s):
        job.check()
        on_text("자료에서 찾는 중...")
        r = mcp_server.call(app, "search", {"query": s["query"], "book": book, "limit": 6})
        job.check()
        return {"hits": r["hits"], "unread": r["unread_pdfs"], "tries": s.get("tries", 0) + 1}

    def rewrite(s):
        on_text("다른 낱말로 다시 찾는 중...")
        q = small("다음 질문의 답을 찾을 검색어를 4개 이하의 낱말로, 띄어쓰기로 구분해 한 줄만 쓰세요. "
                  "비슷한 말로 바꿔도 됩니다.\n\n" + ai.quote(question, "자료"))
        return {"query": " ".join(q.split())[:100]}

    def facts(s):
        return "\n\n".join(f"[{k}] {h['title']} ({h['kind']})\n{h['text']}" for k, h in enumerate(s["hits"], 1))

    def answer(s):
        job.check()
        on_text("답을 쓰는 중...")
        ask_ = f"{ASK}\n\n질문: {question}\n\n{ai.quote(facts(s), '자료')}"
        if s.get("bad"):
            ask_ += f"\n\n앞서 쓴 답의 문제: {'; '.join(s['bad'])}. 고쳐서 답만 다시 쓰세요."
        return {"draft": tidy(write(ask_)), "tries": s["tries"] + (10 if s.get("bad") else 0)}

    def check(s):
        if NOT_FOUND in s["draft"] and len(s["draft"]) < 60:
            return {"bad": [], "draft": NOT_FOUND}
        bad, used = [], cited(s["draft"])
        if not used:
            bad.append("출처 번호가 없음")
        if any(not 1 <= n <= len(s["hits"]) for n in used):
            bad.append("없는 출처 번호")
        made = made_up_numbers(s["draft"], facts(s) + question)
        if made:
            bad.append("자료에 없는 숫자: " + " ".join(made[:5]))
        return {"bad": bad}

    g = StateGraph(Ask)
    for name, f in (("search", search), ("rewrite", rewrite), ("answer", answer), ("check", check),
                    ("none", lambda s: {"draft": NOT_FOUND, "bad": []})):
        g.add_node(name, f)
    g.add_edge(START, "search")
    g.add_conditional_edges("search", lambda s: "answer" if s["hits"] else "rewrite" if s["tries"] < 2 else "none",
                            ["answer", "rewrite", "none"])
    g.add_edge("rewrite", "search")
    g.add_edge("answer", "check")
    g.add_conditional_edges("check", lambda s: "answer" if s["bad"] and s["tries"] < 10 else END, ["answer", END])
    g.add_edge("none", END)
    end = g.compile().invoke({"query": question})
    job.check()
    found = end["draft"] != NOT_FOUND
    used = cited(end["draft"])
    sources = [{**h, "ref": k, "used": k in used} for k, h in enumerate(end["hits"], 1)] if found else []
    return {"answer": end["draft"], "sources": sources, "check": ", ".join(end["bad"]), "unread": end["unread"]}


def cited(text):
    return {int(n) for m in re.findall(r"\[([\d,\s]+)\]", text) for n in re.findall(r"\d+", m)}


# ---------- 책 전체 정리 ----------
class Book(TypedDict, total=False):
    todo: list
    groups: list
    done: list
    text: str
    bad: list


def book_file(path):
    return Path(path).with_name("book_summary.json")


def load_book(path):
    try:
        d = json.loads(book_file(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def chapter_groups(items, size=10):
    """[(장 제목, 글 번호들)]. 장 구분이 없는 책은 10편씩 묶는다."""
    if not items:
        return []
    top, out = min(i["depth"] for i in items), []
    for n, it in enumerate(items):
        if it["depth"] == top or not out:
            out.append((it["title"], []))
        out[-1][1].append(n)
    if len(out) > 1 and all(len(g) == 1 for _, g in out):
        return [(f"{k + 1}~{min(k + size, len(items))}번 글", list(range(k, min(k + size, len(items)))))
                for k in range(0, len(items), size)]
    return out


def summarize_book(engine, model, path, book, items, note, job, on_text=lambda s: None,
                   pdfs=(), text_of=None, on_article=lambda it, v: None):
    """(PDF 글 요약) → 장별 정리 → 책 정리. 끝난 장은 저장해 두어 멈춰도 이어서 한다."""
    have = {u: v.get("text", "") for u, v in note.summaries.items() if v.get("text")}
    saved = load_book(path)
    kept = saved.get("chapters") if isinstance(saved.get("chapters"), dict) else {}

    def key(title, text):
        return hashlib.sha1(json.dumps([engine, model, CHAPTER, title, text]).encode()).hexdigest()

    def store(**k):
        saved.update(k)
        p = book_file(path)
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)

    def article(s):
        job.check()
        n = s["todo"][0]
        it, at = items[n], f"글 요약 {len(pdfs) - len(s['todo']) + 1}/{len(pdfs)}: {items[n]['title']}"
        on_text(at)
        bad = []
        try:
            text = text_of(it)
        except (OSError, ValueError) as e:
            text, bad = "", [f"{n + 1}. {it['title']}: {e}"]
        if text:
            result, check = summarize(engine, model, it["title"], text, "요약", job, lambda t: on_text(at))
            have[it["url"]] = result
            on_article(it, {"text": result, "kind": "요약", "model": model, "source": "연결한 PDF",
                            "at": time.strftime("%Y-%m-%d %H:%M"), "check": ", ".join(check)})
        elif not bad:
            bad = [f"{n + 1}. {it['title']}: 본문 없음"]
        return {"todo": s["todo"][1:], "bad": s["bad"] + bad}

    def plan(s):
        groups = []
        for title, ns in chapter_groups(items):
            rows = [(items[n]["title"], have[items[n]["url"]]) for n in ns if items[n]["url"] in have]
            if rows:
                groups.append((title, rows))
        if not groups:
            raise ValueError("정리할 요약이 없습니다. 먼저 글을 요약하거나 PDF를 저장하세요.")
        return {"groups": groups, "done": []}

    def chapter(s):
        job.check()
        k = len(s["done"])
        title, rows = s["groups"][k]
        at = f"장 정리 {k + 1}/{len(s['groups'])}: {title}"
        on_text(at)
        text = "\n\n".join(f"■ {t}\n{x}" for t, x in rows)
        h = key(title, text)
        bad = []
        if len(rows) == 1:
            result = rows[0][1]  # 글이 하나면 그 요약을 그대로 쓴다
        elif h in kept:
            result = kept[h]
        else:
            result, bad = summarize(engine, model, title, text, CHAPTER, job, lambda t: on_text(at))
            kept[h] = result
            store(chapters=kept)
        return {"done": s["done"] + [(title, result, h)], "bad": s["bad"] + [f"{title}: {b}" for b in bad]}

    def whole(s):
        on_text("책 전체를 정리하는 중...")
        bad = []
        if len(s["done"]) == 1:
            head = ""  # 장이 하나면 그 정리가 곧 책 정리다
        else:
            text = "\n\n".join(f"■ {t}\n{x}" for t, x, _ in s["done"])
            head, bad = summarize(engine, model, book, text, BOOK, job, lambda t: on_text("책 전체를 정리하는 중..."))
        parts = ([f"[책 전체]\n{head}"] if head else []) + [f"[{t}]\n{x}" for t, x, _ in s["done"]]
        return {"text": "\n\n".join(parts), "bad": s["bad"] + [f"책 전체: {b}" for b in bad]}

    g = StateGraph(Book)
    for name, f in (("article", article), ("plan", plan), ("chapter", chapter), ("whole", whole)):
        g.add_node(name, f)
    g.add_conditional_edges(START, lambda s: "article" if s["todo"] else "plan", ["article", "plan"])
    g.add_conditional_edges("article", lambda s: "article" if s["todo"] else "plan", ["article", "plan"])
    g.add_edge("plan", "chapter")
    g.add_conditional_edges("chapter", lambda s: "chapter" if len(s["done"]) < len(s["groups"]) else "whole",
                            ["chapter", "whole"])
    g.add_edge("whole", END)
    end = g.compile().invoke({"todo": list(pdfs), "bad": []}, {"recursion_limit": 2 * len(items) + 50})
    job.check()
    live = {h for _, _, h in end["done"]}
    used = sum(len(r) for _, r in end["groups"])
    result = {"text": end["text"], "model": model, "at": time.strftime("%Y-%m-%d %H:%M"),
              "used": used, "total": len(items), "check": end["bad"]}
    store(chapters={h: t for h, t in kept.items() if h in live}, **result)
    return result
