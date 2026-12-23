# Huo for Windows

A window around the pages of Huo, made with Electron. The pages come from the server, so a change
of Huo needs nothing here; what this adds is what a browser's tab cannot do: a window and an icon of
its own, notices with no browser open, a count on the taskbar, starting with Windows, and starting
Huo when it does not answer. What the page and the app say to each other is in
[docs/apps.md](../../docs/apps.md).

**Install:** `Huo-Setup-….exe` from the [release `desktop`](https://github.com/Marcobm1/baton/releases/tag/desktop).
It goes in your own folder (`%LOCALAPPDATA%\Programs\huo-desktop`), without an administrator, and
updates itself from there on: it looks at the start and every four hours, tells you, and does nothing
until you say so.

## Windows says it does not know it

The first time, SmartScreen shows "Windows protected your PC". Press **More info → Run anyway**. The
installer is not signed: a certificate that Windows trusts costs money every year and needs an
identity check, and this app has one user. SmartScreen does not say that something is wrong, only that
nobody it knows vouches for the file. What vouches for it here is where it comes from: GitHub Actions
makes it from this repository, and each update is checked against the SHA-512 published beside it, over
https. Whoever can write to the repository can publish an update, so the account needs its second factor.

## Options

From the page, from the icon next to the clock, or from the page that says Huo does not answer.

| Option | At first |
|---|---|
| Address of Huo: https, or http on this computer. It is kept once Huo answers there | `http://127.0.0.1:8787` |
| Tell me what is new; also every ordinary answer | on; off |
| Keep it next to the clock when the window closes | on |
| Start with Windows (hidden, next to the clock) | off |

They are in `%APPDATA%\Huo\options.json`; faults, in `%APPDATA%\Huo\logs\huo.log`. Removing the app
leaves that folder, with the session.

The right button copies and saves a picture, copies a link, and corrects spelling.

Keys: Alt+← and Alt+→, Ctrl with + − 0, F5, F11, and Ctrl+Shift+I for the developer's tools. The page
has each press first, so its terminal keeps Ctrl+R and its own sizes.

## What is where

| | |
|---|---|
| `src/main.js` | Puts everything together, and what a page may ask |
| `src/window.js` | The window with Huo, and the page for when it does not answer |
| `src/bar.js`, `more-windows.js` | The bar the page draws, and the other windows of Huo, which have it too |
| `src/feed.js`, `notices.js`, `updates.js`, `address.js`, `messages.js`, `keys.js`, … | The rules, without Electron |
| `src/preload.cjs` | The only code inside a page: the bridge |
| `src/pages/`, `options-window.js`, `own-pages.js` | The app's own pages |
| `test/unit`, `test/app` | The rules, in Node; the app and its installer, in Windows |

Plain JavaScript, no bundler. One dependency goes in the app (`electron-updater`); the rest only builds
and tests it. The icons come from Huo's own with `scripts/make_logo.py` of the repository, the numbers of the taskbar with
`scripts/make-icons.py` (Pillow), and both are committed.

## Build, test, release

```
npm ci --ignore-scripts && node node_modules/electron/install.js
npm test            # the rules: no Electron, no network
npm start           # the app from its source
npm run build       # dist/Huo-Setup-….exe
```

`npm run test:app` runs only on GitHub Actions: it installs a program and makes a scheduled task.
[desktop.yml](../../.github/workflows/desktop.yml) runs everything on Windows: the rules, the app
against a false Huo and a real one (the pictures are in the run's `shots`), and the installer, which
has to install, update an older copy, open and be removed. From `main`, a second job then publishes
that same file as `0.1.<run>` in the release `desktop`. Its tag never moves, so the app always looks at one
address; `latest.yml` goes up last, and the installer before it stays for whoever is halfway.

## Security, and why

- **Only Huo.** The window goes to the address of the options and nowhere else; other links go to the
  system's browser, and only http, https and mailto.
- **The page is a web page.** Sandbox, context isolation, no Node, no webview. It gets two functions, in its
  main frame and at Huo's origin; the main process looks at who speaks each time and ignores what is not in
  the contract. An agent's drawing runs in a frame, so it gets nothing.
- **What it may ask of the computer:** the microphone, for dictation, and the clipboard. Reading it is for Paste in the
  terminal's menu: only the page itself, never a frame in it. A video
  of its own may fill the screen. No more.
- **No keys here.** You sign in on Huo's page; the session is its cookie, encrypted with your Windows account.
- **`huo://` links** can come from any web page. Another address is taken only after a question with its
  name in full, and "No" is what Enter presses.
- **"Start Huo"** runs the scheduled task `Baton`, by its fixed name and without a shell.
- The program cannot be run as plain Node nor with other code in place of its own (Electron's fuses).

## Left out

- **Signing**, as above.
- **Sharing the screen** (`/capture`). The page does not offer it there.
- Other systems, and Windows on ARM (it runs the x64 one).
- The dictionaries for the spelling come from Google, once for each language, as in Chrome. No text goes there.
