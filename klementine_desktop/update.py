"""`klementine update`: her newest version, with what this copy changed put back on top. There is no model in it: every step
is git's, and when one of them does not work, the copy is what it was before."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

from . import changes, system
from .config import SOURCE
from .problem import Problem

# Who puts a person's commits onto the new version, for a copy whose git was never told a name.
HER = {"GIT_AUTHOR_NAME": "Klementine", "GIT_AUTHOR_EMAIL": "klementine@localhost",
       "GIT_COMMITTER_NAME": "Klementine", "GIT_COMMITTER_EMAIL": "klementine@localhost"}


class Done(NamedTuple):
    changed: bool  # False: she had the newest already
    new: list[str]  # the lines of CHANGELOG.md that came with it


def update(source: Path = SOURCE, check: Callable[[], None] | None = None) -> Done:
    """Gets what the branch of this copy follows and puts the copy's own changes on top, committed or not. `check` runs on the
    result. Whatever fails, a change that no longer fits or a check that does not pass, the copy is as it was."""
    copy = Copy(source)
    newest = copy.fetch()
    if copy.ok("merge-base", "--is-ancestor", newest, "HEAD"):
        return Done(False, [])
    in_the_way = sorted(set(copy.names("ls-files", "--others", "--exclude-standard")) & set(copy.names("ls-tree", "-r", "--name-only", newest)))
    if in_the_way:
        raise Problem("update_in_the_way", f"My newest version brings {_listed(in_the_way)}, and here is a file of that name which is not "
                      "mine. Move it away, then update again. Nothing was changed.")
    before, told = copy.said("rev-parse", "HEAD"), changes.read(source)
    kept = copy.put_aside()
    try:
        if not copy.ok("rebase", newest):
            raise _does_not_fit(copy)
        if kept and (not copy.ok("stash", "apply", kept) or copy.unmerged()):
            raise _does_not_fit(copy)
        if check:
            try:
                check()
            except Problem as problem:
                own = " together with what this copy changed" if kept or copy.said("rev-list", "--max-count=1", f"{newest}..{before}") else ""
                raise Problem("update_broken", f"My newest version does not pass its check{own}, so this is still the version from before.\n"
                              f"{problem.detail}") from problem
    except BaseException:
        copy.back(before, kept)
        raise
    copy.forget(kept)
    return Done(True, changes.new(told, changes.read(source)))


def _does_not_fit(copy: Copy) -> Problem:
    files = copy.unmerged()
    where = f"What this copy changed in {_listed(files)}" if files else "Something this copy changed"
    return Problem("update_does_not_fit", f"{where} does not fit my newest version. Nothing was changed: this is still the version from before.")


def _listed(names: list[str]) -> str:
    return ", ".join(f"`{name}`" for name in names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


class Copy:
    """Her source, as the git copy it is."""

    def __init__(self, source: Path = SOURCE):
        self.source, self.env = source, {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        if not shutil.which("git"):
            raise Problem("update_no_git", "I get my newest version with git, and there is no git on this computer.")
        top = self.said("rev-parse", "--show-toplevel")
        if not top or Path(top).resolve() != source.resolve():
            raise Problem("update_no_copy", f"{source} is not a git copy of me, so there is nothing I could get the newest version from. "
                          "INSTALL.md says how to get one.")
        if not self.ok("var", "GIT_COMMITTER_IDENT"):
            self.env.update(HER)
        self.folder = Path(self.said("rev-parse", "--absolute-git-dir"))

    def __call__(self, *words: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(["git", "-C", str(self.source), *words], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=180, env=self.env, **system.quietly())
        except subprocess.TimeoutExpired as exc:
            raise Problem("update_failed", f"`git {' '.join(words)}` did not come to an end.") from exc

    def ok(self, *words: str) -> bool:
        return self(*words).returncode == 0

    def said(self, *words: str) -> str:
        done = self(*words)
        return done.stdout.strip() if done.returncode == 0 else ""

    def names(self, *words: str) -> list[str]:
        """File names, whatever characters they have."""
        done = self(words[0], "-z", *words[1:])
        return [name for name in done.stdout.split("\0") if name] if done.returncode == 0 else []

    def unmerged(self) -> list[str]:
        return self.names("diff", "--name-only", "--diff-filter=U")

    def _in_the_middle(self) -> bool:
        return any((self.folder / name).exists() for name in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"))

    def fetch(self) -> str:
        """Gets what this copy's branch follows, and returns its name."""
        if self._in_the_middle():
            raise Problem("update_busy", "This copy is in the middle of a rebase or a merge of its own. Finish it or take it back "
                          "(`git rebase --abort`, `git merge --abort`), then update again.")
        branch = self.said("branch", "--show-current")
        if not branch:
            raise Problem("update_no_branch", "This copy is on no branch, so I can't tell what its newest version would be. "
                          "`git switch main` in my folder puts it on one.")
        newest, remote = self.said("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"), self.said("config", "--get", f"branch.{branch}.remote")
        if not newest:
            newest, remote = self.said("rev-parse", "--abbrev-ref", "origin/HEAD"), "origin"
        if not newest:
            raise Problem("update_follows_nothing", f"The branch {branch} follows nothing, so I don't know where my newest version is. "
                          "`git branch --set-upstream-to origin/main` in my folder tells it.")
        if remote != ".":  # "." is a branch of this copy: there is nothing to get
            done = self("fetch", "--quiet", remote)
            if done.returncode:
                why = (done.stderr.strip().splitlines() or ["git said nothing"])[-1]
                raise Problem("update_unreachable", f"I can't get my newest version from {self.said('remote', 'get-url', remote) or remote}: {why}")
        return newest

    def put_aside(self) -> str:
        """Puts what was changed and never committed into a stash, and returns its name ("" if there was nothing)."""
        if not self.names("status", "--porcelain", "--untracked-files=no"):
            return ""
        top = self.said("rev-parse", "--quiet", "--verify", "refs/stash")
        done = self("stash", "push", "--quiet", "--message", "klementine update")
        kept = self.said("rev-parse", "--quiet", "--verify", "refs/stash")
        if done.returncode or kept == top:
            raise Problem("update_failed", f"I could not put this copy's changes aside: {done.stderr.strip() or 'git said nothing'}. Nothing was changed.")
        return kept

    def back(self, before: str, kept: str) -> None:
        """Everything as it was before the update: the commit, and what was changed and never committed."""
        if self._in_the_middle():
            self("rebase", "--abort")
        if not self.ok("reset", "--hard", before):
            raise Problem("update_failed", f"I could not go back to the version from before, {before[:10]}. "
                          + ("What this copy had changed is safe: `git stash list` shows it." if kept else ""))
        if kept and not self.ok("stash", "apply", "--index", kept):
            self("reset", "--hard", before)
            if not self.ok("stash", "apply", kept):
                raise Problem("update_failed", "This is the version from before, but I could not put back what this copy had changed. "
                              "It is safe: `git stash list` shows it, `git stash pop` puts it back.")
        self.forget(kept)

    def forget(self, kept: str) -> None:
        """Drops the stash, now that what was in it is in the files again."""
        stashes = self.said("stash", "list", "--format=%H").split()
        if kept and kept in stashes:
            self("stash", "drop", "--quiet", f"stash@{{{stashes.index(kept)}}}")

    def earlier(self, path: Path) -> set[str] | None:
        """Every content this file ever had here, as git names contents. None when this copy does not have all of its history."""
        done = self("log", "--format=", "--raw", "--no-abbrev", "--", str(path.resolve().relative_to(self.source.resolve()).as_posix()))
        if done.returncode or self.said("rev-parse", "--is-shallow-repository") != "false":
            return None
        found = {name for line in done.stdout.splitlines() if line.startswith(":") for name in line.split()[2:4]}
        return {name for name in found if name.strip("0")}


def content(path: Path) -> str:
    """How git names what is in this file, with every line ending the way her source has it."""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def check_source(source: Path = SOURCE) -> None:
    """Runs her check on the source as it is on the disk now, in a process of its own."""
    done = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
                           "from klementine_desktop.check import check; check()", str(source)],
                          capture_output=True, text=True, timeout=120, env={**os.environ, **system.for_windows()}, **system.quietly())
    if done.returncode:
        raise Problem("bad_source", (done.stdout + done.stderr).strip()[-4000:])
