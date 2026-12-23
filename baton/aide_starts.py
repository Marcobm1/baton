"""HX-111: six helpers to begin from. Choosing one fills the form in his language; he changes it and saves it, or not.

A text here is longer than those of the page (`i18n.py`), and an agent reads it: it says what to do, what to answer and what
not to do without him. The six are the kinds of the template catalogue of Orca that suit a project of his
(github.com/stablyai/orca, MIT, Copyright (c) 2026 Lovecast Inc.); the texts are written for Huo.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Start:
    id: str
    icon: str               # one of `aides.ICONS`
    name: dict[str, str]
    line: dict[str, str]    # what it does, for the card
    job: dict[str, str]

    def view(self, lang: str) -> dict[str, str]:
        return {"id": self.id, "icon": self.icon} | {k: getattr(self, k).get(lang) or getattr(self, k)["en"] for k in ("name", "line", "job")}


STARTS = (
    Start("pr", "pr", {"en": "PR reviewer", "es": "Revisor de PR"},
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

Separa lo que has comprobado de lo que solo sospechas, y deja fuera las cuestiones de estilo. No comentes, apruebes ni fusiones en GitHub si no te lo pido."""}),
    Start("ci", "activity", {"en": "CI failures", "es": "Fallos de CI"},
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

Nunca hagas pasar una comprobación saltándola, dándole más tiempo o aflojando lo que pide. Cuando una prueba resulte fallar a ratos, propón recordarlo."""}),
    Start("docs", "book", {"en": "Docs", "es": "Documentación"},
          {"en": "Finds what the docs say and the code no longer does.", "es": "Encuentra lo que la documentación dice y el código ya no hace."},
          {"en": """Keep the documentation of this project true.

Compare the README and the docs with the code, beginning with what changed lately. For each sentence that is no longer right, tell me the file, the line and what the code does now.

Correct only what is wrong, in the tone and the format it already has. Do not write new pages, and do not make the ones there are longer, without asking me.""",
           "es": """Mantén al día la documentación de este proyecto.

Compara el README y los documentos con el código, empezando por lo que ha cambiado hace poco. De cada frase que ya no sea cierta, dime el archivo, la línea y lo que hace ahora el código.

Corrige solo lo que está mal, con el tono y el formato que ya tiene. No escribas páginas nuevas ni alargues las que hay sin preguntarme."""}),
    Start("deps", "shield", {"en": "Dependencies", "es": "Dependencias"},
          {"en": "Lists what is unsafe or old, and updates it a group at a time.", "es": "Lista lo inseguro o antiguo, y lo actualiza por grupos."},
          {"en": """Look after the dependencies of this project.

List first those with a known security problem, then those that are a major version behind. For each one: the version here, the one that solves it, whether what runs uses it or only the development, and what can break according to its notes.

Say where you read each thing: do not trust your memory for versions or advisories. Update one group at a time once I agree, with the tests passing before the next, and pin the versions the way this project does. Do not install anything outside the project, and do not add a dependency or change one for another without asking me.""",
           "es": """Cuida las dependencias de este proyecto.

Lista primero las que tienen un problema de seguridad conocido y después las que van una versión mayor por detrás. De cada una: la versión de aquí, la que lo resuelve, si la usa lo que se ejecuta o solo el desarrollo, y qué puede romperse según sus notas.

Di dónde has leído cada cosa: no te fíes de tu memoria para versiones ni avisos. Actualiza un grupo cada vez cuando te diga que sí, con las pruebas pasando antes del siguiente, y fija las versiones como lo hace este proyecto. No instales nada fuera del proyecto, ni añadas una dependencia o cambies una por otra sin preguntarme."""}),
    Start("brief", "chart", {"en": "Project briefing", "es": "Resumen del proyecto"},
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

Sácalo del historial de git, las pull requests, las issues y los archivos de estado, no de lo que recuerdes. Si no ha pasado nada que merezca contarse, dilo y nada más. No cambies nada."""}),
    Start("loose", "search", {"en": "Unreviewed work", "es": "Trabajo sin revisar"},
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

De cada uno: qué es, cómo de grande es, cuándo se tocó por última vez y qué harías con él: revisarlo, fusionarlo o descartarlo. No borres, fusiones ni subas nada: eso lo decido yo."""}),
)


def every(lang: str) -> list[dict[str, str]]:
    return [one.view(lang) for one in STARTS]
