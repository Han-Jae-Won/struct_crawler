"""책별 읽기 기록: 읽음, 메모, PDF, 별표, 태그, 복습, 시간. 글 주소를 기준으로 저장한다."""
import json
import re
import time
import unicodedata
from datetime import date
from pathlib import Path


class Reading:
    def __init__(self, index_path, quiet=False):
        self.path = Path(index_path).with_name("reading.json")
        self.last, self.read, self.notes, self.files = None, set(), {}, {}
        self.read_at, self.reviews, self.tags, self.stars = {}, {}, {}, set()
        self.time, self.days, self.summaries = {}, {}, {}
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.last = d.get("last")
            self.read = {str(u) for u in d.get("read", [])}
            self.notes = {str(k): str(v) for k, v in d.get("notes", {}).items()}
            self.files = {str(k): str(v) for k, v in d.get("files", {}).items()}
            self.read_at = {str(k): str(v) for k, v in d.get("read_at", {}).items()}
            self.reviews = {str(k): int(v) for k, v in d.get("reviews", {}).items()}
            self.tags = {str(k): [str(t) for t in v] for k, v in d.get("tags", {}).items()}
            self.stars = {str(u) for u in d.get("stars", [])}
            self.time = {str(k): float(v) for k, v in d.get("time", {}).items()}
            self.days = {str(k): float(v) for k, v in d.get("days", {}).items()}
            self.summaries = {str(k): {str(a): str(b) for a, b in v.items()}
                              for k, v in d.get("summaries", {}).items()}
        except (ValueError, AttributeError, TypeError):
            if quiet:
                return  # 검색처럼 읽기만 할 때는 파일을 건드리지 않는다
            # 깨진 기록을 덮어써 메모를 잃지 않게 따로 남긴다
            self.path.replace(self.path.with_name(f"reading.bad-{int(time.time())}.json"))

    def save(self):
        tmp = self.path.with_suffix(".part")
        tmp.write_text(json.dumps({"last": self.last, "read": sorted(self.read),
                                   "notes": self.notes, "files": self.files,
                                   "read_at": self.read_at, "reviews": self.reviews,
                                   "tags": self.tags, "stars": sorted(self.stars),
                                   "summaries": self.summaries,
                                   "time": {k: round(v, 1) for k, v in self.time.items()},
                                   "days": {k: round(v, 1) for k, v in self.days.items()}},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def opened(self, url):
        self.last = url
        if url not in self.read:
            self.mark_read(url)
        self.save()

    def mark_read(self, url):
        self.read.add(url)
        self.read_at[url] = date.today().isoformat()

    def toggle_read(self, url):
        if url in self.read:
            self.read.discard(url)
            self.read_at.pop(url, None)
            self.reviews.pop(url, None)
        else:
            self.mark_read(url)
        self.save()

    def toggle_star(self, url):
        self.stars ^= {url}
        self.save()

    def set_tags(self, url, text):
        tags = list(dict.fromkeys(t for t in ("_".join(s.strip().lstrip("#").split())
                                              for s in text.split(",")) if t))
        if tags:
            self.tags[url] = tags
        else:
            self.tags.pop(url, None)
        self.save()

    def review(self, url):
        self.reviews[url] = self.reviews.get(url, 0) + 1
        self.save()

    def set_summary(self, url, value):
        self.summaries[url] = value
        self.save()

    def add_time(self, url, sec, day):
        self.time[url] = self.time.get(url, 0) + sec
        self.days[day] = self.days.get(day, 0) + sec

    def set_note(self, url, text):
        text = text.strip()
        if text == self.notes.get(url, ""):
            return False
        if text:
            self.notes[url] = text
        else:
            self.notes.pop(url, None)
        self.save()
        return True

    def pdf(self, url):
        """연결된 PDF 경로. 파일이 없거나 PDF가 아니면 None."""
        p = self.files.get(url)
        return Path(p) if p and p.lower().endswith(".pdf") and Path(p).is_file() else None


def _key(s):
    """파일 이름에 못 쓰는 문자와 띄어쓰기 차이를 무시하고 비교하기 위한 값."""
    s = unicodedata.normalize("NFKC", s).casefold()
    return re.sub(r"[\W_]+", "", s)


def match_pdfs(folder, items, book, linked=()):
    """폴더의 PDF를 제목이 정확히 맞는 글과 짝짓는다. → {url: 경로}

    Chrome은 '글 제목 - 책 제목.pdf'로 저장하므로 그 형태도 받는다.
    제목이 같은 글이 여럿이면 어느 글인지 알 수 없으므로 짝짓지 않는다.
    """
    names = {}
    for i in items:
        for k in {_key(i["title"]), _key(i["title"] + book)}:
            names.setdefault(k, []).append(i["url"])
    out = {}
    for p in sorted(Path(folder).iterdir()):
        if p.suffix.lower() != ".pdf" or not p.is_file():
            continue
        urls = []
        for stem in (p.stem, re.sub(r"\s*\(\d+\)$", "", p.stem)):  # '이름 (1).pdf'
            urls = names.get(_key(stem), [])
            if urls:
                break
        if len(urls) == 1 and urls[0] not in out and urls[0] not in linked:
            out[urls[0]] = str(p.resolve())
    return out


def diff(old, new):
    """(추가된 글, 빠진 글, [(이전 제목, 새 글)])"""
    o, n = {i["url"]: i for i in old}, {i["url"]: i for i in new}
    return ([i for i in new if i["url"] not in o],
            [i for i in old if i["url"] not in n],
            [(o[u]["title"], i) for u, i in n.items() if u in o and o[u]["title"] != i["title"]])
