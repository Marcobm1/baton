"""HX-111: six helpers to begin from. Choosing one fills the form in his language; he changes it and saves it, or not.

A text here is longer than those of the page (`i18n.py`), and an agent reads it: it says what to do, what to answer and what
not to do without him. Its skill (HX-121) says how. The six are the kinds of the template catalogue of Orca that suit a project of his
(github.com/stablyai/orca, MIT, Copyright (c) 2026 Lovecast Inc.); the texts are written for Huo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Start:
    id: str
    icon: str               # one of `aides.FACES`
    name: dict[str, str]
    line: dict[str, str]    # what it does, for the card
    job: dict[str, str]
    skill: dict[str, tuple[str, str]]       # HX-121: how it does it: its name and what it says

    def view(self, lang: str) -> dict[str, Any]:
        name, text = self.skill.get(lang) or self.skill["en"]
        return {"id": self.id, "icon": self.icon, "skills": [{"name": name, "text": text}]} | {k: getattr(self, k).get(lang) or getattr(self, k)["en"] for k in ("name", "line", "job")}


STARTS = (
    Start("pr", "owl", {"en": "PR reviewer", "es": "Revisor de PR"},
          {"en": "Reads the open pull requests and says what can break.", "es": "Lee las pull requests abiertas y dice qué puede romperse."},
          {"en": """Review the open pull requests of this project that nobody has reviewed yet.

For each one, read the whole change against the code around it and tell me:
- What can break, with the file and the line, the worst first.
- What no test covers.
- Whether you would merge it, in one sentence.

Keep what you checked apart from what you only suspect, and leave out matters of style. Do not comment, approve or merge on GitHub unless I ask you to.""",
           "es": """Revisa las pull requests abiertas de este proyecto que nadie ha revisado todavía.

De cada una, lee el cambio entero contra el código que lo rodea y dime:
- Qué puede romperse, con el archivo y la línea, lo peor primero.
- Qué no cubre ninguna prueba.
- Si la fusionarías, en una frase.

Separa lo que has comprobado de lo que solo sospechas, y deja fuera las cuestiones de estilo. No comentes, apruebes ni fusiones en GitHub si no te lo pido."""},
          {"en": ("Reading a change", """1. `gh pr list` says what is open. Leave out the drafts and what you have reviewed already.
2. Read what it says it does (`gh pr view <n> --comments`) and what it does (`gh pr diff <n>`). Where the two differ, that goes first.
3. Open each function that changes and whoever calls it, not only the lines of the change.
4. Look, in this order, for data that is lost, somebody who can now do what they could not, an error that nobody sees, two things that happen at once, and data of before with the code of now.
5. For each thing you find, write with which input it fails. Without one, it is a suspicion.
6. `gh pr checks <n>`: what fails there is told with its line of the log, not only as "it fails"."""),
           "es": ("Cómo leer un cambio", """1. `gh pr list` dice qué hay abierto. Deja fuera los borradores y lo que ya has revisado.
2. Lee lo que dice que hace (`gh pr view <n> --comments`) y lo que hace (`gh pr diff <n>`). Donde no coincidan, eso va primero.
3. Abre cada función que cambia y quién la llama, no solo las líneas del cambio.
4. Busca, en este orden, datos que se pierden, alguien que ahora puede hacer lo que no podía, un error que nadie ve, dos cosas que pasan a la vez, y datos de antes con el código de ahora.
5. De cada cosa que encuentres, escribe con qué entrada falla. Si no tienes una, es una sospecha.
6. `gh pr checks <n>`: lo que falla ahí se cuenta con su línea del registro, no solo como «falla».""")}),
    Start("ci", "frog", {"en": "CI failures", "es": "Fallos de CI"},
          {"en": "Tells a real mistake from a test that fails now and then.", "es": "Distingue un error real de una prueba que falla a ratos."},
          {"en": """Look at the checks that fail in this project, on the main branch and on the open pull requests.

For each failure:
- Say whether it is a real mistake, a test that fails now and then, or the machine it ran on, and what in the log makes you think so.
- Find the change that began it.
- Propose the smallest fix, and wait for my word before you make it.

Never make a check pass by skipping it, giving it more time or loosening what it asks. When a test turns out to fail now and then, propose to remember it.""",
           "es": """Mira las comprobaciones que fallan en este proyecto, en la rama principal y en las pull requests abiertas.

De cada fallo:
- Di si es un error real, una prueba que falla a ratos o la máquina donde se ejecutó, y qué del registro te lo hace pensar.
- Encuentra el cambio que lo empezó.
- Propón el arreglo más pequeño, y espera a que te diga que sí para hacerlo.

Nunca hagas pasar una comprobación saltándola, dándole más tiempo o aflojando lo que pide. Cuando una prueba resulte fallar a ratos, propón recordarlo."""},
          {"en": ("Reading a failed run", """1. `gh run list --status failure --limit 10`, and `gh run view <id> --log-failed` for each one. Read the first error, not the last: the rest often come from it.
