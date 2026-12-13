# Project dependencies and subprojects

Decision, 2026-11-24.

**Need.** Some projects cannot start until another one is finished (for
example, optimizing a local model needs the local model running first), and
very large projects are easier to follow as several smaller ones.

**Format.** Two optional front matter fields in `STATUS.md`:

- `depends_on`: a list (or a comma-separated string) of projects that must be
  `done` first.
- `parent`: the name of the bigger project this one belongs to. It is only
  shown as a label; it does not block anything.

**How a dependency is matched.** Any of: the other project's `name`, its
project id, its repository (`owner/repo` or `repo`), or its hub folder
(`projects/<folder>/STATUS.md`). Matching ignores letter case, so agents and
people can write the name they remember.

**Why "blocked" is computed and not a new `status` value.** A status like
`blocked` would have to be changed by hand twice: when blocking and again when
the dependency finishes, and people forget the second step. Computing it from
`depends_on` every time Baton loads the projects means the red warning appears
and disappears on its own. `status` keeps meaning where the work itself is
(`planned`, `active`, ...), which is still true while waiting.

**Unknown names block.** If a dependency matches no project, the project stays
blocked and the name is listed. A typo is then visible instead of silently
unblocking work that should wait.

**Trade-off.** Dependencies are only checked between projects Baton can see.
A dependency in a repository the token cannot read shows as blocked.

# Files from other projects shipped with Baton

## Fonts for Paper and Night (LE-12, 2026-12-13)

Learn uses Lora (reading and headings), Poppins (interface) and IBM Plex Mono (code)
([learn-redesign.md](learn-redesign.md#type)). All three are under the SIL Open Font
License 1.1; the licence texts are next to the files in `baton/static/fonts/`
(`Lora-OFL.txt`, `Poppins-OFL.txt`, `IBMPlexMono-OFL.txt`, from
`https://github.com/google/fonts/tree/main/ofl/<family>/OFL.txt`). No font CDN: the
pages load them from Huo itself.

**Source.** Google Fonts, which builds and serves these families from their own
projects (cyrealtype/Lora-Cyrillic, itfoundry/Poppins, IBM/plex). Each file is the
woff2 that `https://fonts.googleapis.com/css2?family=...` names for the **latin**
subset, downloaded on 2026-12-13 with a desktop Chrome user agent.

**Subset, checked.** The latin subset covers U+0000-00FF plus typographic signs
(`’ “ ” – — … €`). Each file was opened with fontTools 4.55.3 (in a throwaway
environment, not a Baton dependency) and its character map holds every letter and
sign Spanish needs: `á é í ó ú Á É Í Ó Ú ñ Ñ ü Ü ¿ ¡ « » — – “ ” ‘ ’ … € · º ª`.
Lora is a variable font (weight 400 to 700) in one file per style.
`tests/test_learn_shell.py` checks that the shipped files still have these hashes.

| File | Family and style | Version | Source URL | sha256 |
|---|---|---|---|---|
| `lora-latin.woff2` | Lora, normal, 400-700 | 3.008 | https://fonts.gstatic.com/s/lora/v37/0QIvMX1D_JOuMwr7Iw.woff2 | `ddb8c66035104e233fc024669183aad3738b6daa16deee2ebb1241bd0f98ace1` |
| `lora-italic-latin.woff2` | Lora, italic, 400-700 | 3.008 | https://fonts.gstatic.com/s/lora/v37/0QIhMX1D_JOuMw_LIftL.woff2 | `d824d807d4d832d12c87932d0b8ec1314dcfd502157a56dee6bb04cf8a3768ae` |
| `poppins-400-latin.woff2` | Poppins, regular | 4.004 | https://fonts.gstatic.com/s/poppins/v24/pxiEyp8kv8JHgFVrJJfecg.woff2 | `7d93459d86585bfcdbb7e0376056226adb25821ee54b96236fe2123e9560929f` |
| `poppins-500-latin.woff2` | Poppins, medium | 4.004 | https://fonts.gstatic.com/s/poppins/v24/pxiByp8kv8JHgFVrLGT9Z1xlFQ.woff2 | `cd36de204aca2d5fa263a731f7c20009b5e3d754ba1f1e03c33e93a48f3e7446` |
| `poppins-600-latin.woff2` | Poppins, semibold | 4.004 | https://fonts.gstatic.com/s/poppins/v24/pxiByp8kv8JHgFVrLEj6Z1xlFQ.woff2 | `f4e80d9dfd374d02989b87a27b5ed4cb78fbb177c27f1478e9a8b0afb7513149` |
| `ibm-plex-mono-400-latin.woff2` | IBM Plex Mono, regular | 2.3 | https://fonts.gstatic.com/s/ibmplexmono/v23/-F63fjptAgt5VM-kVkqdyU8n1i8q1w.woff2 | `7ced53420784c93cecccb7c27237594f0e41e5a7990581565f0aef8eda9e9d2f` |
| `ibm-plex-mono-600-latin.woff2` | IBM Plex Mono, semibold | 2.3 | https://fonts.gstatic.com/s/ibmplexmono/v23/-F6qfjptAgt5VM-kVkqdyU8n3vAOwlBFgg.woff2 | `cecb8f0bc58b996a828bc0a23e2814e4acec33f0f531adf565c0248e242061e1` |

**Trade-off.** The latin subset leaves out Greek, Cyrillic and Vietnamese. A
character outside it (say a Greek letter in a formula) is drawn with the fallback
font of the stack (Georgia, the system sans, the system monospace), never as a
missing box. To update: download again the same way, check the character map,
replace the files and this table.
