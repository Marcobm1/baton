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

Huo uses Inter (since HX-30; Poppins until then); Learn also Lora (reading and headings) and IBM Plex Mono (code)
([learn-redesign.md](learn-redesign.md#type)). All three are under the SIL Open Font
License 1.1; the licence texts are next to the files in `baton/static/fonts/`
(`Inter-OFL.txt`, `Lora-OFL.txt`, `IBMPlexMono-OFL.txt`; the last two from
`https://github.com/google/fonts/tree/main/ofl/<family>/OFL.txt`). No font CDN: the
pages load them from Huo itself.

**Source.** Google Fonts, which builds and serves these families from their own
projects (cyrealtype/Lora-Cyrillic, IBM/plex); Inter comes from the npm package
`@fontsource-variable/inter` 5.3.2 (rsms/inter). Each Google file is the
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
| `inter-latin.woff2` | Inter, normal, 100-900 | 5.3.2 (package) | https://registry.npmjs.org/@fontsource-variable/inter/-/inter-5.3.2.tgz, `files/inter-latin-wght-normal.woff2` | `7607354f1c7c3affaa83d5efbc70b35528d5f4a9d2976f5537c21a5ffc9caa90` |
| `ibm-plex-mono-400-latin.woff2` | IBM Plex Mono, regular | 2.3 | https://fonts.gstatic.com/s/ibmplexmono/v23/-F63fjptAgt5VM-kVkqdyU8n1i8q1w.woff2 | `7ced53420784c93cecccb7c27237594f0e41e5a7990581565f0aef8eda9e9d2f` |
| `ibm-plex-mono-600-latin.woff2` | IBM Plex Mono, semibold | 2.3 | https://fonts.gstatic.com/s/ibmplexmono/v23/-F6qfjptAgt5VM-kVkqdyU8n3vAOwlBFgg.woff2 | `cecb8f0bc58b996a828bc0a23e2814e4acec33f0f531adf565c0248e242061e1` |

**Trade-off.** The latin subset leaves out Greek, Cyrillic and Vietnamese. A
character outside it (say a Greek letter in a formula) is drawn with the fallback
font of the stack (Georgia, the system sans, the system monospace), never as a
missing box. To update: download again the same way, check the character map,
replace the files and this table.

## Icons (HX-30, 2026-12-22)

The shapes in `static/icons.js` and in the `icon()` macro of `base.html` are Lucide's
(`lucide-static` 1.94.0 from npm, tarball sha256 `87657154b89374c1d11842cfe2e86f128d5a0991ef28324e6442d8b1ec8fe124`),
ISC licence, some of them from Feather (MIT): `static/icons-LICENSE.txt`. Only the shapes of
the icons Huo uses are copied, as text; nothing is loaded from elsewhere. Until then they
were drawn for Huo. To add one: copy the contents of its `<svg>` to both files under Huo's
own name (`tests/test_copy_cleanup.py` compares them).

## xterm.js for the terminal (HX-23, 2026-12-21)

The chat's terminal is drawn by [xterm.js](https://github.com/xtermjs/xterm.js) (MIT, the text is
in `baton/static/xterm-LICENSE.txt`), the one VS Code uses. T3 Code draws its own with another
engine; writing one is not worth it. Five files of the published npm packages, unchanged, loaded
only when a terminal opens (390 KB, no CDN). `tests/test_hx23_terminal.py` checks the hashes.

| File | npm package | File in the package | sha256 |
|---|---|---|---|
| `xterm-6.0.0.mjs` | `@xterm/xterm@6.0.0` | `lib/xterm.mjs` | `b336ec65a086c056d4804b3d4c2347da5663d3f23c3f25be866467bd8857ad59` |
| `xterm-6.0.0.css` | `@xterm/xterm@6.0.0` | `css/xterm.css` | `854a7c0fb70e8b1a083c16797ab827299fb18744f5ad34f227b48337e33293c6` |
| `xterm-addon-fit-0.11.0.mjs` | `@xterm/addon-fit@0.11.0` | `lib/addon-fit.mjs` | `2d87e1bddc73be9111de8beee5370c3bb7aac9c94e18e6f245f02ca741ef1769` |
| `xterm-addon-web-links-0.12.0.mjs` | `@xterm/addon-web-links@0.12.0` | `lib/addon-web-links.mjs` | `cce9cc1905c4d369dfa70ef0ed1eea12700754818a6c480d1fd94895dddd1a25` |
| `xterm-addon-search-0.16.0.mjs` (HX-71) | `@xterm/addon-search@0.16.0` | `lib/addon-search.mjs` | `3ea90162233f867b938cd29b8ad98f589643436bbb5445bd11b825dc99ff0c04` |

The four packages are of one release (2025-12-22): an add-on goes with its xterm.js. To update:
`npm pack` the new versions, copy the same files under their new names, change them in
`workbench-terminal.js` and here.

## Mermaid for the diagrams of an answer (HX-42, 2026-12-22)

[Mermaid](https://github.com/mermaid-js/mermaid) (MIT, `baton/static/mermaid-LICENSE.txt`) turns the
text of a diagram into a drawing; T3 Code uses it too. One file of the published npm package,
unchanged: 2.7 MB (0.9 MB as it travels), loaded only when an answer has a diagram near the screen,
and kept by the browser. `tests/test_hx42_diagrams.py` checks the hash.

| File | npm package | File in the package | sha256 |
|---|---|---|---|
| `mermaid-13.0.0.min.js` | `mermaid@13.0.0` | `dist/mermaid.min.js` | `bf855332d909c8a5ec994c173e012110dea009ff1fc5d562cd736a76d4971bc5` |

The text is an agent's, so Mermaid runs in a frame without origin whose policy lets it load Huo's two
scripts and nothing else, and the page shows the result as an image. To update: `npm pack mermaid@X`,
copy the file under its new name, change it in `templates/diagram_frame.html` and here, and run the tests.

## KaTeX for formulas (HX-63, 2026-12-22)

[KaTeX](https://github.com/KaTeX/KaTeX) (MIT, `baton/static/katex-LICENSE.txt`) turns the TeX of an answer or a
lesson into a drawn formula, with its MathML beside it for a screen reader. T3 Code uses it too. Files of the
published npm package, unchanged, loaded with the first formula of a page and kept by the browser: 273 KB of
script and 25 KB of styles, then only the letters a formula uses (20 files, 260 KB in all, some 60 KB for an
ordinary one). `tests/test_hx63_visuals.py` checks the hashes.

| File | npm package | File in the package | sha256 |
|---|---|---|---|
| `katex-0.19.1.min.js` | `katex@0.19.1` | `dist/katex.min.js` | `fa140498b8cfc8302cbe5e7cb1bdbc1f952bc38b3fa258ede09e73edbf9a74bc` |
| `katex-0.19.1.min.css` | `katex@0.19.1` | `dist/katex.min.css` | `00e0b094171b07f58422075f469b4feac2b2f7bce1aeec943c08da4d697f4dcf` |
| `fonts/KaTeX_*.woff2` | `katex@0.19.1` | `dist/fonts/*.woff2`, all 20, one after another by name | `828407d84173ee0cab8a07f900dc1fe257f9f19fd77cfef835aa9772443677a8` |

Temml (MIT, 169 KB) writes only MathML and was the other choice. The browser then draws it with a mathematical
font of the device, which Windows has and Android does not, so the same formula would look wrong on the phone or need
a font as big as KaTeX's. To update: `npm pack katex@X`, copy the same files, change their names in
`static/maths.js` and here, and run the tests.

**pywinpty 3.1.2** (MIT), only on Windows, is how Python opens a pseudo-terminal there (ConPTY);
Jupyter and Spyder use it. It ships Microsoft's `OpenConsole.exe` and `conpty.dll`. Linux and
macOS need nothing: Python has `pty`.
