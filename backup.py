"""읽기 기록(읽음, 메모, 별표, PDF 연결 등)을 zip으로 보관하고 되돌린다."""
import json
import re
import time
import zipfile
from datetime import date
from pathlib import Path

KEEP_AUTO = 30
MAX_BYTES = 20_000_000
NAME = re.compile(r"[^/\\:]+/[^/\\:]+/(reading|saved|index|book_summary)\.json")


def folder(output):
    return Path(output) / "backups"


def _files(output):
    return [p for n in ("reading", "saved", "index", "book_summary")
            for p in sorted(Path(output).glob(f"*/*/{n}.json"))]


def make(output, name):
    """백업 파일 경로. 보관할 기록이 없으면 None."""
    files = _files(output)
    if not any(p.name != "index.json" for p in files):
        return None
    folder(output).mkdir(parents=True, exist_ok=True)
    path = folder(output) / f"{name}.zip"
    tmp = path.with_suffix(".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(output).as_posix())
    tmp.replace(path)
    return path


def manual(output, label="manual"):
    name = f"{label}-{time.strftime('%Y%m%d-%H%M%S')}"
    k, unique = 1, name
    while (folder(output) / f"{unique}.zip").exists():  # 같은 초에 만들어도 덮어쓰지 않는다
        k, unique = k + 1, f"{name}-{k + 1}"
    return make(output, unique)


def daily(output):
    """하루 한 번 자동 백업. 오래된 자동 백업만 지운다."""
    name = f"auto-{date.today().isoformat()}"
    if (folder(output) / f"{name}.zip").exists():
        return None
    path = make(output, name)
    if path:
        for p in sorted(folder(output).glob("auto-*.zip"))[:-KEEP_AUTO]:
            p.unlink()
    return path


def restore(output, zip_path):
    """기록을 되돌린다. 먼저 현재 상태를 백업한다. → 되돌린 파일 수

    인덱스(index.json)는 지금 없을 때만 되살린다.
    """
    data = {}
    try:
        with zipfile.ZipFile(zip_path) as z:
            for i in z.infolist():
                if not NAME.fullmatch(i.filename) or ".." in i.filename.split("/"):
                    raise ValueError("뷰어가 만든 백업 파일이 아닙니다.")
                if i.file_size > MAX_BYTES:
                    raise ValueError("백업 안의 파일이 너무 큽니다.")
                raw = z.read(i)
                json.loads(raw.decode("utf-8"))
                data[i.filename] = raw
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("백업 파일이 깨졌습니다.")
    if not data:
        raise ValueError("백업이 비어 있습니다.")
    manual(output, "before-restore")
    n = 0
    for name, raw in data.items():
        path = Path(output) / name
        if path.name == "index.json" and path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(raw)
        tmp.replace(path)
        n += 1
    return n
