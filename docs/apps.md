# The desktop and Android apps

Huo is a web app, and stays one: the two apps are a **shell** around the same pages, so a
change of Huo reaches them the moment the server has it, with nothing to install. What the
shell adds is what a browser tab cannot do: its own window or icon, notices with no browser
open, starting with the computer, and telling him when the app itself has a new version.

| | Where | Made with | Released as |
|---|---|---|---|
| Windows | `apps/desktop` | Electron | the release `desktop` |
| Android | `apps/android` | Kotlin and the system's WebView | the release `android` |

Both are built, tested and photographed on GitHub Actions. This page is the contract between
Huo and a shell; each app has its own README.

## Two kinds of update

1. **Huo itself** (the server). It updates from `main` as always ([self-update](self-update.md)).
   The page tells it: the round button of the list says what is being tested, what failed and
   what the new version brought, and one notice says it is in.
2. **The shell.** Rare. Each build of `main` that changes `apps/<app>` replaces the files of its
   release (a fixed tag, not one per version, so that "the latest" of one app is never the
   other). The shell looks every few hours, and the same round button offers it.

Settings, Updates has the link to both, and hides the one of the app he is in.

## The feed: `GET /api/app/feed`

Web Push does not exist inside Electron nor in an Android WebView, so a shell asks. It is a
**long poll**, not a stream: it goes through any proxy, a phone can also use it every fifteen
minutes with `wait=0`, and there is nothing to parse but JSON.

`GET /api/app/feed?after=<last>&state=<state>&wait=<0 to 50>` with the session cookie.

```json
{
  "last": "184",
  "state": "9f2c61d0",
  "notices": [{"id": 184, "at": 1766448000.1, "title": "Fix the login", "body": "Done. 12 tests pass.",
               "link": "/chat?thread=ab12", "tag": "chat-ab12", "asks": false, "short": true,
               "silent": false, "again": false}],
  "waiting": 2,
  "update": {"state": "testing", "version": "1b352d4", "since": 1766447000, "ago": 412, "notes": ["…"]},
  "build": "1b352d4-7f3a"
}
```

- **First time:** without `after` it answers at once with the position and no notices: what is
  old is not told again. Then `after` is the `last` it got. Notices are kept a day.
- **It waits** up to `wait` seconds, and answers as soon as there is a notice or `state` is no
  longer the one sent (`waiting` or `update` changed). An empty answer is normal: ask again.
- **401:** nobody is signed in: stop, and ask again when a page has loaded. **403:** a device that
  only looks: no notices. Any other failure: again after 2, 4, 8… up to 60 seconds.
- `link` always starts with one `/`: open it on the address of Huo, never anywhere else.
- `tag`: a new one with the same tag takes the place of the old. `again`: it sounds again.
  `silent`: quiet hours, show it without sound. `asks`: something waits for him. `short`: an
  ordinary answer, shown only if he wants every one.
- A notice whose page is in front of him is not shown: the page says it.

## The bridge: `window.HuoShell`

The [Windows pilot](huo-fork/windows.md) exercises this protocol in an
isolated profile on GitHub Actions. The installed app keeps its normal
entry point and update channel.

The page and its shell talk with JSON texts. The object has the shape of Android's
`WebViewCompat.addWebMessageListener`, which only the origin of Huo gets, never a frame inside
the page (an agent's drawing runs in one):

```js
HuoShell.postMessage('{"do":"hello"}')
HuoShell.addEventListener("message", event => JSON.parse(event.data))
```

Electron gives the same two from its preload, in the main frame and for the origin of Huo only. A page of Huo in another window
of the app (a conversation taken out to its own) gets it too, and speaks for that window: its colours paint its own bar, what it has
in front counts for the notices, and its `badge` is ignored, because the count is of the main one.

**From the page:**

| Message | What the shell does |
|---|---|
| `{"do":"hello"}` | answers with its state (below) |
| `{"do":"look","dark":true,"bar":"#131312","ink":"#e8e6df","high":40}` | paints its bars with those colours; `high` is the height of the page's own top bar, where the window's buttons go (52 in the chat, 40 in the rest). Every page says it, also the ones to sign in, to add a device and of an error |
| `{"do":"badge","n":2}` | the count on its icon |
| `{"do":"viewing","link":"/chat?thread=ab12"}` | that page is the one in front (`""` for none) |
| `{"do":"check"}`, `{"do":"download"}`, `{"do":"install"}` | look for a new version of the app, get it, put it in |
| `{"do":"options"}` | opens its own options (address, notices, start with the computer) |

**From the shell**, after `hello` and each time something changes:

```json
{"shell": "desktop", "version": "0.1.42", "os": "windows",
 "update": {"state": "downloading", "version": "0.1.43", "percent": 40, "error": ""}}
```

`state` is one of `current`, `checking`, `available`, `downloading`, `ready`, `installing`,
`failed` or `off` (a copy that does not update, such as one built by hand).

Anything else in a message is ignored by both sides: an old shell works with a new Huo, and the
other way round.

## Opening a shell from outside: `huo://`

`huo://open?address=https%3A%2F%2Fpc.example.ts.net&path=%2Fpair%23<code>` is what the page of a QR
code offers on a phone with the app. Anyone can write such an address, so `address` is only
taken after he says yes to a question with its host in full when it is not the one he already
uses, and `path` must begin with one `/`.

## Rules for both

- **Only his Huo.** The window opens the address he gave and nothing else; any other address goes
  to the system's browser. `http` only for this computer; the rest, `https`.
- **No secrets.** The session is the cookie Huo gives to any browser, in the app's own storage.
  He signs in on Huo's page. A shell never reads, keeps or sends the access key.
- **The page has no powers.** No Node, no files, no commands: only the messages above.
- What arrives by the feed is shown as text. It is never run nor opened by itself.
- No name, logo or text of any other product.
