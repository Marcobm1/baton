"""CI check waiting, AI code review, and PR auto-merge pipeline."""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable

from .agents import AGENTS, REVIEW_PROMPT, REVIEWED_AGENTS, extract_summary, review_start_note
from .git_lock import GitLockTimeout
from .github import GitHubError, through_blips
from .ping import _NO_WINDOW, agent_env
from .proc import attach_job, close_job, kill_tree
from .ranking import Ranking, parse_rating, review_verdict
from .status_merge import STATUS_FILES, MapMergeError, clashing_ids, merge_status
from . import map_fit, own_settings, task_plan
from .task_models import catalog
from .task_store import Cancelled, ChecksFailed, LeftOpen, Task, pr_number


def resolve_reviewer_model(
    review_models: dict[str, tuple[str, str]],
    reviewer: str,
    *,
    catalog_fn: Callable[[str], dict] = catalog,
) -> tuple[str, str]:
    """The configured model and effort for a reviewer, if its CLI lists them.

    A model the CLI doesn't list (a typo, or one the account can't use)
    would make the review fail and leave the PR open, so it falls back to
    the CLI default instead; an unknown effort is dropped the same way.
    """
    model, effort = review_models.get(reviewer, ("", ""))
    if not model and not effort:
        return "", ""
    options = catalog_fn(reviewer)
    if not options:                 # the list could not be read: trust the setting
        return model, effort
    if model and model not in options:
        return "", ""
    if not model:
        return "", effort
    return model, effort if effort in options[model]["efforts"] else ""


def pick_reviewer(
    availability: dict[str, str],
    quota_left: Callable[[str], float | None] | None,
) -> str:
    """Claude Code reviews OpenCode and local-AI work (Opus, medium effort
    unless BATON_REVIEW_CLAUDE_* say otherwise). Without it, or without
    quota left in its 5-hour window, the pull request stays open."""
    if availability.get("claude-code", "missing"):
        raise LeftOpen("Claude Code is not available to review the work")
    left = quota_left("claude-code") if quota_left else None
    if left is not None and left <= 0:
        raise LeftOpen("Claude Code has no quota left to review the work")
    return "claude-code"


_PR_TRIGGER = re.compile(r"(?<![\w-])pull_request(?![\w-])")


def expects_pr_checks(wt: Path) -> bool:
    """True when a workflow in the branch runs on pull requests (GN-177).

    Then the absence of checks only means GitHub has not started them yet (its
    queue can take minutes); it never means "no tests" (#287 and #288 merged
    untested that way on 2026-12-07)."""
    folder = wt / ".github" / "workflows"
    try:
        files = sorted(p for p in folder.iterdir() if p.suffix in (".yml", ".yaml"))
    except OSError:
        return False
    for path in files:
        try:
            if _PR_TRIGGER.search(path.read_text(encoding="utf-8", errors="replace")):
                return True
        except OSError:
            continue
    return False


