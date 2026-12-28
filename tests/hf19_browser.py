"""HF-19 exercises local media, review and delivery with synthetic devices and files."""

import base64
import os
from pathlib import Path

import pytest

from hf13_browser import _attach, _options, _paste, offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf18_browser import button, enter, workspace  # noqa: F401
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _save(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-media-{name}.png", animations="disabled")


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900))
                                     for theme in ("light", "dark")], indirect=True)
def test_viewer_commands_paste_review_and_cancel(offline):  # noqa: F811
    page, expect = offline
    field = composer(page)
    field.press_sequentially("/re")
    expect(page.get_by_role("option", name="/review Review changes")).to_be_visible()
    field.press("Enter")
    expect_draft(field, "/review ")
    _paste(field, "Read this\u200b first")
    expect(page.get_by_role("dialog")).to_contain_text("Hidden characters removed")
    expect(page.get_by_role("dialog")).to_contain_text("Read this first")
    _save(page, "review")
    page.keyboard.press("Escape")
    expect_draft(field, "/review ")
    _paste(field, "x" * 8001)
    button(page, "Attach as text file").click()
    expect_draft(field, "/review ")
    _attach(page)
    button(page, "Preview local-notes.txt").click()
    expect(page.locator(".attachment-viewer pre")).to_have_text("private attachment")
    _save(page, "preview")
    page.keyboard.press("ArrowLeft")
    expect(page.get_by_role("dialog")).to_contain_text("pasted.txt")
    page.keyboard.press("Escape")
    button(page, "Add to sample chat in this tab").click()
    button(page.locator("article"), "Preview local-notes.txt").click()
    expect(page.locator(".attachment-viewer pre")).to_have_text("private attachment")
    page.keyboard.press("Escape")
    _paste(field, "API_KEY=" + "synthetic" * 3)
    expect(page.get_by_role("alert")).to_contain_text("Possible secret blocked")
    expect_draft(field, "")
    assert not page.evaluate("JSON.stringify(localStorage).includes('synthetic')")


def test_device_denial_and_local_only_dictation(offline):  # noqa: F811
    page, expect = offline
    field = composer(page)
    fill_draft(field, "Keep ")
    page.evaluate("""() => {
      Object.defineProperty(navigator,'mediaDevices',{value:{getDisplayMedia:async()=>{
          throw new DOMException('Denied','NotAllowedError');
      }}});
      window.SpeechRecognition=class {
        processLocally=false;
        static async available(opts){return opts.processLocally?'available':'unsupported'}
        start(){
          if(!this.processLocally)throw Error('remote');
          if(!window.allowDictation) this.onerror({error:'not-allowed'});
          else this.onresult({results:[Object.assign([{transcript:'this draft'}],{isFinal:true})]});
        }
        abort(){}
      };
    }""")
    _options(page)
    button(page, "Take screenshot").click()
    expect(page.get_by_role("alert")).to_contain_text("Permission denied")
    button(page, "Dictate on device").click()
    expect(page.get_by_role("alert")).to_contain_text("Permission denied")
    expect_draft(field, "Keep ")
    page.evaluate("window.allowDictation=true")
    button(page, "Dictate on device").click()
    expect_draft(field, "Keep this draft")
    expect(page.locator("article")).to_have_count(0)


def test_one_shot_share_requires_review_and_never_takes_another_thread(workspace):  # noqa: F811
    page, expect, base, _, _, posts = workspace
    page.add_init_script("""Object.defineProperty(navigator,'serviceWorker',{value:{controller:{
      postMessage(data,ports) {
        if(data.type!=='huo-shared')throw Error('invalid request');
        ports[0].postMessage({title:'Arrivals',text:'Times',url:'',files:[new File(['File content'],'hours.txt')]});
      }
    }}})""")
    page.goto(base+"?shared=1#chat/pilot-a")
    expect(page.get_by_role("dialog")).to_contain_text("Shared from another app")
    assert not posts
    expect_draft(composer(page), "")
    button(page, "Insert into draft").click()
    expect_draft(composer(page), "Arrivals\n\nTimes")
    expect(button(page, "Preview hours.txt")).to_be_visible()
    page.evaluate("location.hash='#chat/pilot-b'")
    expect(button(page, "Preview hours.txt")).to_have_count(0)
    expect_draft(composer(page), "")
    assert not posts
    assert "shared=" not in page.url


