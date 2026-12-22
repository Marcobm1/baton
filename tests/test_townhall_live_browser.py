"""TC-08: actual frontend with a deterministic event source, no network."""

from pathlib import Path

from test_chat_browser import chromium as chromium


def test_live_transcript_preserves_reader_and_batches_hidden_tab(chromium):
    browser, expect = chromium
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        page.set_content("""
          <div id="th-live-status"></div>
          <button id="th-unread" hidden></button>
          <div id="th-live-log" style="height:80px;overflow:auto;white-space:pre-wrap" data-events-url="/events"></div>
          <section id="th-transcript"></section>
          <script type="application/json" id="th-live-i18n">{"unread":"More","result":"Result"}</script>
        """)
        page.evaluate("""() => {
          // TL-07: the page opens it through BatonStream (static/stream.js), which listens.
          window.EventSource = class {
            constructor(){ window.source=this; this.on={}; }
            addEventListener(k,f){ (this.on[k] ||= []).push(f); }
            close(){}
          };
          window.hiddenTab=false;
          Object.defineProperty(document,"hidden",{get:()=>window.hiddenTab});
          let seq=0;
          window.emit=(type,payload)=>source.on.message.forEach(f=>f({type:"message",target:source,
            lastEventId:String(++seq),data:JSON.stringify({type,payload})}));
          window.turn=i=>{
            const p={phase:"open_floor",round_num:i,participant_id:"p",participant_name:"P",model:"m",
                     content:"<b>safe</b> "+i,ok:true};
            emit("turn_saved",p);
            emit("turn_completed",p);
          };
        }""")
        page.add_script_tag(path=str(Path(__file__).parents[1] / "baton/static/stream.js"))
        page.add_script_tag(path=str(Path(__file__).parents[1] / "baton/static/debate.js"))
        page.add_script_tag(path=str(Path(__file__).parents[1] / "baton/static/townhall.js"))
        page.evaluate("""() => {
          for(let i=1;i<=200;i++) turn(i);
          const box=document.getElementById("th-live-log");
          box.scrollTop=0;
          window.first=box.firstChild;
          const range=new Range();
          range.selectNodeContents(first);
          getSelection().removeAllRanges();
          getSelection().addRange(range);
          window.selected=getSelection().toString();
          turn(200);
          window.hiddenTab=true;
          for(let i=201;i<=300;i++) turn(i);
        }""")
        expect(page.locator(".th-turn")).to_have_count(200)
        page.evaluate('() => {window.hiddenTab=false;document.dispatchEvent(new Event("visibilitychange"))}')
        expect(page.locator(".th-turn")).to_have_count(300)
        expect(page.locator(".th-turn b")).to_have_count(0)
        expect(page.locator("#th-unread")).to_be_visible()
        assert page.evaluate("""() => {
          const box=document.getElementById("th-live-log");
          return box.scrollTop===0 && box.firstChild===first && selected.length>0 &&
                 getSelection().toString()===selected;
        }""")
        page.evaluate('() => emit("session_completed",{})')
        expect(page.locator("#th-unread")).to_have_text("Result")
        expect(page.locator(".th-turn")).to_have_count(300)
    finally:
        page.close()


def test_status_recovers_after_offline_without_refreshing_hidden_tabs(chromium):
    browser, expect = chromium
    page = browser.new_page()
    try:
        page.set_content("""
          <script type="application/json" id="th-families-data">[]</script>
          <script type="application/json" id="th-picker-i18n">
            {"statuses":{"completed":"Done"},"status_error":"Offline","status_updated":"Updated"}
          </script>
          <div data-th-session="abc"><span class="th-pill is-running">Running</span></div>
          <p id="th-list-sync" hidden></p>
        """)
        page.evaluate("""() => {
          window.calls=[];
          window.fetch=async url=>{
            calls.push(url);
            if(calls.length===1) throw Error("offline");
            return {ok:true,json:async()=>({statuses:{abc:"completed"}})};
          };
          window.setTimeout=(fn,ms)=>{if(ms===10000)window.refresh=fn;};
          window.hiddenTab=false;
          Object.defineProperty(document,"hidden",{get:()=>window.hiddenTab});
        }""")
        page.add_script_tag(path=str(Path(__file__).parents[1] / "baton/static/townhall.js"))
        page.evaluate("() => refresh()")
        expect(page.locator("#th-list-sync")).to_have_text("Offline")
        expect(page.locator(".th-pill")).to_have_text("Running")
        page.evaluate("() => {window.hiddenTab=true;return refresh()}")
        assert page.evaluate("calls") == ["/api/townhall/status?ids=abc"]
        page.evaluate('() => {window.hiddenTab=false;document.dispatchEvent(new Event("visibilitychange"))}')
        expect(page.locator(".th-pill.is-completed")).to_have_text("Done")
        expect(page.locator("#th-list-sync")).to_contain_text("Updated")
        assert page.evaluate("calls.length") == 2
    finally:
        page.close()
