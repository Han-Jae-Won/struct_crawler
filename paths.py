"""기준 폴더와 공통 함수. 실행 파일(exe)로 묶였을 때는 exe가 있는 폴더를 쓴다."""
import re
import sys
from pathlib import Path

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def safe_name(s, limit=80):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s)
    return re.sub(r"\s+", " ", s).strip()[:limit].rstrip(" .") or "untitled"
