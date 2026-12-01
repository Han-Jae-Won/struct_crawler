"""여러 PDF를 한 파일로 합친다. 글 제목을 책갈피로 넣는다."""
from pathlib import Path

from pypdf import PdfReader, PdfWriter


def merge(parts, target, check=lambda: None, on_step=lambda n, total: None):
    """parts: [(제목, 경로)] 순서대로 합친다. → (합친 수, 쪽수, [(제목, 못 합친 이유)])"""
    target = Path(target)
    if any(Path(p).resolve() == target.resolve() for _, p in parts):
        raise ValueError("합칠 파일과 같은 이름으로는 저장할 수 없습니다.")
    out, done, bad = PdfWriter(), 0, []
    for n, (title, path) in enumerate(parts, 1):
        check()
        on_step(n, len(parts))
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("암호가 걸린 PDF")
            pages = list(reader.pages)
            if not pages:
                raise ValueError("쪽이 없는 PDF")
        except Exception as e:
            bad.append((title, str(e)[:80] or type(e).__name__))
            continue
        first = len(out.pages)
        for page in pages:
            out.add_page(page)
        out.add_outline_item(title, first)
        done += 1
    if not done:
        raise ValueError("합칠 수 있는 PDF가 없습니다.")
    check()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    try:
        with open(tmp, "wb") as f:
            out.write(f)
        check()
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return done, len(out.pages), bad
