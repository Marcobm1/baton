"""Use the pilot editor through its editable DOM, including the browser selection."""


def composer(page):
    return page.locator(".composer-tiptap[contenteditable=true]")


def fill_draft(field, text):
    # Keep ProseMirror in charge of edits, including selection replacement.
    field.press("ControlOrMeta+a")
    field.page.keyboard.insert_text(text)


def expect_draft(field, text):
    from playwright.sync_api import expect

    # Wait for the thread switch, then check exact whitespace. Playwright's
    # text matcher alone treats a space and a line break as equivalent.
    expect(field).to_have_text(text, use_inner_text=True)
    assert field.evaluate(r"""editor => {
        const copy = editor.cloneNode(true);
        copy.querySelectorAll('br.ProseMirror-trailingBreak').forEach(br => br.remove());
        copy.querySelectorAll('br').forEach(br => br.replaceWith('\n'));
        const paragraphs = [...copy.querySelectorAll(':scope > p')];
        return paragraphs.length ? paragraphs.map(p => p.textContent).join('\n') : copy.textContent;
    }""") == text


def select_draft(field, start, end):
    """Select a range in the first plain-text run of the draft."""
    field.focus()
    field.evaluate("""(editor, [start, end]) => {
        const text = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT).nextNode();
        const range = document.createRange();
        range.setStart(text, start);
        range.setEnd(text, end);
        const selection = document.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
    }""", [start, end])


def expect_selection(field, start, end):
    # There is only one DOM selection per document. After navigating away,
    # return focus without clicking, which would place a new caret.
    field.focus()
    field.page.wait_for_function("""([editor, start, end]) => {
        const selection = document.getSelection();
        if (selection.rangeCount !== 1) return false;
        const range = selection.getRangeAt(0);
        if (!editor.contains(range.commonAncestorContainer)) return false;
        const prefix = document.createRange();
        prefix.selectNodeContents(editor);
        prefix.setEnd(range.startContainer, range.startOffset);
        return prefix.toString().length === start && range.toString().length === end - start;
    }""", arg=[field.element_handle(), start, end], timeout=5000)
