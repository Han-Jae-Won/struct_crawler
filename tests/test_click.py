import _env
import sys, shutil, tempfile

import viewer
from pathlib import Path
opened = []
viewer.webbrowser.open = opened.append
with tempfile.TemporaryDirectory() as d:
    out = Path(d) / "output"
    shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json"))
    (out/'viewer_option.json').unlink(missing_ok=True)
    v = viewer.Viewer(out); v.update()
    u = [i["url"] for i in v.items]
    def click(n, col, times=1):
        x, y, w, h = v.tree.bbox(str(n), col)
        for _ in range(times):
            v.tree.event_generate("<Button-1>", x=x+10, y=y+5)
            v.tree.event_generate("<ButtonRelease-1>", x=x+10, y=y+5)
        v.update()
    click(2, "title"); assert opened == [u[2]], opened
    click(4, "title", 2); assert opened == [u[2], u[4]], opened
    had = u[6] in v.done
    click(6, "done"); assert len(opened) == 2 and (u[6] in v.done) != had
    v.tree.event_generate("<Button-1>", x=50, y=5); v.update(); assert len(opened) == 2
    v.destroy()
print("ALL OK")