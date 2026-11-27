# SPDX-License-Identifier: Apache-2.0
# Copyright (c) Bao Project and Contributors. All rights reserved.
"""What kao keeps between runs: fetched source trees and the steps built from them.

A tree is fetched and patched once and then left alone. Beside it kao keeps a
stamp with what it fetched (repository, revision, patches) and what the tree
looked like right after (its commit and uncommitted diff), so a later run can
tell a tree it should replace from one somebody edited:

  1. nothing changed: the tree is used as it is;
  2. the tree was edited: it is used with the edits, and kao says so;
  3. kao wants another revision or other patches: the tree is replaced, unless
     it was edited, in which case kao stops and names it.

A step is skipped when its outputs exist and everything that went into it,
the state of its trees included, is what it was when they were built.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess

from utils.process import run_command, get_print_log  # pylint: disable=import-error

print_log = get_print_log()

REBUILD = False


def digest(*parts):
    """One hash for a list of values."""
    total = hashlib.sha256()
    for part in parts:
        total.update(repr(part).encode())
        total.update(b"\0")
    return total.hexdigest()


def file_digest(path):
    """Hash of a file's content, or of its absence."""
    if not path or not os.path.isfile(path):
        return "absent"
    total = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            total.update(block)
    return total.hexdigest()


def toolchain_id(prefix):
    """The compiler a prefix leads to, as it names itself."""
    try:
        result = subprocess.run(
            [f"{prefix}gcc", "--version"], capture_output=True, text=True, check=False
        )
    except OSError:
        return prefix
    return (result.stdout.splitlines() or [prefix])[0]


