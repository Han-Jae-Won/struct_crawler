import _env
import sys, time, tempfile, shutil

import viewer
from pathlib import Path
opened = []
viewer.webbrowser.open = opened.append
with tempfile.TemporaryDirectory() as d:
    out = Path(d)/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json"))
    (out/"viewer_option.json").unlink(missing_ok=True)
    v = viewer.Viewer(out); v.bell = lambda: None; v.update()
    def pump(s):
        e = time.time()+s
        while time.time()<e: v.update(); time.sleep(.02)
    v.change_sec(1); assert v.sec.get()=="11"; v.change_sec(-1); v.change_sec(-1); assert v.sec.get()=="9"
    assert not v.running()
    for _ in range(9): v.change_sec(-1)
    assert v.sec.get()=="5"; v.sec.set("99999"); v.apply_sec(); assert v.sec.get()=="3600"
    v.sec.set("5"); v.apply_sec(); viewer.MIN_SEC = 1
    for i,it in enumerate(v.items): it["url"]=f"https://example.test/{i}"
    v.toggle_auto(); pump(1.2); assert len(opened)==1
    for _ in range(3): v.change_sec(-1)
    pump(0.4); assert len(opened)==1; pump(0.7); assert len(opened)==2; print("감소 즉시 반영 OK")
    for _ in range(2): v.change_sec(1)
    pump(2.6); assert len(opened)==2; pump(1.8); assert len(opened)==3; print("증가 즉시 반영 OK")
    v.toggle_auto(); n=len(opened); v.change_sec(-1); v.change_sec(-1); pump(2.5); assert len(opened)==n; print("중지 중에는 시작 안 함 OK")
    s=v.sec.get(); v.destroy(); v=viewer.Viewer(out); assert v.sec.get()==s; v.destroy()
print("ALL OK")