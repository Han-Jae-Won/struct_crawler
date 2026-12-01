"""인덱스 목록을 텍스트나 파일로 뽑는다."""
import csv
import io
from pathlib import Path


def as_text(items):
    return "\n".join("    " * i["depth"] + i["title"] for i in items)


def as_urls(items):
    return "\n".join(i["url"] for i in items)


def as_both(items):
    """엑셀에 붙여넣으면 두 칸으로 나뉘도록 탭으로 구분한다."""
    return "\n".join(f"{' '.join(i['title'].split())}\t{i['url']}" for i in items)


def as_memo(items):
    return "\n".join(f"{' '.join(i['title'].split())}\t{i['url']}\t{' '.join(i.get('memo', '').split())}"
                     for i in items)


def as_markdown(items):
    def esc(s):
        for c in "\\[]":
            s = s.replace(c, "\\" + c)
        return " ".join(s.split())
    out = []
    for i in items:
        pad = "    " * i["depth"]
        out.append(f"{pad}- [{esc(i['title'])}](<{i['url']}>)")
        out += [f"{pad}    > {line}" for line in i.get("memo", "").splitlines()]
    return "\n".join(out)


def as_csv(items):
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["번호", "단계", "제목", "URL", "메모"])
    for n, i in enumerate(items, 1):
        # 엑셀이 제목이나 메모를 수식으로 실행하지 않게 한다
        title, memo = ("'" + s if s.startswith(("=", "+", "-", "@")) else s
                       for s in (i["title"], i.get("memo", "")))
        w.writerow([n, i["depth"], title, i["url"], memo])
    return f.getvalue()


def save(items, path, text_only=None):
    """확장자에 맞춰 저장한다. .txt는 text_only(as_text/as_urls/as_both)로 만든다."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".csv":
        path.write_text(as_csv(items), encoding="utf-8-sig", newline="")
    else:
        make = as_markdown if ext == ".md" else (text_only or as_both)
        path.write_text(make(items) + "\n", encoding="utf-8")
