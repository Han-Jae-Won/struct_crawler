"""학습 계산: 오늘 분량, 복습, 장별 진도, 통계, 전체 검색, 공부 노트."""
import re
import zipfile
from datetime import date, timedelta
from xml.sax.saxutils import escape

from reading import Reading

REVIEW_DAYS = (1, 7, 30)


def today_plan(items, note, goal, today=None):
    """(오늘 읽은 수, 오늘 남은 수, 예상 완료일 또는 None)"""
    today = today or date.today()
    urls = {i["url"] for i in items}
    done = sum(u in urls and d == today.isoformat() for u, d in note.read_at.items())
    unread = len(urls - note.read)
    left = min(max(0, goal - done), unread)
    if goal <= 0 or not unread:
        return done, left, None
    rest = unread - left
    return done, left, today + timedelta(days=-(-rest // goal))


def review_due(note, url, today=None):
    """복습할 차례인지. 읽은 날부터 1일, 7일, 30일."""
    stage = note.reviews.get(url, 0)
    if url not in note.read or url not in note.read_at or stage >= len(REVIEW_DAYS):
        return False
    try:
        start = date.fromisoformat(note.read_at[url])
    except ValueError:
        return False
    return (today or date.today()) >= start + timedelta(days=REVIEW_DAYS[stage])


def chapters(items):
    """{장 번호: 그 장에 속한 글 번호들}. 더 깊은 글이 바로 뒤에 오면 장이다."""
    out, stack = {}, []
    for n, it in enumerate(items):
        while stack and items[stack[-1]]["depth"] >= it["depth"]:
            stack.pop()
        for c in stack:
            out.setdefault(c, []).append(n)
        stack.append(n)
    return out


def hms(sec):
    m = int(sec) // 60
    return f"{m // 60}시간 {m % 60}분" if m >= 60 else f"{m}분 {int(sec) % 60}초"


def stats(book, items, note, today=None):
    today = today or date.today()
    urls = {i["url"]: i["title"] for i in items}
    used = sorted(((s, urls[u]) for u, s in note.time.items() if u in urls), reverse=True)
    out = [book, "", f"이 책에서 머문 시간: {hms(sum(s for s, _ in used))}", "", "최근 7일"]
    for k in range(7):
        d = today - timedelta(days=k)
        n = sum(v == d.isoformat() and u in urls for u, v in note.read_at.items())
        out.append(f"  {d.isoformat()}   {hms(note.days.get(d.isoformat(), 0)):>10}   {n}편")
    out += ["", "오래 머문 글"] + [f"  {hms(s):>10}   {t}" for s, t in used[:10]]
    return "\n".join(out)


def search_all(books, query):
    """모든 책의 제목, 메모, 태그에서 찾는다. → [(경로, 글 번호, 책, 제목, 찾은 곳)]"""
    words = query.casefold().split()
    out = []
    if not words:
        return out
    for path, book, items in books:
        note = Reading(path, quiet=True)
        for n, it in enumerate(items):
            tags = " ".join("#" + t for t in note.tags.get(it["url"], []))
            for where, text in (("제목", it["title"]), ("메모", note.notes.get(it["url"], "")),
                                ("요약", note.summaries.get(it["url"], {}).get("text", "")),
                                ("태그", tags)):
                if all(w in text.casefold() for w in words):
                    out.append((path, n, book, it["title"], where))
                    break
    return out


# ---------- 공부 노트 ----------
def note_rows(items, note):
    """메모, 별표, 태그가 있는 글과 그 글이 속한 장만 목차 순서로 고른다."""
    picked = {n for n, i in enumerate(items)
              if i["url"] in note.notes or i["url"] in note.stars or i["url"] in note.summaries or note.tags.get(i["url"])}
    for c, kids in chapters(items).items():
        if picked.intersection(kids):
            picked.add(c)
    return [items[n] for n in sorted(picked)]


def _parts(it, note):
    u = it["url"]
    head = ("★ " if u in note.stars else "") + " ".join(it["title"].split())
    memo, s = note.notes.get(u, ""), note.summaries.get(u, {}).get("text", "")
    if s:
        memo = (memo + "\n\n" if memo else "") + f"[AI 요약]\n{s}"
    return head, " ".join("#" + t for t in note.tags.get(u, [])), memo


def note_markdown(book, items, note):
    out = [f"# {book} 공부 노트", ""]
    for it in note_rows(items, note):
        head, tags, memo = _parts(it, note)
        out += [f"{'#' * min(6, it['depth'] + 2)} {head}", "", f"<{it['url']}>", ""]
        if tags:
            out += [f"`{tags}`", ""]
        if memo:
            out += ["  \n".join(memo.splitlines()), ""]
    return "\n".join(out)


def _p(text, size=22, bold=False, color=None):
    text = escape(re.sub(r"[^\t\n\x20-퟿-�\U00010000-\U0010ffff]", "", text))
    run = "<w:br/>".join(f'<w:t xml:space="preserve">{s}</w:t>' for s in text.split("\n"))
    style = ('<w:rFonts w:ascii="Malgun Gothic" w:hAnsi="Malgun Gothic" w:eastAsia="Malgun Gothic"/>'
             + ("<w:b/>" if bold else "") + (f'<w:color w:val="{color}"/>' if color else "")
             + f'<w:sz w:val="{size}"/>')
    return f"<w:p><w:r><w:rPr>{style}</w:rPr>{run}</w:r></w:p>"


def save_summaries(path, book, rows, note):
    """요약을 docx, md, txt로 저장한다."""
    ext = str(path).lower().rsplit(".", 1)[-1]
    title = f"{book} 요약" if len(rows) > 1 else rows[0]["title"]
    made = []
    for it in rows:
        s = note.summaries[it["url"]]
        info = " · ".join(x for x in (s.get("kind"), s.get("model"), s.get("source"), s.get("at"),
                                       s.get("check") and f"확인 필요: {s['check']}") if x)
        made.append((" ".join(it["title"].split()), it["url"], info, s.get("text", "")))
    if ext == "docx":
        body = [_p(title, 36, True)]
        for head, url, info, text in made:
            if len(made) > 1:
                body.append(_p(head, 28, True))
            body += [_p(url, 18, color="666666"), _p(f"AI 요약 ({info})", 18, color="666666"), _p(text)]
        _write_docx(path, body)
        return
    if ext == "md":
        out = [f"# {title}", ""]
        for head, url, info, text in made:
            out += ([f"## {head}", ""] if len(made) > 1 else []) + [f"<{url}>", "", f"*AI 요약 ({info})*", "", text, ""]
    else:
        out = [title, "=" * 40, ""]
        for head, url, info, text in made:
            out += ([head] if len(made) > 1 else []) + [url, f"AI 요약 ({info})", "", text, "", "-" * 40, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def save_text(path, title, info, text):
    """제목이 있는 글 하나를 docx, md, txt로 저장한다. [소제목] 줄은 굵게 쓴다."""
    ext = str(path).lower().rsplit(".", 1)[-1]
    if ext == "docx":
        body = [_p(title, 36, True), _p(info, 18, color="666666")]
        for s in text.split("\n"):
            head = s.startswith("[") and s.rstrip().endswith("]")
            body.append(_p(s, 26 if head else 22, head))
        _write_docx(path, body)
        return
    if ext == "md":
        rows = [f"## {s.strip()[1:-1]}" if s.startswith("[") and s.rstrip().endswith("]") else s
                for s in text.split("\n")]
        out = [f"# {title}", "", f"*{info}*", "", *rows, ""]
    else:
        out = [title, "=" * 40, info, "", text, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def save_docx(path, book, items, note):
    body = [_p(f"{book} 공부 노트", 36, True)]
    for it in note_rows(items, note):
        head, tags, memo = _parts(it, note)
        body.append(_p(head, max(22, 30 - 4 * it["depth"]), True))
        body.append(_p(it["url"], 18, color="666666"))
        if tags:
            body.append(_p(tags, 20, color="2E74B5"))
        if memo:
            body.append(_p(memo))
    _write_docx(path, body)


def _write_docx(path, body):
    xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    ns = "http://schemas.openxmlformats.org"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'{xml}<Types xmlns="{ns}/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", f'{xml}<Relationships xmlns="{ns}/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'{xml}<w:document xmlns:w="{ns}/wordprocessingml/2006/main">'
                   f'<w:body>{"".join(body)}</w:body></w:document>')