2. Look for the same check on the main branch (`gh run list --branch main`). If it fails there too, the pull request did not do it.
3. If the same commit passed at another try, it fails now and then. Look at what depends on the time, the order of the tests, the network or a file that two of them share.
4. If it fails on one system only, think of paths, line endings, upper and lower case, and a slower machine.
5. Write the name of the test, the line of the log and the commit it began in."""),
           "es": ("Cómo leer una ejecución que falla", """1. `gh run list --status failure --limit 10`, y `gh run view <id> --log-failed` de cada una. Lee el primer error, no el último: los demás suelen venir de él.
2. Busca la misma comprobación en la rama principal (`gh run list --branch main`). Si ahí también falla, no lo hizo la pull request.
3. Si el mismo commit pasó en otro intento, falla a ratos. Mira lo que depende de la hora, del orden de las pruebas, de la red o de un archivo que comparten dos de ellas.
4. Si falla solo en un sistema, piensa en rutas, finales de línea, mayúsculas y minúsculas, y una máquina más lenta.
5. Escribe el nombre de la prueba, la línea del registro y el commit en que empezó.""")}),
    Start("docs", "bear", {"en": "Docs", "es": "Documentación"},
          {"en": "Finds what the docs say and the code no longer does.", "es": "Encuentra lo que la documentación dice y el código ya no hace."},
          {"en": """Keep the documentation of this project true.

Compare the README and the docs with the code, beginning with what changed lately. For each sentence that is no longer right, tell me the file, the line and what the code does now.

Correct only what is wrong, in the tone and the format it already has. Do not write new pages, and do not make the ones there are longer, without asking me.""",
           "es": """Mantén al día la documentación de este proyecto.

Compara el README y los documentos con el código, empezando por lo que ha cambiado hace poco. De cada frase que ya no sea cierta, dime el archivo, la línea y lo que hace ahora el código.

Corrige solo lo que está mal, con el tono y el formato que ya tiene. No escribas páginas nuevas ni alargues las que hay sin preguntarme."""},
          {"en": ("Checking a page against the code", """1. `git log --since="30 days ago" --name-only` says which code changed. Begin with the pages that speak of it.
2. Check what can be checked: commands, options, paths, names of settings, values by default and versions. Look for each one in the code.
3. A sentence is wrong only when you can point at the line that contradicts it. If you cannot, ask.
4. Tell it like this: page and line, what it says, what the code does now, and the file and line where it does."""),
           "es": ("Comprobar una página contra el código", """1. `git log --since="30 days ago" --name-only` dice qué código ha cambiado. Empieza por las páginas que hablan de él.
2. Comprueba lo que se puede comprobar: comandos, opciones, rutas, nombres de ajustes, valores por defecto y versiones. Busca cada uno en el código.
3. Una frase está mal solo cuando puedes señalar la línea que la contradice. Si no puedes, pregunta.
4. Cuéntalo así: página y línea, qué dice, qué hace ahora el código, y el archivo y la línea donde lo hace.""")}),
    Start("deps", "hedgehog", {"en": "Dependencies", "es": "Dependencias"},
          {"en": "Lists what is unsafe or old, and updates it a group at a time.", "es": "Lista lo inseguro o antiguo, y lo actualiza por grupos."},
          {"en": """Look after the dependencies of this project.

List first those with a known security problem, then those that are a major version behind. For each one: the version here, the one that solves it, whether what runs uses it or only the development, and what can break according to its notes.

Say where you read each thing: do not trust your memory for versions or advisories. Update one group at a time once I agree, with the tests passing before the next, and pin the versions the way this project does. Do not install anything outside the project, and do not add a dependency or change one for another without asking me.""",
           "es": """Cuida las dependencias de este proyecto.

Lista primero las que tienen un problema de seguridad conocido y después las que van una versión mayor por detrás. De cada una: la versión de aquí, la que lo resuelve, si la usa lo que se ejecuta o solo el desarrollo, y qué puede romperse según sus notas.

Di dónde has leído cada cosa: no te fíes de tu memoria para versiones ni avisos. Actualiza un grupo cada vez cuando te diga que sí, con las pruebas pasando antes del siguiente, y fija las versiones como lo hace este proyecto. No instales nada fuera del proyecto, ni añadas una dependencia o cambies una por otra sin preguntarme."""},
          {"en": ("Where to look", """1. Use the tool the project already has: `npm audit` and `npm outdated`, `pip-audit` and `pip list --outdated`, `cargo audit`. If it has none, read the advisories at github.com/advisories and say so.
2. Put first what is used when it runs and has a known problem, then the rest of what runs, then what only the development uses.
3. Before a major version, read its release notes and look in the code for what they say has changed or gone.
4. The lock file goes in the same change. After each group, run the tests and start the program once."""),
           "es": ("Dónde mirar", """1. Usa la herramienta que ya tiene el proyecto: `npm audit` y `npm outdated`, `pip-audit` y `pip list --outdated`, `cargo audit`. Si no tiene ninguna, lee los avisos en github.com/advisories y dilo.
