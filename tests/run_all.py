"""전체 테스트 실행.

  python tests/run_all.py            Chrome과 실제 키 입력이 필요 없는 테스트
  python tests/run_all.py --screen   화면에 Chrome 창을 띄우고 F7/F8을 누르는 테스트까지
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCREEN = {"test_solo", "test_onetab", "test_side", "test_toggle", "test_nine", "test_local", "test_capture"}
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
bad = 0
for p in sorted(HERE.glob("test_*.py")):
    if p.stem in SCREEN and "--screen" not in sys.argv:
        print(f"{p.stem:14} 건너뜀 (--screen 필요)")
        continue
    r = subprocess.run([sys.executable, "-X", "utf8", str(p)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    print(f"{p.stem:14} {'통과' if r.returncode == 0 else '실패'}", flush=True)
    if r.returncode:
        bad += 1
        print("\n".join((r.stdout + r.stderr).splitlines()[-16:]))
sys.exit(bool(bad))
