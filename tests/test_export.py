import _env
import sys, csv, io, tempfile, shutil

import viewer, export
from pathlib import Path
opened=[]; viewer.webbrowser.open=opened.append
viewer.Viewer.to_clipboard = lambda self, s: setattr(self, "clip", s)  # 사용자의 클립보드를 건드리지 않는다
with tempfile.TemporaryDirectory() as t:
    out=Path(t)/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json")); (out/"viewer_option.json").unlink(missing_ok=True)
    v=viewer.Viewer(out); v.update(); N=len(v.items)
    v.copy_list(export.as_text,"x"); shown=[v.tree.set(i,"title") for i in v.tree.get_children()]
    assert v.clip.split("\n")==shown and len(shown)==66; print("화면 텍스트와 일치 OK")
    v.copy_list(export.as_urls,"x"); assert v.clip.split("\n")==[i["url"] for i in v.items]
    v.copy_list(export.as_both,"x"); rows=[l.split("\t") for l in v.clip.split("\n")]
    assert all(len(r)==2 for r in rows) and [r[1] for r in rows]==[i["url"] for i in v.items]; print("URL, 텍스트+URL OK")
    v.select(3); v.copy_one("url"); assert v.clip==v.items[3]["url"]; v.copy_one("title"); assert v.clip==v.items[3]["title"]
    v.popup.tk_popup=lambda x,y: None
    x,y,w,h=v.tree.bbox("5","title"); v.tree.event_generate("<Button-3>",x=x+10,y=y+5); v.update()
    assert v.current()==5 and opened==[]; print("오른쪽 클릭: 선택만, 열지 않음 OK")
    for ext in ("txt","csv","md"):
        p=Path(t)/f"a.{ext}"; viewer.filedialog.asksaveasfilename=lambda p=p,**k: str(p); v.save_list(export.as_both); assert p.exists(), ext
    r=list(csv.reader(io.StringIO((Path(t)/"a.csv").read_text(encoding="utf-8-sig")))); assert len(r)==67 and r[1][3]==v.items[0]["url"]
    assert (Path(t)/"a.csv").read_bytes()[:3]==b"\xef\xbb\xbf" and b"\r\r" not in (Path(t)/"a.csv").read_bytes()
    q=Path(t)/"u.txt"; viewer.filedialog.asksaveasfilename=lambda **k: str(q); v.save_list(export.as_urls); assert q.read_text(encoding="utf-8").split()==[i["url"] for i in v.items]
    viewer.filedialog.asksaveasfilename=lambda **k: ""; v.save_list(export.as_text)
    viewer.filedialog.asksaveasfilename=lambda **k: str(Path(t)/"no"/"x.txt"); v.save_list(export.as_text); assert "실패" in v.notice.cget("text"); print("파일 저장/취소/실패 OK")
    assert "'=1+1" in export.as_csv([{"depth":0,"title":"=1+1","url":"https://a"}])
    v.items=[]; v.clip=None; v.copy_list(export.as_text,"x"); v.save_list(export.as_text); assert v.clip is None
    v.update(); print("필요 폭", v.winfo_reqwidth()); v.destroy()
print("ALL OK")