def wait_for_tests(runner, task: Task, sha: str, step, *, must_exist: bool = False,
                   expects_ci: bool = False) -> str:
    """'passed', or 'none' if the repository runs no tests on GitHub.

    With ``expects_ci`` (the repository has a pull-request workflow) it never
    returns 'none': it waits for the checks until ``ci_timeout``."""
    step(f"Waiting for the repository's tests on GitHub ({sha[:7]})")
    start = time.monotonic()
    cancel_ev = runner._cancel_events.get(task.id)
    flaky = getattr(runner, "flaky", None)
    can_rerun = (flaky is not None and callable(getattr(runner.github, "rerun_failed_jobs", None))
                 and not flaky.retried(task.repo, sha))
    rerun: dict | None = None        # what the one re-run (GN-173) found, once asked
    stale: set[str] = set()          # failed check runs the re-run replaces
    blipped: list[str] = []

    def read_checks():
        runner._check_cancelled(task)
        return runner.github.checks(task.repo, sha)

    def note(text: str) -> None:
        blipped.append(text)
        step(text)

    while True:
        # TL-05: a 502, a timeout or a rate limit is retried (15, 30, 60 s) before it
        # ends the wait; time GitHub kept background reads paused does not count.
        c, paused = through_blips(read_checks, lambda s: _sleep(cancel_ev, s), runner.ci_poll,
                                  note=note, rate=getattr(runner.github, "rate", None))
        start += paused
        if blipped:
            blipped.clear()
            step(f"Waiting for the repository's tests on GitHub ({sha[:7]})")
        waited = time.monotonic() - start
        failed, pending = c["failed"], c["pending"]
        ids = set(c.get("failed_ids") or ())
        if rerun is not None and failed and ids <= stale and len(ids) == len(failed):
            failed, pending = [], [*pending, *failed]   # the new attempt has not shown up yet
        if failed:
            failing = sorted(set(failed))
            names = ", ".join(failing[:5])
            if rerun is not None:
                raise ChecksFailed(f"the tests failed on GitHub again after a re-run: {names}",
                                   sha=sha, names=failing)
            # Only check runs (not old commit statuses) can be re-run, once per commit.
            if can_rerun and ids and len(ids) == len(failed) and waited < runner.ci_timeout:
                if pending:     # GitHub re-runs a workflow only once all its jobs have finished
                    _pause(runner, cancel_ev)
                    continue
                rerun = _rerun_once(runner, task, sha, names, step)
                if rerun is not None:
                    stale = ids
                    _pause(runner, cancel_ev)
                    continue
            raise ChecksFailed("the tests failed on GitHub: " + names, sha=sha, names=failing)
        if not pending and c["passed"]:
            if rerun is not None:
                _record_flake(runner, task, sha, rerun, step)
                return "passed"
            step("Tests passed on GitHub")
            return "passed"
        if not pending and not c["passed"] and waited >= runner.ci_grace:
            if must_exist:
                raise LeftOpen("the tests did not run on GitHub for the review's fixes")
            if not expects_ci:
                step("This repository runs no tests on GitHub")
                return "none"
        if waited >= runner.ci_timeout:
            if not pending and not c["passed"]:
                raise LeftOpen(f"the tests had not started on GitHub after {runner.ci_timeout // 60} minutes")
            raise LeftOpen(f"the tests were still running after {runner.ci_timeout // 60} minutes")
        _pause(runner, cancel_ev)


def _pause(runner, cancel_ev) -> None:
    _sleep(cancel_ev, runner.ci_poll)


def _sleep(cancel_ev, seconds: float) -> None:
    """Wait, waking at once when the task is cancelled."""
    if cancel_ev is not None:
        cancel_ev.wait(seconds)
    else:
        time.sleep(seconds)


def _rerun_once(runner, task: Task, sha: str, names: str, step) -> dict | None:
    """Ask GitHub to re-run the failed jobs on `sha`, once per commit (GN-173).

    None when this commit was already re-run (also before a restart), or when
    GitHub refuses (e.g. a token without "Actions: write"): the failure stands."""
    if runner.flaky.retried(task.repo, sha):
        return None
    try:
        found = runner.github.rerun_failed_jobs(task.repo, sha)
    except Exception as exc:  # the failure stands; the log says why there was no re-run
        runner._log(task, f"!! Could not re-run the failed jobs ({type(exc).__name__}): {str(exc)[:200]}")
        return None
    runner.flaky.mark_retried(task.repo, sha)
    if not found.get("runs"):
        return None
    step(f"Tests failed on GitHub ({names}); re-running the failed jobs once")
    return found


def _record_flake(runner, task: Task, sha: str, rerun: dict, step) -> None:
    """The re-run passed: the failure was chance. Record it so someone fixes it."""
    names = list(rerun.get("tests") or rerun.get("jobs") or ["(unknown job)"])
    step("Tests passed on GitHub after one re-run; flaky: " + ", ".join(names[:5]))
    try:
        entry = runner.flaky.record(task.repo, sha, names, task_id=task.id, pr_url=task.pr_url)
    except OSError as exc:
        runner._log(task, f"!! Could not record the flaky tests ({type(exc).__name__})")
        return
    hook = getattr(runner, "on_flaky", None)
    if hook is not None:
        try:
            hook(entry)
        except Exception as exc:  # the merge goes on without the phone line
            runner._log(task, f"!! Could not send the flaky-test notice ({type(exc).__name__})")


