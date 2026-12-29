# HF-20 | Model debates from chat

[Client PR #17](https://github.com/Marcobm1/huo-client/pull/17) follows the [media pilot](media.md) in [client PR #16](https://github.com/Marcobm1/huo-client/pull/16). The [pilot workflow](../../.github/workflows/hf04.yml) pins [the client revision](https://github.com/Marcobm1/huo-client/commit/eee65482122b124aa3607fe66de4e731b44dfd02). The installed app, updater and production [debate service](../townhall.md) are unchanged.

## Try it in the portable file

Open **New conversation** and use Ctrl+Enter or Cmd+Enter. Type `/deb` and press Enter to complete the command. The composer menu also offers **Start a debate**. The tab uses fictional models, scripted replies and no network. Reloading clears those debates.

| Try | Expected result |
| --- | --- |
| `/debate Astra, Sonnet: Which map format should we use?` | Start a four-turn simulated council. Read the conclusion in the chat or open **View debate** for the transcript. |
| `Prepara un debate entre Astra y Claude sobre mapas` | Keep Astra. Choose the missing Claude model. Check reasoning in the same picker as the composer. |
| `Quiero un debate entre tres modelos sobre rutas` | Keep the question. **Use my models** can fill compatible empty seats from this tab's first two defaults. Choose the third model separately. |
| `Crea un debate de 3 turnos entre Astra, Sonnet y Neon sobre mapas offline` | Start an open floor with three turns. Stop before completion or finish the simulation. |
| `/debate Astra, Astra: Maps` | Block duplicate seats, including when reasoning differs. Escape keeps the draft. |
| `/debate Astra, ollama/local: Maps tomorrow` | Review the time and accept possible charges before an immediate start. No timer or scheduled job is created. |

Close the reader, switch chats and return. The latest result stays in the card and older transcripts remain accessible. **Town Hall** links back to chats with a debate in the last visited version in this tab. The reader uses the existing dialog, focus and Escape behavior. The timeline footer follows progress at the end of a conversation. Debate output stays outside the model prompt.

## Where the boundary sits

- The fork reuses its ported composer surface, model rail and reasoning column, provider marks, dialog, buttons, spinner and virtual timeline. The Huo-specific [debate panel](https://github.com/Marcobm1/huo-client/blob/eee65482122b124aa3607fe66de4e731b44dfd02/huo/src/DebatePanel.tsx) uses the current theme and keeps the normal draft available while replies arrive.
- Only an explicit opening in the owner's editor triggers recognition. A request to prepare, an incomplete choice, a reference to chat context, a time, an imported draft or an attached quote or file requires review. The parser is deliberately conservative. Even a negation in the subject can trigger review. Only the edited question is discussed. Possible credentials and hidden characters are checked before preparation and again on the edited question.
- The [loopback fixture](../../tests/hf20_fixture.py) requires the existing turn replay and advertises a separate debate capability. It uses [Huo's parser and start contract](../../baton/chat_debate.py) and the pilot model catalogue. Each POST checks the origin, anti-forgery token, device write capability, thread, branch, revision, request ID and action fields. Starts also check the owner, distinct models, effort, cost and update gate. An identical retry receives the current snapshot. A reused ID with different content fails.
- Reads never advance a debate. In the fixture only a test supplies turns, a failure or a conclusion. A failed synthesis can be retried without replaying the speakers. Stop also works during synthesis. A lost start reply triggers a read for the original receipt. Only the matching draft version can be cleared.
- No real model, account, sandbox, device permission, scheduled task or guest link is involved. The loopback endpoints exist only in the disposable test app.

## Verification and next check

The fork build verifies the pinned source inputs and notices. Run its Node tests for recognition, bounds, stale edits, receipt recovery and invalid snapshots. Run [the contract tests](../../tests/test_hf20_contract.py) and [the browser scenarios](../../tests/hf20_browser.py) with the workflow's build and browser flags. The browser cases exercise the real editor, offline entry, keyboard shortcuts, existing picker, result navigation, synthetic live updates, retry, Stop, attachment isolation, an interrupted response and edits while the server is preparing or starting a debate.

Local before and after captures cover 390, 1440 and 1920 px in both themes, including the optional Huo palette and XL text. The narrow browser check also covers 320 px. Matched visual approval, real devices and production adoption remain open. HF-21 covers workers and lineage. HF-22 will rehearse integration in a disposable copy.
