import _env
import sys, json, tempfile, shutil

import viewer, index_import as ii
from pathlib import Path
opened = []
viewer.webbrowser.open = opened.append
def html(n, rel=True, name="새 책: 테스트"):
    pre = "" if rel else "https://wikidocs.net"
    toc = "".join(f'<a href="{pre}/{100+i}" class="list-group-item toc-item " data-id="{100+i}" data-parent-id="" data-depth="{i%2}"><span title="글 {i} &amp; 제목"><span>글</span></span></a>' for i in range(1,n+1))
    bad = '<a href="https://evil.test/1" class="toc-item" data-id="9"><span title="x"></span></a><a href="javascript:x" class="toc-item" data-id="8">y</a>'
    return f'<html><body><div class="list-group list-group-toc"><a class="list-group-item book-title" href="{pre}/book/777"><span><strong>{name}</strong></span></a>{toc}{bad}</div></body></html>'
with tempfile.TemporaryDirectory() as d:
    d = Path(d); out = d/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json"))
    (out/"viewer_option.json").unlink(missing_ok=True)
    f = d/"a.html"; f.write_text(html(6), encoding="utf-8")
    g = d/"b.html"; g.write_text(html(8, False, "이름 바뀜"), encoding="utf-8")
    A, B = ii.read_html(f), ii.read_html(g)
    assert len(A["items"])==6 and A["items"][0]["url"]=="https://wikidocs.net/101" and A["items"][0]["title"]=="글 1 & 제목"
    assert len(B["items"])==8 and B["bookUrl"].endswith("/book/777"); print("HTML 읽기 OK")
    (d/"c.html").write_text("<html>403</html>")
    try: ii.read_html(d/"c.html"); raise SystemExit("no error")
    except ValueError: print("목차 없는 파일 거부 OK")
    before = {p: p.read_bytes() for p in out.rglob("index.json")}
    p1,n1 = ii.save(A, 4, out); ids=[i["id"] for i in json.loads(p1.read_text(encoding="utf-8"))["items"]]
    assert n1==3 and ids==["104","105","106"]
    p2,n2 = ii.save(B, 7, out); ids=[i["id"] for i in json.loads(p2.read_text(encoding="utf-8"))["items"]]
    assert p1==p2 and n2==2 and ids==["104","105","106","107","108"]
    p3,n3 = ii.save(A, 1, out); ids=[i["id"] for i in json.loads(p3.read_text(encoding="utf-8"))["items"]]
    assert n3==3 and ids==[str(i) for i in range(101,109)]
    assert all(p.read_bytes()==b for p,b in before.items()); print("시작 글부터 추가/합치기/기존 책 보존 OK")
    v = viewer.Viewer(out); v.bell=lambda: None; v.update()
    combo, ok = v.ask_start(B); v.update(); combo.current(4); ok(); v.update()
    assert len(v.items)==8 and "새 책" not in v.book; print("대화상자 추가 OK")
    v.load(next(iter(before))); assert len(v.items)==66; u=[i["url"] for i in v.items]
    v.start_no.set("20"); v.go_start(); assert opened==[] and v.current()==19
    v.step(1); assert opened==[u[19]]; v.step(1); assert opened[-1]==u[20]; print("시작 번호 + 다음 글 OK")
    v.start_no.set("40"); v.go_start(); v.toggle_auto(); v.update()
    assert v.waiting and v.current()==39 and len(opened)==2; v.step(1); assert opened[-1]==u[39]; v.toggle_auto(); print("시작 번호 + 자동 시작(위키독스는 대기) OK")
    for bad in ("0","67","abc",""):
        v.start_no.set(bad); v.go_start(); assert v.current()==39
    v.destroy()
print("ALL OK")