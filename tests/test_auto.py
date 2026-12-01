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
    v = viewer.Viewer(out); v.bell = lambda: None; v.update()
    def pump(s):
        e = time.time()+s
        while time.time()<e: v.update(); time.sleep(.02)
    assert v.sec.get()=="10" and not v.one.get(); print("기본 10초 OK")
    v.sec.set("1"); v.toggle_auto(); pump(2.6)
    assert opened==[] and v.waiting and v.current()==0; print("위키독스: 자동으로 열지 않고 대기 OK")
    v.open_selected(); assert len(opened)==1; pump(1.4)
    assert v.current()==1 and v.waiting and len(opened)==1; print("열면 주기 후 다음 글 안내 OK")
    v.toggle_auto(); pump(1.5); assert not v.running() and v.current()==1; print("중지 OK")
    opened.clear()
    for i,it in enumerate(v.items): it["url"]=f"https://example.test/{i}"
    v.select(62); v.toggle_auto(); pump(0.3)
    assert opened==["https://example.test/63"]; pump(3.4)
    assert [u[-2:] for u in opened]==["63","64","65"] and not v.running(); print("허용 사이트: 자동 열기와 끝에서 정지 OK")
    v.select(0); v.one.set(True); v.toggle_auto(); pump(0.5)
    assert not v.running() and len(opened)==4 and "127.0.0.1" in opened[-1]; print("탭 미연결 시 정지 OK")
    v.destroy(); v=viewer.Viewer(out); assert v.sec.get()=="1"; v.sec.set("abc"); assert v.read_sec_input()==10; v.destroy()
    print("주기 저장/잘못된 값 OK")
print("ALL OK")