def run_review(
    runner,
    task: Task,
    repo_dir: Path,
    wt: Path,
    reviewer: str,
    number: int,
    ident: list[str],
    step,
) -> str:
    """Run the reviewer in the task's worktree; returns the commit to merge."""
    task.reviewer = reviewer
    model, effort = runner.reviewer_model(reviewer)
    task.reviewer_model, task.reviewer_effort = model, effort  # saved by step() below
    setup = " · ".join(x for x in (model, effort) if x)
    step(f"Review by {AGENTS[reviewer]}{f' ({setup})' if setup else ''}…")
    rtask = replace(task, agent=reviewer, model=model, effort=effort)
    prompt = REVIEW_PROMPT.format(author=AGENTS.get(task.agent, task.agent), repo=task.repo,
                                  branch=task.branch, base=task.base, title=task.title,
                                  start_note=review_start_note(task),
                                  details=task.details or "(no more details)")
    # AO-07: the plan the owner approved, and where the work departs from it.
    prompt += task_plan.review_note(task)
    if task.agent in REVIEWED_AGENTS:
        prompt += (
            "\nAfter the marked review, rate the original delivery before your fixes. "
            "Put BATON_RATING_BEGIN and BATON_RATING_END on separate lines around one JSON "
            "object. Use integer scores from 1 to 10 for fulfillment (request covered), "
            "correctness (as delivered), and rework (10 means no fixes needed). "
            "Include a brief nonempty comment (at most 500 characters). "
            "Use exactly the keys fulfillment, correctness, rework and comment.\n"
        )
    log_path = runner.store.log_path(task.id)
    start = log_path.stat().st_size if log_path.exists() else 0
    group = {} if os.name == "nt" else {"start_new_session": True}
    with (open(log_path, "a", encoding="utf-8") as log,
          Ranking(runner.store.dir).worktree_env(agent_env(), wt, reviewer) as env):
        with runner._lock:
            if task.id in runner._cancelled:
                raise Cancelled()
            # The reviewer reads work by a less trusted model: limited mode.
            proc = subprocess.Popen(runner._agent_cmd(rtask, wt, restricted=True),
                                    stdin=subprocess.PIPE, stdout=log,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", cwd=str(wt), env=env, **group,
                                    **_NO_WINDOW)
            attach_job(proc)
            runner._procs[task.id] = proc
        try:
            proc.communicate(input=prompt, timeout=runner.timeout)
        except subprocess.TimeoutExpired as exc:
            kill_tree(proc)
            raise LeftOpen(f"the review took longer than {runner.timeout // 60} minutes") from exc
        except OSError:
            proc.wait()
        finally:
            with runner._lock:
                runner._procs.pop(task.id, None)
                cancelled = task.id in runner._cancelled
            if cancelled:
                kill_tree(proc)
            else:
                close_job(proc)
    runner._check_cancelled(task)
    output = runner._read_output(log_path, start)
    task.review = extract_summary(output, "BATON_REVIEW")
    if task.agent in REVIEWED_AGENTS:
        task.review_rating = parse_rating(extract_summary(output, "BATON_RATING", after="BATON_REVIEW_END"))
    verdict = review_verdict(task.review)
    step(f"Review finished (exit code {proc.returncode}, verdict {verdict or 'none'})")
    changed = bool(runner._git(wt, "status", "--porcelain"))
    try:
        runner.github.comment(task.repo, number, f"**Review by {AGENTS[reviewer]}** (from Baton)"
                              f"\n\n{task.review or '(The reviewer gave no report; see the task log.)'}")
    except Exception as exc:  # the review itself still counts
        runner._log(task, f"!! Could not post the review on the PR: {exc}")
    if proc.returncode != 0:
        raise LeftOpen(f"the review stopped with exit code {proc.returncode}")
    if verdict == "BLOCK":
        raise LeftOpen(f"{AGENTS[reviewer]} advised not to merge it (see its review)")
    if not verdict:
        raise LeftOpen(f"{AGENTS[reviewer]} gave no verdict")
    if changed:
        with runner._lock:
            if task.id in runner._cancelled:
                raise Cancelled()
            runner._committing.add(task.id)
        try:
            runner._write_git(task, repo_dir, "add", "-A", cwd=wt)
            message = f"Review fixes by {AGENTS[reviewer]}\n\nBaton review of the task: {task.title}"
            runner._write_git(task, repo_dir, *ident, "commit", "-m", message, cwd=wt)
            runner._write_git(task, repo_dir, "push", "origin", task.branch, cwd=wt)
        finally:
            with runner._lock:
                runner._committing.discard(task.id)
        step("Review fixes committed and pushed")
    return runner._git(wt, "rev-parse", "HEAD")


