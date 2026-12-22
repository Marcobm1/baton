# What an agent draws, and formulas (HX-63, 2026-12-22)

## A visual in an answer

An agent opens a fenced block with ```` ```html visual <title> ```` or ```` ```svg visual <title> ```` and Huo draws it where it
is written. A block without the word `visual` is code, as always: showing him some HTML does not run it.

T3 Code gives its agents a tool (`html_render`) that publishes a page. Here it is a mark in the answer, like a step for
him or a worker request, because no agent gets a tool that calls into Huo. What that brings: it works the same with
Claude Code, Codex, Gemini and OpenCode, it is saved, copied and handed over with the answer, and there is nothing else to keep.

- **How an agent knows:** `chat_visuals.HINT`, some 150 tokens after the instructions Huo already adds
  (`AgentChats.chat_hint`). In Settings, "Agents draw in their answers" turns it off; it is on from the start, as in T3 Code.
  Off, nothing is said and a visual stays as code, with "See it drawn". The local models' chat is not told; it draws one if it is written.
- **On the page** (`static/visuals.js`): while it is written, a quiet place with its title and how many lines there are. Then the
  drawing on the ground of the conversation, with no box. Near it: its code, copy, download, open in the side panel, full screen (zoom, Escape).
  On a phone the buttons are under it and copying is with the code.
- **Colours:** the page gets T3 Code's variable names with Huo's tokens (`COLOURS` in `static/frame.js`), and again when he changes the mode.
- **Pictures of the folder** (`<img src="shots/a.png">`) go in as `data:` by the address that already shows one in an answer.
- **When it cannot be,** it says why and shows the code: its script failed, it asked for an address, it drew nothing, it stopped
  answering, the answer was cut, or it is over 200,000 characters (what a saved message holds).

## The wall

`HuoFrame.make` (`static/frame.js`) is the one way a page somebody else wrote is shown: these visuals and the HTML files of the
side panel. The page is untrusted: whoever writes what the agent reads can write in it.

- **Two frames.** `/visual-frame` is an empty page of Huo's with `sandbox="allow-scripts"` and, from the server, `default-src 'none'` with
  only inline scripts and styles and `data:`. The page goes in a second frame inside, which takes the same policy. One frame is not enough:
  a page can always send *itself* to another address (`location`, a refresh, a link), with what it knows in the address, and its
  own policy does not stop that. The policy of the frame around it does. The HTML view of HX-56 had that hole.
- **Neither has an origin:** no cookies, no storage, no `parent` or `top` to read, no API of Huo, no forms, pop-ups or downloads.
- **WebRTC** is the one way to the network that a policy does not close. A script of ours that runs first takes it away, with any frame
  the page makes, which would bring another.
- **Messages.** Huo hears only its own frame, at most twenty times a second, and from a page only a height, an error, an address, Escape and
  "still here". A height goes up to 4,000 px; one that chases its frame or shakes is held. One that shouts at Huo directly is closed.
- **Links** do not open. A press inside shows the address under the drawing, and he opens it from there.
- **Out of sight it waits:** timers, animations and sound stop, and go on when he is back. With more than eight open, the ones he left longest ago are closed and drawn again later.
- **One that never ends.** In Chrome and Edge on a computer these frames have a process of their own, so Huo goes on. After some eight
  seconds without an answer they are closed, and all but the last to open are drawn again. **On a phone they share the page's process**, and the page
  stops with it until the browser offers to close it. The ones that were open are written down (`sessionStorage`), so after the reload they wait for "Draw it" instead of stopping it again.

Learn's widgets keep their own frame (LE-05). They come from his own repository, and one could still send itself to another address.

## Formulas

`$…$`, `$$…$$`, `\(…\)` and `\[…\]` in an answer, a file seen in the panel, a pull request, a debate, a lesson or a project's
status. Always on; T3 Code has them off until asked, because its plain `$` also catches prices.

- **What is one:** `HuoMaths` in `static/maths.js` for what the page draws and `baton/maths.py` for what the server draws, with the same rules:
  nothing written before the sign that opens, no space inside, nothing written after the one that closes, and something in between that looks like
  maths. `$5 y $10`, `US$20`, `$HOME/bin:$PATH` and `$FOO$` are not. `\$` is always a dollar. `tests/test_hx63_visuals.py` has the list and runs both over it.
- **`<huo-math>`** holds the text as it was written and draws KaTeX in its own shadow, so what is copied, searched, quoted and read aloud is the
  original. A screen reader gets the MathML. One KaTeX does not know stays as text.
- **KaTeX** comes with the first formula of a page ([dependencies](dependencies.md#katex-for-formulas-hx-63-2026-12-22)).

## Left out

- **Looking at it before showing it.** T3 Code gives its agents a headless browser to check the drawing. Here an agent does not see it; an error is said under it and he can pass it on.
- **MCP Apps**: interactive pages of an MCP server that may call its tools. That is a way back into the agent, and none of his servers has one.
- **Libraries from a CDN** (T3 Code allows them): no network at all.
- **Pressing a picture inside a visual** to see it large; full screen is for the whole drawing.
