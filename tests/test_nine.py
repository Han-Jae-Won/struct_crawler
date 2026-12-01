import _env
import sys, json, time, csv, io, tempfile, shutil

import viewer, reading, export, index_import
from pathlib import Path
opened=[]; viewer.webbrowser.open=opened.append; started=[]; viewer.os.startfile=started.append
viewer.Viewer.to_clipboard=lambda self,s: setattr(self,"clip",s)
with tempfile.TemporaryDirectory() as t:
    t=Path(t); out=t/"output"
    def mk(key,name,n,host="https://wikidocs.net"):
        d=out/"wikidocs"/f"{key}_{name}"; d.mkdir(parents=True)
        (d/"index.json").write_text(json.dumps({"book":name,"bookUrl":f"{host}/book/{key}","items":[{"id":str(key+i),"no":i,"depth":0,"title":f"{i:02d}. 글: {name}?","url":f"{host}/{key+i}"} for i in range(1,n+1)]}),encoding="utf-8"); return d/"index.json"
    a=mk(1000,"가책",20); time.sleep(.05); b=mk(2000,"나책",5)
    v=viewer.Viewer(out); v.bell=lambda:None; v.update()
    assert v.book=="나책"
    # 2 책 전환
    v.fill_books(); assert len(v.books)==2
    v.book_box.current([x[1] for x in v.books].index("가책")); v.on_book(); v.update(); assert v.book=="가책" and len(v.items)==20; print("2 책 전환 OK")
    # 5 읽음/진도
    v.select(4); v.open_selected(); v.update(); assert opened==[v.items[4]["url"]] and v.tree.set("4","read")=="✔" and "1/20, 5%" in v.info.cget("text")
    def click(n,col):
        x,y,w,h=v.tree.bbox(str(n),col); v.tree.event_generate("<Button-1>",x=x+10,y=y+5); v.tree.event_generate("<ButtonRelease-1>",x=x+10,y=y+5); v.update()
    click(6,"read"); assert "2/20" in v.info.cget("text") and len(opened)==1; v.toggle_read(); assert "1/20" in v.info.cget("text"); click(6,"done"); assert v.items[6]["url"] in v.done and len(opened)==1
    click(6,"memo"); click(6,"pdf"); assert len(opened)==1 and not started; print("5 읽음/진도, 칸별 클릭 OK")
    # 4 검색/필터
    v.query.set("05"); assert v.visible==[4]; v.query.set("글 1"); assert v.visible==[] or all("1" in v.items[n]["title"] for n in v.visible)
    v.query.set("없음없음"); v.update(); assert v.visible==[] and v.current() is None; v.step(1); v.step(-1); v.open_selected(); assert len(opened)==1
    v.query.set(""); v.filter.set("안 읽은 글"); v.update(); assert 4 not in v.visible and len(v.visible)==19
    v.select(3); v.step(1); assert opened[-1]==v.items[5]["url"]; v.step(-1); assert opened[-1]==v.items[3]["url"]
    v.start_no.set("5"); v.go_start(); assert v.current()==4 and len(v.visible)==20
    v.query.set("07"); v.load(b); v.load(a); v.update(); assert len(v.tree.get_children())==20; print("4 검색/필터, 숨긴 채 책 전환 OK")
    # 6 메모
    v.select(2); v.update(); v.memo.insert("1.0","첫 메모\n둘째 줄"); v.select(8); v.update(); assert v.note.notes[v.items[2]["url"]]=="첫 메모\n둘째 줄" and v.tree.set("2","memo")=="✔" and v.memo.get("1.0","end").strip()==""
    u8=v.items[8]["url"]; v.memo.insert("1.0","=책 바꾸기"); v.load(b); v.update(); assert u8 in json.loads(a.with_name("reading.json").read_text(encoding="utf-8"))["notes"] and not v.note.notes
    v.load(a); v.update(); v.copy_list(export.as_memo,"x"); assert "첫 메모 둘째 줄" in v.clip
    p=t/"m.csv"; viewer.filedialog.asksaveasfilename=lambda **k:str(p); v.save_list(export.as_memo); r=list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig")))); assert r[9][4]=="'=책 바꾸기" and r[3][4]=="첫 메모\n둘째 줄"
    v.save_list(export.as_both); assert "첫 메모" not in p.read_text(encoding="utf-8-sig"); v.filter.set("메모 있는 글"); assert v.visible==[2,8]; v.clear_filter(); print("6 메모/내보내기 OK")
    # 7 PDF
    pd=t/"pdf"; pd.mkdir(); 
    for nm in ("01. 글_ 가책_ - 가책.pdf","02. 글_ 가책_ (1).pdf","전혀 다른.pdf","03. 글_ 가책_.txt"): (pd/nm).write_bytes(b"%PDF")
    v.match_pdf_dir(pd); assert [v.tree.set(str(n),"pdf") for n in range(4)]==["✔","✔","",""] and v.items[0]["url"] in v.done
    n0=len(opened); click(0,"pdf"); assert len(started)==1 and len(opened)==n0
    v.select(1); v.unlink_pdf(); assert v.tree.set("1","pdf")=="" and (pd/"02. 글_ 가책_ (1).pdf").exists()
    v.note.files[v.items[2]["url"]]=str(t/"x.exe"); (t/"x.exe").write_bytes(b""); v.select(2); v.open_pdf(); assert len(started)==1
    dup=[{"title":"같음","url":"1"},{"title":"같음","url":"2"}]; (pd/"같음.pdf").write_bytes(b""); assert reading.match_pdfs(pd,dup,"x")=={}; print("7 PDF 연결 OK")
    # 8 비교
    def html(items,key=1000): return f'<div class="list-group-toc"><a class="book-title" href="/book/{key}">가책</a>'+"".join(f'<a class="toc-item" data-id="{i}" data-depth="0" href="/{i}"><span title="{s}"></span></a>' for i,s in items)+"</div>"
    f=t/"n.html"; f.write_text(html([(1001,"새 제목")]+[(1000+i,f"{i:02d}. 글: 가책?") for i in range(2,20)]+[(1999,"새 글")]),encoding="utf-8")
    txt,ok=v.compare(index_import.read_html(f)); assert "추가된 글 1개" in txt and "빠진 글 1개" in txt and "제목이 바뀐 글 1개" in txt
    v.update(); ok(); v.update(); assert len(v.items)==21 and v.items[0]["title"]=="새 제목" and v.note.notes and v.items[0]["url"] in v.done
    f.write_text(html([(5,"x")],77),encoding="utf-8"); assert v.compare(index_import.read_html(f)) is None and "다른 책" in v.notice.cget("text"); print("8 목차 비교 OK")
    # 3 이어 보기
    v.select(11); v.open_selected(); n0=len(opened); v.destroy()
    v=viewer.Viewer(out); v.bell=lambda:None; v.update(); assert v.book=="가책" and v.current()==11 and len(opened)==n0; v.step(1); assert opened[-1]==v.items[12]["url"]; print("3 이어 보기 OK")
    # 깨진 기록 보존
    v.load(b); a.with_name("reading.json").write_text("{broken",encoding="utf-8"); v.load(a); assert list(a.parent.glob("reading.bad-*")); print("깨진 기록 보존 OK")
    # 1 단축키 (실제 키 입력)
    import win32api
    v.hot_on.set(True); v.toggle_hotkey(); assert v.hot, v.notice.cget("text")
    v.select(3); n0=len(opened)
    def key(vk):
        win32api.keybd_event(vk,0,0,0); win32api.keybd_event(vk,0,2,0); e=time.time()+.6
        while time.time()<e: v.update(); time.sleep(.02)
    key(0x77); assert opened[n0:]==[v.items[4]["url"]]; key(0x76); assert opened[-1]==v.items[3]["url"]
    h2=viewer.desktop.Hotkeys(lambda d:None); assert h2.error
    v.select(3); v.toggle_auto(); v.update(); assert v.waiting and v.current()==4; n0=len(opened); key(0x77); assert opened[n0:]==[v.items[4]["url"]]; v.toggle_auto()
    w=viewer.tk.Toplevel(v); w.update(); w.grab_set(); n0=len(opened); key(0x77); assert len(opened)==n0; w.destroy()
    v.hot_on.set(False); v.toggle_hotkey(); h3=viewer.desktop.Hotkeys(lambda d:None); assert not h3.error; h3.stop(); print("1 F7/F8 OK")
    v.update(); print("필요 크기", v.winfo_reqwidth(), v.winfo_reqheight()); v.destroy()
print("ALL OK")