def _blob_text(runner, wt: Path, rev: str, rel: str) -> str:
    data = runner._git_blob(wt, rev, rel)
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LeftOpen(f"{rel} is not UTF-8 text, so Baton cannot merge it") from exc


def sync_with_base(runner, task: Task, repo_dir: Path, wt: Path, ident: list[str], step) -> str | None:
    """Merge the base branch into the task's branch when that is needed and safe (GN-76).

    Needed: the base branch moved and the only conflicts are STATUS.md and its
    archives, or a new task ID of the branch is already taken on the base branch.
    Then main's files are kept, the task's own lines re-applied on top
    (``status_merge``), the result compacted, committed and pushed; returns the
    new commit. Returns None when GitHub can merge on its own (up to date, or no
    conflicts). Any other conflict raises LeftOpen naming the files.
    """
    runner._write_git(task, repo_dir, "fetch", "origin", task.base)
    theirs_ref = f"origin/{task.base}"
    if runner._git(wt, "rev-list", "--count", f"HEAD..{theirs_ref}") == "0":
        return None
    merge_base = runner._git(wt, "merge-base", "HEAD", theirs_ref)
    base, ours, theirs = ({name: _blob_text(runner, wt, rev, name) for name in STATUS_FILES}
                          for rev in (merge_base, "HEAD", theirs_ref))
    renames = clashing_ids(base, ours, theirs)
    with runner._lock:
        if task.id in runner._cancelled:
            raise Cancelled()
        runner._committing.add(task.id)
    merging = False
    try:
        runner._write_git(task, repo_dir, *ident, "merge", "--no-ff", "--no-commit", theirs_ref,
                          cwd=wt, check=False)
        merging = bool(runner._git(wt, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False))
        if not merging:
            raise LeftOpen(f"Git could not merge {task.base} into the branch to check for conflicts")
        conflicted = runner._git(wt, "diff", "--name-only", "--diff-filter=U").splitlines()
        if not conflicted and not renames:
            # AO-26: a clean merge can still add up to a map over the limits (both sides
            # wrote lines). Then Huo commits the merge with the map compacted.
            ours_maps = runner._git(wt, "diff", "--name-only", merge_base, "HEAD", check=False).splitlines()
            fits = map_fit.fit_all(wt, ours_maps)
            written = [name for f in fits for name in f.written]
            for f in fits:
                if f.left:
                    step(f.left_line())
            if not written:
                return None             # GitHub merges it as it is
            for name in written:
                runner._write_git(task, repo_dir, "add", "--", name, cwd=wt)
            moved = "; ".join(f.moved_line() for f in fits if f.written)
            message = (f"Merge {task.base} into {task.branch}\n\nThe merge left STATUS.md over its "
                       f"limits, so Baton compacted it. {moved}.")
            runner._write_git(task, repo_dir, *ident, "commit", "-m", message, cwd=wt)
            merging = False
            runner._write_git(task, repo_dir, "push", "origin", task.branch, cwd=wt)
            step(f"Merged {task.base} into the branch: {moved}")
            runner._check_cancelled(task)
            return runner._git(wt, "rev-parse", "HEAD")
        other = [name for name in conflicted if name not in STATUS_FILES]
        if other:
            more = f" and {len(other) - 5} more" if len(other) > 5 else ""
            raise LeftOpen(f"it has merge conflicts with {task.base} in {', '.join(other[:5])}{more}")
        try:
            merged = merge_status(base, ours, theirs, owner_tag=getattr(runner, "owner_tag", "(Owner)"))
        except MapMergeError as exc:   # stop before pushing: a fix round cannot help (AO-24)
            raise LeftOpen(f"Baton's merge of {task.base} into STATUS.md broke the task map, so it "
                           f"pushed nothing ({str(exc)[:300]})") from exc
        for name, text in merged.files.items():
            target = wt / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="")
            runner._write_git(task, repo_dir, "add", "--", name, cwd=wt)
        # AO-26: merge_status already compacted to the caps; what still does not fit is
        # said on the page (and anything a second pass moves goes in the same commit).
        for f in map_fit.fit_all(wt, list(merged.files)):
            for name in f.written:
                runner._write_git(task, repo_dir, "add", "--", name, cwd=wt)
            if f.left:
                step(f.left_line())
        if runner._git(wt, "diff", "--name-only", "--diff-filter=U"):
            raise LeftOpen(f"Baton could not resolve the STATUS.md conflicts with {task.base}")
        renamed = ", ".join(f"{old} -> {new}" for old, new in merged.renames.items())
        what = " and ".join(x for x in ("conflicts in " + ", ".join(conflicted) if conflicted else "",
                                         f"renamed new task IDs taken on {task.base}: {renamed}"
                                         if renamed else "",
                                         "repaired the map: " + "; ".join(merged.repairs)
                                         if merged.repairs else "") if x)
        message = (f"Merge {task.base} into {task.branch}\n\nBaton kept {task.base}'s STATUS.md and "
                   f"archives and re-applied this task's own lines ({what}), then compacted them.")
        runner._write_git(task, repo_dir, *ident, "commit", "-m", message, cwd=wt)
        merging = False
        runner._write_git(task, repo_dir, "push", "origin", task.branch, cwd=wt)
    finally:
        if merging:
            runner._git(wt, "merge", "--abort", check=False)
        with runner._lock:
            runner._committing.discard(task.id)
    step(f"Merged {task.base} into the branch: kept its STATUS.md and re-applied this task's lines"
         + (f"; renamed {renamed}" if renamed else ""))
    runner._check_cancelled(task)
    return runner._git(wt, "rev-parse", "HEAD")


