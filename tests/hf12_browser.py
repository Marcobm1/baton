"""HF-12. Verify the work log inside the read-only, synthetic conversation."""

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf11_browser import _at_end, _settle, _turn
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _activate(button, phone):
    if phone:
        button.tap()
    else:
        button.press("Enter")


def _open(page, expect, base):
    page.goto(base + "#chat")
    _at_end(page)
    log = _turn(page, 1248).locator("[data-work-log]")
    expect(log).to_have_attribute("data-read-count", "160")
    expect(log).to_have_attribute("data-playing", "false")
    expect(log.locator("[data-tool-group-scroll],[data-work-detail],[data-work-output]")).to_have_count(0)
    _settle(page)
    assert log.evaluate("el=>el.scrollWidth<=el.clientWidth")
    return log


def test_lazy_grouped_reads_tool_and_local_file(controls):  # noqa: F811
    page, expect, base, phone = controls
    log = _open(page, expect, base)
    reads = log.locator('[data-work-toggle="read"]')
    tool = log.locator('[data-work-toggle="tool"]')
    files = log.locator("[data-tool-group-scroll]")
    detail = log.locator("[data-work-detail]")
    expect(reads).to_contain_text("160")
    expect(reads).to_have_attribute("aria-expanded", "false")
    expect(log.locator("[data-work-file]")).to_have_count(0)
    _capture(page, "work-log")

    _activate(reads, phone)
    expect(reads).to_have_attribute("aria-expanded", "true")
    guide = files.locator('[data-work-file="docs/guide.md"]')
    last = files.locator('[data-work-file="maps/160.json"]')
    expect(guide).to_be_in_viewport()
    expect(last).to_have_count(0)
    assert 0 < files.locator("[data-work-file]").count() < 160
    assert files.evaluate("e=>e.scrollHeight>e.clientHeight && e.scrollWidth<=e.clientWidth")
    expect(log.locator("[data-work-detail],[data-work-output]")).to_have_count(0)
    _capture(page, "work-reads")

    _activate(guide, phone)
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("docs/guide.md")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    if not phone:
        expect(guide).to_be_focused()
    if phone:
        files.evaluate("e=>e.scrollTop=e.scrollHeight")
    else:
        files.press("End")
    expect(last).to_be_in_viewport()
    # Legend keeps a focused file attached after touch dismissal. It should
    # scroll out of view while unrelated rows are still recycled.
    expect(guide).not_to_be_in_viewport()
    expect(files.locator('[data-work-file="maps/003.json"]')).to_have_count(0)
    assert files.locator("[data-work-file]").count() < 40
    _activate(reads, phone)
    expect(files).to_have_count(0)
    expect(reads).to_have_attribute("aria-expanded", "false")

    _activate(tool, phone)
    expect(detail).to_have_text("Atlas index: 160 entries, 0 duplicates.")
    expect(tool).to_have_attribute("aria-expanded", "true")
    _activate(tool, phone)
    expect(detail).to_have_count(0)
    expect(log.locator("[data-work-output]")).to_have_count(0)


# Observe DOM writes across the full replay, including intermediate states that
# could be missed by polling for a single animation frame from Python.
_OBSERVE = """
(log, draft)=>{
    const article = log.closest('article');
    const others = [...document.querySelectorAll('article[data-message-id]')].filter(e=>e!==article);
    const mutations = new Set(), counts = new Set(), lengths = new Set();
    const options = {subtree:true, attributes:true, characterData:true, childList:true};
    for (const row of others) {
        new MutationObserver(()=>mutations.add(row.dataset.messageId)).observe(row,options);
    }
    const recorder = new MutationObserver(()=>{
        if (log.dataset.playing !== 'true') return;
        const count = Number(log.dataset.readCount);
        if (count>0 && count<160) counts.add(count);
        const output = log.querySelector('[data-work-output][data-complete="false"]');
        if (output?.textContent.length) lengths.add(output.textContent.length);
    });
    recorder.observe(log,options);
    window.workProgress = ()=>({
        counts:[...counts], lengths:[...lengths], changed:[...mutations],
        attached: log.isConnected && article.isConnected && draft.isConnected,
        preserved: others.filter(row=>row.isConnected).map(row=>row.dataset.messageId)
    });
}
"""


def test_long_command_replay_preserves_other_turns(controls):  # noqa: F811
    page, expect, base, phone = controls
    log = _open(page, expect, base)
    draft = composer(page)
    fill_draft(draft, "Keep the draft during replay")
    command = log.locator('[data-work-toggle="command"]')
    output = log.locator("[data-work-output]")
    expect(command).to_have_attribute("aria-expanded", "false")
    _activate(command, phone)
    expect(command).to_have_attribute("aria-expanded", "true")
    expect(output).to_have_attribute("data-complete", "true")
    previous = output.text_content()
    assert len(previous.splitlines()) == 162
    assert previous.startswith("Checking 160 maps") and previous.endswith("160 maps verified.")
    _settle(page)
    assert output.evaluate("e=>e.scrollHeight>e.clientHeight")
    _capture(page, "work-command")

    replay = log.locator("[data-work-replay]")
    replay.evaluate("e=>e.scrollIntoView({block:'center'})")
    _settle(page)
    log.evaluate(_OBSERVE, draft.element_handle())
    _activate(replay, phone)
    page.wait_for_function("()=>workProgress().counts.length>0")
    expect(log).to_have_attribute("data-playing", "false")
    expect(log).to_have_attribute("data-read-count", "160")
    expect(output).to_have_attribute("data-complete", "true")
    _settle(page)
    progress = page.evaluate("workProgress()")
    assert len(progress["counts"]) > 1 and progress["counts"] == sorted(progress["counts"])
    assert len(progress["lengths"]) > 1 and progress["lengths"] == sorted(progress["lengths"])
    # The virtualizer may recycle distant rows when the output expands.
    # Previous turns next to the log must keep their identity and content.
    assert progress["attached"] and {"1246", "1247"}.issubset(progress["preserved"])
    assert not progress["changed"]
    assert output.text_content() == previous
    expect(log.locator("[data-tool-group-scroll],[data-work-detail]")).to_have_count(0)
    expect_draft(draft, "Keep the draft during replay")
    _activate(command, phone)
    expect(output).to_have_count(0)
    expect(command).to_have_attribute("aria-expanded", "false")
