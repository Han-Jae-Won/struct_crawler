"""저장한 자료 찾기: 책 목록, 글 본문(PDF), 요약, 메모. 읽기만 하고 인터넷에 접속하지 않는다."""
import hashlib
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

import ai
from reading import Reading

PIECE = 900          # 검색 단위 글자 수
MIN_MATCH = 0.3      # 질문 낱말(드문 낱말일수록 무겁게) 중 이만큼은 들어 있어야 찾은 것으로 본다
STOP = set("무엇 뭐야 뭔가 뭐지 어떻게 어떤 왜 알려 알려줘 알려주세요 설명 설명해줘 설명해 해줘 해주세요 하는 "
           "하는법 있는 있어 있나 인가 인가요 대해 대한 대해서 그리고 이것 저것 the a an is are of to in and what how "
           "why 글 내용 정리 정리해줘".split())
TAIL = re.compile(r"(으로부터|에서부터|이라는|이란|에서는|에게서|으로는|에서|에게|으로|까지|부터|처럼|보다|이나|라는|란|"
                  r"은|는|이|가|을|를|의|에|로|와|과|도|만)$")


def read_index(path):
    """index.json을 읽어 (책 이름, 항목들)을 돌려준다. 인덱스가 아니면 예외."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = [{"title": str(i["title"]), "url": str(i["url"]),
              "depth": int(i.get("depth", 0))} for i in data["items"]]
    if not all(i["url"].startswith(("http://", "https://")) for i in items):
        raise ValueError("웹 주소가 아닌 항목이 있습니다.")
    return str(data.get("book", "")), items


def find_indexes(folder):
    """폴더와 그 아래 3단계까지의 인덱스를 찾아 [(경로, 책 이름, 글 수)]를 돌려준다."""
    out = []
    for pattern in ("index.json", "*/index.json", "*/*/index.json", "*/*/*/index.json"):
        for p in sorted(Path(folder).glob(pattern)):
            try:
                book, items = read_index(p)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue  # 다른 프로그램의 index.json
            if items:
                out.append((p, book or p.parent.name, len(items)))
    return out


def words(text):
    """검색용 낱말. 한국어는 조사를 떼고 두 글자씩 나눠 띄어쓰기와 활용 차이를 견딘다."""
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9+#.\-]*|[가-힣]+", text.casefold()):
        if w in STOP:
            continue
        if "가" <= w[0] <= "힣":
            short = TAIL.sub("", w)
            w = short if len(short) >= 2 else w
            if w not in STOP and len(w) >= 2:
                out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            out.append(w.rstrip(".-"))
    return out


class Library:
    def __init__(self, output, extra=()):
        self.output, self.extra = Path(output), [Path(p) for p in extra]
        self.cache = self.output / "text_cache"

    # ---------- 책 ----------
    def books(self):
        """[(이름표, 책 이름, 글 수, 경로)]. 이름표는 책 폴더의 상대 경로."""
        out = {}
        for p, book, n in find_indexes(self.output):
            out[p.resolve()] = (p.parent.relative_to(self.output).as_posix(), book, n, p)
        for p in self.extra:  # 기록 폴더 밖에서 불러온 책
            try:
                book, items = read_index(p)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            out.setdefault(p.resolve(), (p.parent.name, book or p.parent.name, len(items), p))
        return list(out.values())

    def find(self, name):
        """이름표나 책 이름으로 책 하나를 고른다. 목록에 있는 책만 고를 수 있다."""
        all_, key = self.books(), name.strip().casefold()
        for test in (lambda b: key in (b[0].casefold(), b[1].casefold()),
                     lambda b: key and (key in b[0].casefold() or key in b[1].casefold())):
            hit = [b for b in all_ if test(b)]
            if len(hit) == 1:
                return hit[0]
            if hit:
                raise ValueError("책이 여러 권입니다. id로 고르세요: " + ", ".join(b[0] for b in hit))
        raise ValueError("그런 책이 없습니다. 있는 책: " + ", ".join(b[0] for b in all_))

    def open(self, name):
        b = self.find(name)
        return b, read_index(b[3])[1], Reading(b[3], quiet=True)

    # ---------- 본문 ----------
    def pdf_text(self, pdf, only_cache=False, check=lambda: None, on_text=lambda s: None):
        """PDF의 글자. 한 번 읽은 것은 기억한다. 못 읽으면 빈 글, 아직 안 읽었으면 None."""
        s = Path(pdf).stat()
        key = [str(pdf), s.st_size, s.st_mtime_ns]
        p = self.cache / (hashlib.sha1(str(pdf).casefold().encode()).hexdigest() + ".json")
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d["key"] == key:
                return d["text"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if only_cache:
            return None
        import content
        try:
            text = content.from_pdf(pdf, check, on_text)
        except content.NoText:
            text = ""  # 글자가 없는 PDF. 시간 초과 같은 일시적인 실패는 기억하지 않는다.
        self.cache.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps({"key": key, "text": text}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        return text

    def pieces(self, books, budget=30, check=lambda: None, on_step=lambda s: None):
        """([(책, 글 번호, 제목, 종류, 글)], 아직 못 읽은 PDF 수)"""
        out, left, end = [], 0, time.monotonic() + budget
        for b in books:
            try:
                items, note = read_index(b[3])[1], Reading(b[3], quiet=True)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            for n, it in enumerate(items):
                check()
                u, parts = it["url"], [("제목", it["title"])]
                parts.append(("메모", note.notes.get(u, "")))
                parts.append(("요약", note.summaries.get(u, {}).get("text", "")))
                pdf = note.pdf(u)
                if pdf:
                    try:
                        late = time.monotonic() > end
                        if not late and self.pdf_text(pdf, True) is None:
                            on_step(f"PDF 읽는 중: {it['title']}")
                        text = self.pdf_text(pdf, late, check)
                    except (OSError, ValueError):
                        text = None  # 다음에 다시 읽는다
                    left += text is None
                    parts.append(("본문", text or ""))
                for kind, text in parts:
                    for c in ai.chunks(text, PIECE):
                        out.append((b, n, it["title"], kind, c))
        return out, left

    # ---------- 검색 ----------
    def search(self, query, book="", limit=6, budget=30, check=lambda: None, on_step=lambda s: None):
        """BM25로 찾는다. → (찾은 것, 아직 못 읽은 PDF 수)"""
        books = [self.find(book)] if book else self.books()
        pieces, left = self.pieces(books, budget, check, on_step)
        want = set(words(query))
        docs = [Counter(words(p[2] + " " + p[4] if p[3] != "제목" else p[4])) for p in pieces]
        if not want or not docs:
            return [], left
        size = [sum(d.values()) for d in docs]
        mean = sum(size) / len(size) or 1
        idf = {}
        for w in want:
            df = sum(w in d for d in docs)
            idf[w] = math.log(1 + (len(docs) - df + .5) / (df + .5))
        total, scored = sum(idf.values()), []
        for k, d in enumerate(docs):
            hit = [w for w in want if w in d]
            if sum(idf[w] for w in hit) < total * MIN_MATCH:
                continue
            s = sum(idf[w] * d[w] * 2.2 / (d[w] + 1.2 * (.25 + .75 * size[k] / mean)) for w in hit)
            scored.append((s, k))
        scored.sort(key=lambda v: (-v[0], v[1]))
        out, per = [], Counter()
        # 제목만 맞은 것은 다른 내용이 있을 때 뺀다
        rich = any(pieces[k][3] != "제목" for _, k in scored)
        for s, k in scored:
            b, n, title, kind, text = pieces[k]
            if (rich and kind == "제목") or per[b[0], n] >= 3:  # 한 글이 결과를 다 차지하지 않게 한다
                continue
            per[b[0], n] += 1
            out.append({"book": b[1], "book_id": b[0], "number": n + 1, "title": title,
                        "kind": kind, "text": text, "score": round(s, 2)})
            if len(out) >= limit:
                break
        return out, left