MERGE_ROUNDS = 3   # STATUS.md-only conflicts resolved before giving up (main keeps moving)


def finish_pr(runner, task: Task, repo_dir: Path, wt: Path, ident: list[str], step) -> None:
    """Tests, review when needed, merge. Raises LeftOpen to stop."""
    number = pr_number(task.pr_url)
    sha = runner._git(wt, "rev-parse", "HEAD")
    # Resolve STATUS.md-only conflicts before the tests run, so they run once
    # on what will be merged (GN-76).
    try:
        sha = sync_with_base(runner, task, repo_dir, wt, ident, step) or sha
    except (LeftOpen, Cancelled, GitLockTimeout):
        raise
    except Exception as exc:  # GitHub's own merge check still runs below
        runner._log(task, f"!! Could not check for conflicts with {task.base} ({type(exc).__name__}): "
                          f"{str(exc)[:200]}")
    expects_ci = expects_pr_checks(wt)
    tests = runner._wait_for_tests(task, sha, step, expects_ci=expects_ci)
    # Claude Code, Codex and Gemini are trusted to merge on their own
    # (also in a repository without tests); OpenCode and local AI are not.
    if task.agent in REVIEWED_AGENTS:
        reviewer = runner._pick_reviewer(task)
        new_sha = runner._review(task, repo_dir, wt, reviewer, number, ident, step)
        if new_sha != sha and tests == "passed":
            runner._wait_for_tests(task, new_sha, step, must_exist=True)
        sha = new_sha
    merge_commit = ""
    for round_ in range(MERGE_ROUNDS + 1):
        with runner._lock:
            if task.id in runner._cancelled:
                raise Cancelled()
            runner._committing.add(task.id)
        try:
            merge_commit = runner.github.merge(task.repo, number, sha)
            task.merged = True
            break
        except GitHubError as exc:
            # 405: GitHub cannot merge it, usually because the base branch moved
            # meanwhile and now conflicts. Other refusals stop here as before.
            if exc.status != 405 or round_ == MERGE_ROUNDS:
                raise
            refused = exc
        finally:
            with runner._lock:
                runner._committing.discard(task.id)
        new_sha = sync_with_base(runner, task, repo_dir, wt, ident, step)
        if not new_sha:
            raise refused
        sha = new_sha
        runner._wait_for_tests(task, sha, step, must_exist=tests == "passed")
    delete_branch = getattr(runner.github, "delete_branch", None)
    if callable(delete_branch) and task.branch.startswith("baton/"):
        try:
            delete_branch(task.repo, task.branch)
        except Exception as exc:  # non-fatal: the PR is already merged
            runner._log(task, f"== Could not delete the merged branch {task.branch} ({type(exc).__name__})")
    step(f"Merged into {task.base}")
    ticked = tick_in_project(runner.github, task, lambda text: runner._log(task, text))
    guard_maps(runner, task, merge_commit, expects_ci=expects_ci)
    # The merge usually ticks the task in STATUS.md: show it now, not when
    # the project cache expires minutes later.
    invalidate = getattr(runner.github, "invalidate", None)
    if callable(invalidate):
        invalidate()
    by = f" after a review by {AGENTS[task.reviewer]}" if task.reviewer else ""
    task.message = f"Done: merged into {task.base}{by}.{ticked}"


