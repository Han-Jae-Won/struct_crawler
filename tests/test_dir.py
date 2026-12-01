import _env
import sys, json, tempfile, shutil

import viewer
from pathlib import Path
viewer.webbrowser.open = lambda u: (_ for _ in ()).throw(AssertionError("opened"))
with tempfile.TemporaryDirectory() as t:
    root=Path(t); out=root/"output"
    src=next(viewer.OUTPUT.glob("wikidocs/22343_*"))
    shutil.copytree(src, out/"wikidocs"/src.name)
    book=out/"wikidocs"/src.name
    v=viewer.Viewer(root/"none"); v.update(); assert v.items==[]
    for f in (book, out/"wikidocs", out, root):
        v.items=[]; v.load_dir(f); v.update(); assert len(v.items)==66, f
    print("책 폴더/사이트 폴더/output/그 상위 OK")
    (out/"junk").mkdir(); (out/"junk"/"index.json").write_text('["x"]'); (out/"junk"/"sub").mkdir(); (out/"junk"/"sub"/"index.json").write_text("{broken")
    v.items=[]; v.load_dir(out); assert len(v.items)==66; print("다른 index.json 무시 OK")
    b2=out/"site.test"/"b2"; b2.mkdir(parents=True)
    (b2/"index.json").write_text(json.dumps({"book":"둘째","items":[{"title":"a","url":"https://site.test/1"}]}),encoding="utf-8")
    lst, ok = v.load_dir(out); v.update(); assert lst.size()==2
    i=[k for k in range(2) if "둘째" in lst.get(k)][0]; lst.selection_clear(0,"end"); lst.selection_set(i); ok(); v.update()
    assert len(v.items)==1 and v.book=="둘째"; print("여러 권이면 선택 OK")
    e=root/"empty"; e.mkdir(); v.load_dir(e); assert "찾지 못" in v.notice.cget("text") and len(v.items)==1
    v.load(out/"junk"/"index.json"); assert "실패" in v.info.cget("text") and len(v.items)==1; print("빈 폴더/잘못된 파일 OK")
    v.update(); print("필요 폭", v.winfo_reqwidth()); v.destroy()
print("ALL OK")