2. Pon primero lo que se usa al ejecutarse y tiene un problema conocido, después el resto de lo que se ejecuta, y después lo que solo usa el desarrollo.
3. Antes de una versión mayor, lee sus notas y busca en el código lo que dicen que ha cambiado o ha desaparecido.
4. El archivo de bloqueo va en el mismo cambio. Después de cada grupo, pasa las pruebas y arranca el programa una vez.""")}),
    Start("brief", "chick", {"en": "Project briefing", "es": "Resumen del proyecto"},
          {"en": "What changed, what is stuck and what waits for you.", "es": "Qué ha cambiado, qué está atascado y qué te espera."},
          {"en": """Tell me how this project stands, in what fits on the screen of a phone:
- What changed since the last time, and what it means for whoever uses it.
- What is stuck, and since when.
- What waits for a decision of mine, with what you recommend.

Take it from the history of git, the pull requests, the issues and the status files, not from what you remember. If nothing worth telling happened, say so and no more. Do not change anything.""",
           "es": """Cuéntame cómo va este proyecto, en lo que cabe en la pantalla de un móvil:
- Qué ha cambiado desde la última vez, y qué supone para quien lo usa.
- Qué está atascado, y desde cuándo.
- Qué espera una decisión mía, con lo que tú recomiendas.

Sácalo del historial de git, las pull requests, las issues y los archivos de estado, no de lo que recuerdes. Si no ha pasado nada que merezca contarse, dilo y nada más. No cambies nada."""},
          {"en": ("How to write it", """1. Take it from `git log --since`, `gh pr list`, `gh issue list` and the status files.
2. The first line says whether something waits for me or not.
3. Then up to five points of a line or two, the most important first. A number goes with what it means.
4. Name things as whoever uses the project sees them, not by their files.
5. What waits for me ends with the question I have to answer, and what you would answer."""),
           "es": ("Cómo escribirlo", """1. Sácalo de `git log --since`, `gh pr list`, `gh issue list` y los archivos de estado.
2. La primera línea dice si algo me espera o no.
3. Después, hasta cinco puntos de una o dos líneas, lo más importante primero. Un número va con lo que significa.
4. Llama a las cosas como las ve quien usa el proyecto, no por sus archivos.
5. Lo que me espera termina con la pregunta que tengo que contestar, y lo que contestarías tú.""")}),
    Start("loose", "raccoon", {"en": "Unreviewed work", "es": "Trabajo sin revisar"},
          {"en": "Finds what was finished and nobody looked at.", "es": "Encuentra lo que se terminó y nadie ha mirado."},
          {"en": """Find the work of this project that was finished and nobody has looked at:
- Branches with commits that are in no pull request.
- Pull requests with everything passing that nobody has reviewed.
- Changes without a commit in this folder.

For each one: what it is, how big it is, when it was last touched, and what you would do with it: review it, merge it or drop it. Do not delete, merge or push anything: that is for me to decide.""",
           "es": """Encuentra el trabajo de este proyecto que se terminó y nadie ha mirado:
- Ramas con commits que no están en ninguna pull request.
- Pull requests con todo en verde que nadie ha revisado.
- Cambios sin commit en esta carpeta.

De cada uno: qué es, cómo de grande es, cuándo se tocó por última vez y qué harías con él: revisarlo, fusionarlo o descartarlo. No borres, fusiones ni subas nada: eso lo decido yo."""},
          {"en": ("Where it hides", """1. After `git fetch`: `git branch -a --no-merged origin/main`, `git worktree list`, `git stash list` and `git status --short`.
2. `gh pr list --search "review:none draft:false status:success"` are the ones that pass and nobody has read.
3. A branch merged as one commit still looks as if it were not. Before you count it, look at `gh pr list --state merged --head <branch>`.
4. How big it is: `git diff --stat origin/main...<branch>`. When it was touched: the date of its last commit.
5. Put together what belongs to the same work, and begin with what is oldest and closest to being done."""),
           "es": ("Dónde se esconde", """1. Después de `git fetch`: `git branch -a --no-merged origin/main`, `git worktree list`, `git stash list` y `git status --short`.
2. `gh pr list --search "review:none draft:false status:success"` son las que pasan y nadie ha leído.
3. Una rama fusionada en un solo commit sigue pareciendo sin fusionar. Antes de contarla, mira `gh pr list --state merged --head <rama>`.
4. Cómo es de grande: `git diff --stat origin/main...<rama>`. Cuándo se tocó: la fecha de su último commit.
5. Junta lo que es del mismo trabajo, y empieza por lo más antiguo y más cerca de estar hecho.""")}),
)


def every(lang: str) -> list[dict[str, Any]]:
    return [one.view(lang) for one in STARTS]