def merge_now(runner, task: Task, number: int, sha: str) -> None:
    """GN-160: the owner tapped "Merge now" on the task page.

    GitHub merges only while the PR's head is still `sha`, the commit the page
    showed and the owner confirmed; a push since then makes it refuse (409) and the
    GitHubError goes back to the page. Afterwards: the same tidy-up as an automatic
    merge (delete the `baton/` branch, tick a map item in another repository,
    forget the cached projects)."""
    credits = {"credits": False} if own_settings.get(runner.store.dir, "merge_credits") else {}      # HX-89
    try:
        merge_commit = runner.github.merge(task.repo, number, sha, **credits)
    except GitHubError as exc:
        runner._log(task, f"!! Merge now at {sha[:7]} refused: {str(exc)[:300]}")
        raise
    task.merged = True
    runner._log(task, f"== Merged PR #{number} at {sha[:7]} with Merge now on the task page")
    delete_branch = getattr(runner.github, "delete_branch", None)
    if callable(delete_branch) and task.branch.startswith("baton/"):
        try:
            delete_branch(task.repo, task.branch)
        except Exception as exc:  # non-fatal: the PR is already merged
            runner._log(task, f"== Could not delete the merged branch {task.branch} ({type(exc).__name__})")
    ticked = tick_in_project(runner.github, task, lambda text: runner._log(task, text))
    # No worktree here to read the workflows from: a repair waits for checks (or alerts).
    guard_maps(runner, task, merge_commit, expects_ci=True)
    invalidate = getattr(runner.github, "invalidate", None)
    if callable(invalidate):
        invalidate()
    task.message = f"Done: merged into {task.base or 'the base branch'} with Merge now.{ticked}"
    runner.store.save(task)


def guard_maps(runner, task: Task, merge_commit, *, expects_ci: bool) -> None:
    """GN-174: check, in the background, every task map this merge touched (``baton/map_guard.py``)."""
    guard = getattr(runner, "map_guard", None)
    if guard is None:
        return
    try:
        guard.start(task.repo, merge_commit if isinstance(merge_commit, str) else "",
                    also=task.status_project_id or "", expects_ci=expects_ci,
                    log=lambda text: runner._log(task, text))
    except Exception as exc:  # the merge stands; only the check is missed
        runner._log(task, f"!! Could not start the map guard ({type(exc).__name__})")


def tick_in_project(github, task: Task, log: Callable[[str], None]) -> str:
    """After a map task's PR merged: tick it in its own project's STATUS.md when that lives in
    another repository, where the agent could not tick it (GN-80). Same-repository tasks tick
    themselves in their PR. Returns what to add to the task's message ("" when nothing to say)."""
    pid, item = task.status_project_id, task.status_task_id
    if not (pid and item and task.merged and task.pr_url):
        return ""
    home = "/".join(pid.split("/")[:2])
    tick = getattr(github, "tick_map_task", None)
    if home.casefold() == task.repo.casefold() or not callable(tick):
        return ""
    try:
        ticked = tick(pid, item, task.pr_url, f"Done by Baton task {task.id}, merged in another repository.")
    except Exception as exc:  # the merge stands; the owner can still tick it by hand
        why = str(exc)[:240] or type(exc).__name__
        log(f"!! Could not tick {item} in the STATUS.md of {pid} ({type(exc).__name__}): {why}")
        return f" Could not tick {item} in the STATUS.md of {pid}: {why} Use Mark done."
    if not ticked:
        return ""
    log(f"== Ticked {item} in the STATUS.md of {pid} and archived it")
    return f" Ticked {item} in the STATUS.md of {pid}."