def test_read_answer_and_share_only_explicit_text(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("""() => {
      window.said=[];window.sent=[];
      Object.defineProperty(window,'speechSynthesis',{value:{
        getVoices:()=>[{lang:'en-US',localService:false},{lang:'es',localService:true}],
        speak:u=>said.push([u.voice.localService,u.text]),cancel:()=>said.push('stop')
      }});
      window.SpeechSynthesisUtterance=class {constructor(text){this.text=text;}};
      navigator.share=async payload=>sent.push(payload);
      location.hash='#chat/beacon';
    }""")
    button(page, "Read answer aloud").click()
    expect(button(page, "Stop reading")).to_be_visible()
    assert page.evaluate("said[0][0] && !sent.length")
    button(page, "Stop reading").click()
    assert page.evaluate("said.at(-1)==='stop'")
    _attach(page)
    fill_draft(composer(page), "Send only these words")
    button(page, "Add to sample chat in this tab").click()
    message = page.locator("article").filter(has_text="Send only these words")
    button(message, "Share message text").click()
    assert page.evaluate("sent") == [{"text": "Send only these words"}]


def test_delivery_is_explicit_queue_recovers_files_and_lost_ack_is_safe(workspace):  # noqa: F811
    page, expect, base, _, turns, posts = workspace
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=async (url,options)=>{
        const result=await original(url,options);
        if(options?.method==='POST' && !window.lost) {
          window.lost=true;
          throw new TypeError('lost receipt');
        }
        return result;
      };
    }""")
    enter(page, expect, base)
    _attach(page)
    button(page, "Preview local-notes.txt").click()
    expect(page.locator(".attachment-viewer pre")).to_have_text("private attachment")
    page.keyboard.press("Escape")
    assert not posts
    button(page, "Send message").click()
    expect(button(page, "Stop reply")).to_be_enabled()
    expect(page.locator(".draft-files")).to_have_count(0)
    assert len(posts) == len(turns.accepted) == 1
    assert base64.b64decode(posts[0][1]["files"][0]["data"]) == b"private attachment"
    expect(button(page.locator("article"), "Preview local-notes.txt")).to_be_visible()
    _attach(page)
    button(page, "Queue message").click()
    button(page, "Remove from queue").click()
    button(page, "Insert into draft").click()
    expect(button(page.locator(".dock"), "Preview local-notes.txt")).to_be_visible()
    expect_draft(composer(page), "")
    page.evaluate("location.hash='#chat/pilot-b'")
    expect(page.locator("[data-turn=main]")).to_be_visible()
    expect(button(page, "Preview local-notes.txt")).to_have_count(0)
    assert len(posts) == 3



def test_local_capture_releases_tracks_before_preview(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("""() => {
      Object.defineProperty(navigator,'mediaDevices',{value:{getDisplayMedia:async opts=>{
        if(opts.audio!==false) throw Error('audio requested');
        const image=document.createElement('canvas');
        image.width=96;image.height=64;
        window.screenSample=image.captureStream(0);
        const track=window.screenSample.getVideoTracks()[0];
        const render=()=>{
          if(track.readyState!=='live') return;
          image.getContext('2d').fillRect(0,0,96,64);
          track.requestFrame();
          requestAnimationFrame(render);
        };
        render();
        return window.screenSample;
      }}});
    }""")
    _options(page)
    button(page, "Take screenshot").click()
    button(page, "Preview capture.png").click()
    assert page.evaluate("window.screenSample.getTracks().every(t=>t.readyState==='ended')")
    expect(page.locator(".attachment-viewer img")).to_be_visible()
    button(page, "Actual size").click()
    expect(button(page, "Fit to window")).to_be_visible()
    page.keyboard.press("Escape")
    expect_draft(composer(page), "")
    expect(page.locator("article")).to_have_count(0)


def test_late_dictation_is_discarded_on_thread_switch(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("""() => {
      window.SpeechRecognition=class {
        processLocally=false;
        static async available(){return 'available'}
        start(){window.recording=this;window.aborted=false;}
        abort(){window.aborted=true;}
      };
    }""")
    _options(page)
    button(page, "Dictate on device").click()
    expect(page.get_by_text("Listening…", exact=True)).to_be_visible()
    page.evaluate("location.hash='#chat/pilot-b'")
    page.wait_for_function("window.aborted")
    assert page.evaluate("window.recording.onresult===null")
    expect_draft(composer(page), "")
    expect(button(page, "Add to sample chat in this tab")).to_be_disabled()


def test_refused_file_send_keeps_draft_for_the_right_thread(workspace):  # noqa: F811
    page, expect, base, _, turns, posts = workspace
    enter(page, expect, base)
    _attach(page)
    fill_draft(composer(page), "Review")
    turns.fail_next = True
    button(page, "Send message").click()
    expect(page.locator(".review-notice")).to_contain_text("Launch failed")
    expect_draft(composer(page), "Review")
    expect(button(page, "Preview local-notes.txt")).to_be_visible()
    page.evaluate("location.hash='#chat/pilot-b'")
    expect(button(page, "Preview local-notes.txt")).to_have_count(0)
    expect_draft(composer(page), "")
    page.evaluate("location.hash='#chat/pilot-a'")
    expect(button(page, "Preview local-notes.txt")).to_be_visible()
    expect_draft(composer(page), "Review")
    assert not turns.accepted and len(posts) == 1
