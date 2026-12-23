# Huo for Android

Huo's own pages in a window of their own, with what a browser tab cannot do: notices with nothing open, "share to Huo",
`huo://` links and its own new versions. What it and Huo say to each other is in [docs/apps.md](../../docs/apps.md).

Kotlin and the system's WebView. Android 10 or later. Its libraries are AndroidX's `core`, `activity`, `webkit` and
`work`; there is nothing of Google's services, and no push server in between.

| Where | What |
|---|---|
| `app/src/main/kotlin/…/core` | the rules, without Android: addresses and links, the bridge's messages, the feed, a release |
| `MainActivity`, `Page` | the window and the WebView |
| `Feeding`, `Notices` | who asks for notices, and showing them |
| `Shared`, `Saver`, `Picker` | what other apps share, what the page saves, files for the page |
| `Updater` | new versions of the app |
| `Screens` | the address and the options |

## Build and test

Everything is built on GitHub Actions ([android.yml](../../.github/workflows/android.yml)); a PC needs nothing. With the
Android SDK and a JDK 17 or later, `./gradlew testDebugUnitTest assembleDebug` does the same here. A copy built by hand
has another name (`….huo.debug`), sits beside the real one and never looks for new versions.

1. **On the runner:** the rules of `core` with a pretend network and clock, lint with no warning left, and the release
   rehearsed: built and signed with a key that is thrown away, and `publish.sh` against a pretend GitHub.
2. **On an emulator with Android 17** (`tests/emulator.sh`): the app against `tests/fake_huo.py`, a small Huo that can be
   told to sign it out, fall silent or send a notice; against the real Huo of the same commit (`tests/real_huo.py`), for
   the session, sharing and the photos; and from outside, starting the phone again, putting a new version over it, and
   asking through a VPN with Tailscale's addresses.

The run keeps the debug apk, the photos and the logs for two weeks.

## Sign and release

Android only updates an app with one signed by **the same key**. The key is the owner's:

```powershell
powershell -ExecutionPolicy Bypass -File apps\android\make-key.ps1
```

once, on his PC. It makes the key in `huo-android-key`, in his user folder, and gives it to the repository's secrets
(`ANDROID_KEYSTORE`, `ANDROID_KEYSTORE_PASSWORD`). **That folder needs a copy somewhere else**: GitHub does not give a
secret back.

From then on each push to `main` that changes this folder, once its tests pass, puts `huo-0.1.<run>.apk` and
`latest.json` in the release [`android`](https://github.com/Marcobm1/baton/releases/tag/android). Without the secrets
that job ends well and says that there is no key. The first time, the apk is installed from that page by hand; after
that the app finds the new ones, checks their size and sha256, and Android asks before it puts them in.

## Options

They open from the page, from "Huo does not answer" and from the app's own notices.

- **Address.** Another one closes the session of the one before and deletes its data here.
- **Notices:** none, every 15 minutes or so (what it does until he chooses), or at once; and whether every ordinary answer counts.
- **Version**, and looking for a new one.

### What "at once" costs

A question to Huo stays open, which Huo answers when there is something or after 50 seconds. That is some 70 short
exchanges an hour that wake the radio. A guess, which nobody has measured on a phone yet: a few per cent of the battery in
a day, more with a poor signal. Android asks for a permanent notice, which can be hidden in the channel "Connection". Some
makers stop such apps anyway; the options offer to take it out of the battery saving, and the question of every 15
minutes goes on underneath.

"Every 15 minutes" costs next to nothing, and Android makes it later when the phone has been still for hours.

## Security, and why

- **Only his Huo opens here.** Any other address goes to the browser. `https` with the system's certificates only.
- **The page gets messages, not powers.** `HuoShell` is a message channel that WebView gives to Huo's origin and to the
  main frame, not a Java object (`addJavascriptInterface`), which every frame would see. An agent's drawing gets nothing.
- **Saving what the page makes** (a table, an answer as a file) needs one more channel: WebView cannot download a
  `blob:`. A script of the app takes it before the page runs, so the page's code does not have it. It can only write
  in Downloads.
- **Other apps have three doors:** the icon, "share" and `huo://`. The window itself is not exported, so only the app's
  own notices and shortcuts choose a page. A `huo://` with another address asks first, with the address in full.
- **The session stays in the WebView's storage**, out of backups. The feed uses that cookie and follows no redirect.
- **No permission for the local network**, which Android 17 asks of the apps that use it: Tailscale's addresses are not
  one for Android, though its list has them. So a Huo at a plain address of the home network does not open; with
  `https` it would hardly be there anyway.
- **Nothing is told to Google:** the WebView's metrics and its list of bad sites are off. Only one address opens, and
  it is his.
- **Updates** are checked by sum, and Android refuses another key or an older version. The sum comes from the same place
  as the file, so what protects from a stolen release is the key.

## Left out

- **Pull to refresh:** the chat scrolls inside the page, and the gesture would fight with it.
- **Allow and Deny on the notice:** some phones run them without unlocking ([own-notices.md](../../docs/own-notices.md)).
- **A number on the icon:** Android counts the notices by itself; `waiting` goes in each notice.
- **Video in full screen**, and more than one Huo at a time.
