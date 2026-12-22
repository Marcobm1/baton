# Huo from a terminal: is it up, what is wrong, and starting with Windows

Three commands for when the page is not the place to ask, usually because it does not open. They work from any folder: they
read the `.env` of the installation they belong to.

```
baton status                 is it up, and the address other devices use
baton doctor [--fix]         what of this installation is right, what is not, and what to do
baton service install        start it with Windows
```

`status` and `doctor` take `--json`, and end with 1 when something is wrong, so a script can use them.

## `baton status`

Whether Huo answers and with which version, the address of this computer, the one for the others, whether it starts with
Windows and where its data is. In a terminal it also draws that address as a QR code.

The code is only the address. A device that was never signed in still needs the one of Settings → Access and security: whatever
runs here with the owner's account can run this command, an agent too, and with a code from it could give itself a session.

`baton status review` and `baton status compact`, for a `STATUS.md`, are the same as before.

## `baton doctor`

One line for each thing: Python and the installed packages against `pyproject.toml`, `.env` (the names it does not know and who
else can read the file; never a value), room on the disk, the database, git and `gh`, each agent, Docker, whether Huo answers, how the last update went
and whether it starts with Windows. Below what is not right, the order that puts it right.

It changes nothing. `--fix` does the one thing that is safe to do by itself: give back the disk the database no longer uses.

## `baton service`

Task Scheduler opens Huo when the owner signs in, with no window, and again if it falls. No administrator, no
password. It is the task **Baton** that [the updates](self-update.md) and the watchdog already use.

| | |
|---|---|
| `install` | Makes the task and starts Huo if it was not open. Again on one that is right, it does nothing. |
| `status` | Whether the task is there, whether Huo answers, and where its log is. |
| `restart` | Ends it and starts it, and waits for it to answer. |
| `uninstall` | Takes the task away. The data stays. |

- A task of that name that starts another thing, or the Huo of another folder, is left alone. `--force` replaces it.
- `restart` and `uninstall` refuse while a task is under way; `--yes` goes on.
- Only on Windows. On Linux and macOS, `baton serve` from systemd or launchd.

## What is wrong with an agent, on the page

The same look at the agents is in the chat and in Settings → Agents (`baton/agent_health.py`): its program is not there, it does
not start, or nobody is signed in. Each says the order to run, with a button to copy it and another to look again.
It is asked when the chat opens and when a turn fails.

- Only the official program is asked (`claude auth status`, `codex login status`). Its answer has the owner's e-mail and
  plan: a yes or a no is all that is kept.
- Antigravity and OpenCode have no such command, so nothing is said of their sign-in.
- Nothing is installed or signed in by itself.
