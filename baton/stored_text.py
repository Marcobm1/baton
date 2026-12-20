"""Translate English text that Baton stores, at the moment a page shows it.

Task messages ("Done: review the pull request.") and quota errors ("key not
valid (401)") are written in English: they also go to logs, the JSON API and
notifications, and tasks saved months ago must keep reading the same. The page
translates them here instead, fragment by fragment, so a message built from
several sentences ("Cancelled. Nothing had been created yet.") comes out whole.
Text that matches nothing (an exception's own words, a git error) is left as it
is.
"""

from __future__ import annotations

import re

# (English pattern, Spanish template). Templates use \1, \2 for the captured
# parts and {app} for the visible app name. Longer, more specific patterns go
# first: "Done: merged into X after a review by Y." before "Done: merged into X.".
_ES: list[tuple[str, str]] = [
    # Task queue and dependency chains.
    (r"Chain stopped because (\S+) was failed\.", r"Cadena detenida: \1 falló."),
    (r"Chain stopped because (\S+) was cancelled\.", r"Cadena detenida: \1 se canceló."),
    (r"Checklist item already completed while queued\.",
     "La tarea ya estaba marcada como hecha mientras esperaba en la cola."),
    (r"Waiting for a valid checklist: ", "Esperando una lista de tareas válida: "),
    (r"Waiting for the current project checklist\.", "Esperando la lista de tareas actual del proyecto."),
    (r"Waiting at an owner checkpoint\.", "Esperando un paso que te toca a ti."),
    (r"Checklist destination changed\. Cancel and queue again\.",
     "El repositorio de la tarea cambió. Cancélala y vuelve a ponerla en la cola."),
    (r"Waiting for checklist items: ", "Esperando a las tareas: "),
    (r"Waiting for predecessor runs to finish\.", "Esperando a que terminen las tareas anteriores."),
    (r"Waiting for predecessor pull requests to merge\.",
     "Esperando a que se fusionen las pull requests anteriores."),
    (r"Waiting for a predecessor run that a restart interrupted: continue it from its branch, "
     r"or cancel this task\.",
     "Esperando a una tarea anterior que un reinicio interrumpió: continúala desde su rama o cancela esta."),
    (r"(?:Baton|Huo) stopped while this task was running\.", "{app} se paró mientras esta tarea se ejecutaba."),
    (r"Resumed: waiting for checks\.", "Reanudada: esperando a las comprobaciones."),
    (r"Cancelled\. The pull request stays open on GitHub\.",
     "Cancelada. La pull request sigue abierta en GitHub."),
    (r"Cancelled while queued: it never started, so no worktree or branch was created\.",
     "Cancelada en la cola: no llegó a empezar, así que no se creó worktree ni rama."),
    # Results of a run.
    (r"Done: merged into (\S+) after a review by (.+?)\.", r"Hecha: fusionada en \1 tras la revisión de \2."),
    (r"Done: merged into (\S+?)\.", r"Hecha: fusionada en \1."),
    (r"Done: review the pull request\.", "Hecha: revisa la pull request."),
    (r"Done: the changes are on the local branch (\S+?)\.", r"Hecha: los cambios están en la rama local \1."),
    (r"Done in the folder itself: no branch or pull request\.", "Hecha en la propia carpeta: sin rama ni pull request."),
    (r"The agent finished without changing anything\.", "El agente terminó sin cambiar nada."),
    (r"Pull request left open for you: ", "Pull request abierta para ti: "),
    # GN-176: the automatic fix round after a real CI failure.
    (r"(?:Baton|Huo) queued one automatic fix round: task (\S+)\.",
     r"{app} puso en cola una ronda automática de arreglo: tarea \1."),
    (r"the automatic fix round failed on GitHub too", "la ronda automática de arreglo también falló en GitHub"),
    (r"The automatic fix round could not be queued: ", "No se pudo poner en cola la ronda automática de arreglo: "),
    (r"no automatic fix round: (.+?) has no quota left", r"sin ronda automática de arreglo: a \1 no le queda cuota"),
    (r"no automatic fix round: (.+?) is not available on this computer",
     r"sin ronda automática de arreglo: \1 no está disponible en este ordenador"),
    (r"Stopped because GPU temperature exceeded 85 °C\. Existing work was preserved\.",
     "Parada porque la GPU pasó de 85 °C. Lo ya hecho se conserva."),
    (r"The agent took longer than (\d+) minutes and was stopped\.", r"El agente tardó más de \1 minutos y se paró."),
    (r"The agent stopped with exit code (-?\d+); see the log\.",
     r"El agente se paró con el código de salida \1; mira el registro."),
    (r"Stopped after (\d+) minutes\.", r"Parada tras \1 minutos."),
    (r"Cancelled, but the clean-up failed: ", "Cancelada, pero la limpieza falló: "),
    (r"^Cancelled\.", "Cancelada."),
    (r"What the agent had already done stays in the folder\.", "Lo que el agente ya había hecho se queda en la carpeta."),
    (r"Files changed: not recorded: the folder is too large to list in time\.",
     "Archivos cambiados: sin anotar, la carpeta es demasiado grande para listarla a tiempo."),
    (r"Files changed: (\d+) created, (\d+) modified, (\d+) deleted\.",
     r"Archivos cambiados: \1 creados, \2 modificados, \3 borrados."),
    (r"Files changed: none\.", "Archivos cambiados: ninguno."),
    (r"This work folder is not available \(check BATON_WORK_FOLDERS\)\.",
     "Esta carpeta de trabajo no está disponible (revisa BATON_WORK_FOLDERS)."),
    (r"Only Claude Code, Codex and Gemini can work in a folder without a repository\.",
     "En una carpeta sin repositorio solo pueden trabajar Claude Code, Codex y Gemini."),
    # Clean-up after a cancel (worktree.discard_worktree).
    (r"Nothing had been created yet\.", "Aún no se había creado nada."),
    (r"The branch (\S+) is on GitHub, so the local branch was kept\.",
     r"La rama \1 está en GitHub, así que se conservó la rama local."),
    (r"The branch (\S+) could not be checked on GitHub, so the local branch was kept\.",
     r"No se pudo comprobar la rama \1 en GitHub, así que se conservó la rama local."),
    (r"The worktree could not be removed; delete it by hand: ", "No se pudo borrar el worktree; bórralo a mano: "),
    (r"Nothing was committed or pushed; the worktree and the local branch were removed\.",
     "No se hizo commit ni push; se borraron el worktree y la rama local."),
    (r"The worktree path could not be verified and was kept\.", "No se pudo verificar la ruta del worktree y se conservó."),
    # Quota readers (quotas.fetch_opencode_go, ping.*).
    (r"no answer \((\w+)\)", r"sin respuesta (\1)"),
    (r"unexpected answer", "respuesta inesperada"),
    (r"key not valid \(401\)", "clave no válida (401)"),
    (r"this key has no OpenCode Go subscription \(403\)", "esta clave no tiene suscripción a OpenCode Go (403)"),
    (r"blocked by opencode\.ai's firewall \(403\), not a key problem",
     "bloqueado por el cortafuegos de opencode.ai (403); no es un problema de la clave"),
    (r"Antigravity CLI \(agy\) not found \(install it or set BATON_AGY_BIN\)",
     "no se encuentra la CLI de Antigravity (agy): instálala o define BATON_AGY_BIN"),
    (r"could not run (agy|Codex|Claude Code): (\w+)", r"no se pudo ejecutar \1: \2"),
    (r"agy gave no Gemini quota \(exit code (-?\d+); logged in with Google\?\)",
     r"agy no dio la cuota de Gemini (código de salida \1; ¿has iniciado sesión con Google?)"),
    (r"Claude Code CLI not found \(install it or set BATON_CLAUDE_BIN\)",
     "no se encuentra la CLI de Claude Code: instálala o define BATON_CLAUDE_BIN"),
    (r"Claude Code answered without rate-limit data \(not logged in to a plan\?\)",
     "Claude Code respondió sin datos de límites (¿sin sesión en un plan?)"),
    (r"Codex CLI not found \(set BATON_CODEX_BIN\)", "no se encuentra la CLI de Codex (define BATON_CODEX_BIN)"),
    (r"codex exited with (-?\d+)", r"codex terminó con el código \1"),
    (r"^ok$", "bien"),
]

_TABLES = {"es": [(re.compile(pattern), template) for pattern, template in _ES]}


def localize(text: str, lang: str, app: str = "") -> str:
    """`text` in `lang`, for the fragments Baton knows; the rest unchanged."""
    table = _TABLES.get(lang)
    if not text or not table:
        return text or ""
    for pattern, template in table:
        # expand() fills \1 from the match; {app} is put in afterwards so a
        # title with a backslash cannot be read as a group reference.
        text = pattern.sub(lambda m, tpl=template: m.expand(tpl).replace("{app}", app), text)
    return text
