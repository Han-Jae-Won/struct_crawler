import _env
import sys, time, tempfile, shutil

import viewer
from pathlib import Path
opened = []
viewer.webbrowser.open = opened.append
viewer.MIN_SEC = 1
with tempfile.TemporaryDirectory() as d:
    out = Path(d)/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json"))
    (out/"viewer_option.json").unlink(missing_ok=True)
    v = viewer.Viewer(out); v.bell = lambda: None; v.update(); u=[i["url"] for i in v.items]
    v.sec.set("1"); v.toggle_auto(); v.update()
    assert v.attributes("-topmost")
    for n in range(3):
        assert v.waiting and v.current()==n and len(opened)==n
        v.step(1); assert opened[-1]==u[n]
        e=time.time()+1.4
        while time.time()<e: v.update(); time.sleep(.02)
    v.toggle_auto(); assert not v.attributes("-topmost")
    v.step(1); assert opened[-1]==u[4]
    v.destroy()
print("NEXT OK")