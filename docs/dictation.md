# Dictation (HX-64, 2026-12-22)

The microphone beside Send, and in New task: a press starts it, another puts the words where he was writing. Nothing is sent
until he presses Send, which, while he speaks, ends the recording and sends. Esc, or the cross, throws it away.
**Ctrl+Shift+D** does the same from the keyboard ([shortcuts](shortcuts.md)): a press and another press, or as long as it is held down.

## Who writes it down

This computer does. The local models already need llama.cpp, whose `llama-server` writes down speech
(`/v1/audio/transcriptions`) with a model made for it, so nothing else is installed (`baton/voice.py`).

- **The model** is downloaded once, at his press on Settings → Dictation, from the page of llama.cpp's authors on Hugging Face:
  Qwen3-ASR (Apache 2.0), of 0.6B (1 GB) or 1.7B (2.5 GB). Each is one exact version: its commit, its size and its SHA-256 are in
  the code, and a file that is not that one is thrown away. A download that is cut goes on from where it was. Files: `<data>/voice/`.
- **The program** runs only while he dictates and five minutes more, on 127.0.0.1, on a port of its own and with a key made for that
  run, given in its environment. It starts when he presses the microphone, so it reads the model while he speaks. Huo ends it when Huo ends.
- **Where it runs**: by itself, on the graphics card only when it fits next to what is there (`nvidia-smi`), and otherwise on the
  processor. If it does not start on the card it starts without it. He can say one or the other.
- **The recording** goes from the page as WAV (16 kHz, one channel, five minutes at most) and stays in memory: it is never written to
  the disk, and nothing of it leaves the computer. If something fails, the page still has it and offers to try again.

**Language**: the model recognises it each time; saying which helps with short phrases (llama.cpp before December 2026 pays no
attention to it and recognises it anyway). **Your words**: names and terms it should write
as he does; they go with each recording.

## The microphone and https

Browsers give the microphone only on https or `localhost`. On the phone Huo has to be open at its Tailscale address
(`https://<computer>.<tailnet>.ts.net`, [devices](devices.md)); on plain http the page says so.

## From Telegram (HX-132)

A voice message to the bot is written down by the same model, once it is downloaded ([how](telegram-write.md#with-his-voice-hx-132-2026-12-24)).

## Left out of what T3 Code has

- Sending the recording itself to a model that takes audio: none of the agents takes it here.
- Services on the internet, with their keys: Huo does not keep keys of AI providers ([security](security.md)).
- Going over the text with another model: Qwen3-ASR already writes full stops and commas.
- Writing while he speaks. For messages of a few seconds it adds little, and it would keep the processor at work all the time.

Checked by `tests/test_hx64_voice.py`: a hub and a server of its own instead of the real ones, and Chromium with a pretend microphone.
On 2026-12-22 it was also tried for real on a Linux machine: the download, and two sentences in Spanish read by a synthetic voice. They
came out right but for the names, and with "Your words" the names too. Silence gives nothing.