def _git(path, *args, check=True):
    result = subprocess.run(
        ["git", "-C", path, *args], capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {path}:\n{result.stderr.strip()}")
    return result.stdout.strip() if result.returncode == 0 else None


class SourceTree:  # pylint: disable=too-many-instance-attributes
    """A git tree kao fetches, at a revision, with kao's patches applied."""

    def __init__(self, path, repo, rev, patches=(), submodules=False):  # pylint: disable=too-many-arguments
        self.path = os.path.abspath(path)
        self.repo = repo
        self.rev = rev
        self.patches = [patch for patch in patches if patch]
        self.submodules = submodules
        self.stamp_path = self.path + ".stamp"
        self.name = os.path.basename(self.path)
        self.modified = False

    def _wanted(self):
        return {
            "repo": self.repo,
            "rev": self.rev,
            "patches": digest(*[file_digest(patch) for patch in self.patches]),
        }

    def _diff(self):
        """The tracked files' difference from the commit, submodules included."""
        parts = [_git(self.path, "diff", "HEAD")]
        if self.submodules:
            parts.append(_git(self.path, "submodule", "status", "--recursive"))
            parts.append(
                _git(self.path, "submodule", "--quiet", "foreach", "--recursive", "git diff HEAD")
            )
        return digest(*parts)

    def state(self):
        """What a build of this tree depends on: its commit and its edits."""
        return digest(_git(self.path, "rev-parse", "HEAD"), self._diff())

    def _read_stamp(self):
        try:
            with open(self.stamp_path, encoding="utf-8") as stream:
                return json.load(stream)
        except (OSError, ValueError):
            return None

    def _write_stamp(self, path, baseline):
        fixed = bool(re.fullmatch(r"[0-9a-f]{40}", self.rev)) or bool(
            _git(path, "tag", "--list", self.rev)
        )
        stamp = {
            "wanted": self._wanted(),
            "commit": _git(path, "rev-parse", "HEAD"),
            "baseline": baseline,
            "moving": not fixed,
        }
        with open(self.stamp_path, "w", encoding="utf-8") as stream:
            json.dump(stamp, stream, indent=1)
        return stamp

    def _fetch(self):
        staging = self.path + ".part"
        shutil.rmtree(staging, ignore_errors=True)
        print_log("INFO", f"Fetching {self.name} ({self.rev}) from {self.repo}", tab_level=2)
        shallow = subprocess.run(
            ["git", "clone", "--depth", "1", "--branch", self.rev, self.repo, staging],
            capture_output=True, text=True, check=False,
        )
        if shallow.returncode != 0:
            # a commit, not a branch or tag
            shutil.rmtree(staging, ignore_errors=True)
            run_command(["git", "clone", self.repo, staging])
            run_command(["git", "checkout", "--quiet", self.rev], cwd=staging)
        if self.submodules:
            run_command(["git", "submodule", "update", "--init", "--recursive"], cwd=staging)
        for patch in self.patches:
            print_log("INFO", f"Applying {patch}", tab_level=2)
            run_command(["git", "apply", patch], cwd=staging)
        # under another name until here: a tree that exists is a tree ready to build
        if os.path.isdir(self.path):
            shutil.rmtree(self.path)
        os.rename(staging, self.path)
        self._write_stamp(self.path, self._diff())

    def _adopt(self):
        """A stamp for a tree fetched before kao kept stamps, when it is what kao wants."""
        head = _git(self.path, "rev-parse", "HEAD", check=False)
        wanted = None
        for ref in (f"{self.rev}^{{commit}}", f"origin/{self.rev}^{{commit}}"):
            wanted = wanted or _git(self.path, "rev-parse", "--verify", "--quiet", ref, check=False)
        if not head or head != wanted:
            return None
        for patch in self.patches:
            check = subprocess.run(
                ["git", "-C", self.path, "apply", "--reverse", "--check", patch],
                capture_output=True, check=False,
            )
            if check.returncode != 0:
                return None
        if not self.patches and _git(self.path, "status", "--porcelain", "--untracked-files=no"):
            return None
        return self._write_stamp(self.path, self._diff())

    def _moved(self, stamp):
        """Whether a branch kao follows has new commits (unknown counts as no)."""
        if not stamp.get("moving"):
            return False
        try:
            result = subprocess.run(
                ["git", "ls-remote", self.repo, self.rev],
                capture_output=True, text=True, check=False, timeout=15,
            )
        except subprocess.TimeoutExpired:
            return False
        heads = [line.split()[0] for line in result.stdout.splitlines() if line.split()]
        return bool(heads) and stamp["commit"] not in heads

    def ensure(self):
        """Have the tree there, as kao wants it or as its user left it."""
        if not os.path.isdir(os.path.join(self.path, ".git")):
            if os.path.isdir(self.path) and os.listdir(self.path):
                raise RuntimeError(f"{self.path} is not a git tree; remove it")
            shutil.rmtree(self.path, ignore_errors=True)
            self._fetch()
            return self

        stamp = self._read_stamp() or self._adopt()
        if stamp is not None:
            self.modified = self._diff() != stamp["baseline"]
        current = stamp is not None and stamp["wanted"] == self._wanted()
        if current and not self._moved(stamp):
            if self.modified:
                print_log(
                    "WARNING",
                    f"{self.path} has local changes: building with them",
                    tab_level=1,
                )
            return self

        if stamp is None or self.modified:
            raise RuntimeError(
                f"kao needs {self.rev} of {self.repo} in {self.path}, which holds something "
                "else with changes kao did not make. Move them away or remove the directory."
            )
        print_log("INFO", f"{self.name}: replacing the tree, kao now wants {self.rev}", tab_level=2)
        self._fetch()
        self.modified = False
        return self


class Step:
    """A build whose outputs are kept while its inputs stay what they were."""

    def __init__(self, stamp_path, inputs, outputs):
        self.stamp_path = stamp_path
        self.inputs = digest(inputs)
        self.outputs = outputs

    def fresh(self):
        """Whether the outputs on disk were built from these inputs."""
        if REBUILD or not all(os.path.isfile(output) for output in self.outputs):
            return False
        try:
            with open(self.stamp_path, encoding="utf-8") as stream:
                return stream.read().strip() == self.inputs
        except OSError:
            return False

    def stale(self):
        """Forget the last build; call before starting one."""
        if os.path.isfile(self.stamp_path):
            os.remove(self.stamp_path)

    def done(self):
        """Record that the outputs now match the inputs."""
        os.makedirs(os.path.dirname(self.stamp_path), exist_ok=True)
        with open(self.stamp_path, "w", encoding="utf-8") as stream:
            stream.write(self.inputs + "\n")
