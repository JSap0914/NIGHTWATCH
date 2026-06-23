#!/usr/bin/env python3
"""Seed NIGHTWATCH GitHub labels, milestones, and the curated issue backlog.

This script makes the project's governance data (`.github/labels.yml` and
`.github/issue_backlog.yml`) *operational*: it creates the label taxonomy, the
milestones, and every backlog issue on GitHub, **idempotently** — re-running it
will not create duplicates. It is the bridge between the in-repo backlog (the
source of truth) and the GitHub issue tracker.

It shells out to the authenticated `gh` CLI, so no extra credentials are
required beyond a `gh auth login` (or a `GH_TOKEN` with `repo` scope).

Usage:
    # Preview everything without writing to GitHub:
    python bin/seed_github_issues.py --dry-run

    # Create/sync labels, milestones, and issues on the current repo:
    python bin/seed_github_issues.py

    # Target a specific repo and only sync labels:
    python bin/seed_github_issues.py --repo THOClabs/NIGHTWATCH --only labels

Idempotency:
    * Labels are created or updated in place (`gh label create --force`).
    * Milestones are matched by title; missing ones are created.
    * Issues are matched by exact title; missing ones are created. Existing
      issues have their labels/milestone re-applied (never closed or edited in
      body) unless --no-update is passed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LABELS_FILE = REPO_ROOT / ".github" / "labels.yml"
BACKLOG_FILE = REPO_ROOT / ".github" / "issue_backlog.yml"


class Runner:
    """Thin wrapper around `gh` that honors --dry-run."""

    def __init__(self, repo: str | None, dry_run: bool) -> None:
        self.repo = repo
        self.dry_run = dry_run

    def _base(self, args: list[str]) -> list[str]:
        cmd = ["gh", *args]
        if self.repo and args and args[0] in {"label", "issue", "api"}:
            # `gh api` uses {owner}/{repo} placeholders, not --repo.
            if args[0] != "api":
                cmd += ["--repo", self.repo]
        return cmd

    def run(self, args: list[str], *, mutating: bool, capture: bool = False) -> str:
        cmd = self._base(args)
        if mutating and self.dry_run:
            print(f"  [dry-run] {' '.join(cmd)}")
            return ""
        try:
            result = subprocess.run(
                cmd,
                check=True,
                text=True,
                capture_output=True,
            )
        except FileNotFoundError:
            sys.exit("error: the `gh` CLI is not installed or not on PATH.")
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise RuntimeError(f"`{' '.join(cmd)}` failed: {stderr}") from exc
        return result.stdout if capture else ""


def load_yaml(path: Path) -> Any:
    if not path.exists():
        sys.exit(f"error: missing {path}")
    with path.open() as handle:
        return yaml.safe_load(handle)


def detect_repo(runner: Runner) -> str:
    out = runner.run(
        ["repo", "view", "--json", "nameWithOwner"], mutating=False, capture=True
    )
    return json.loads(out)["nameWithOwner"]


# --------------------------------------------------------------------------- #
# Labels
# --------------------------------------------------------------------------- #
def sync_labels(runner: Runner) -> None:
    labels = load_yaml(LABELS_FILE) or []
    print(f"\n== Labels ({len(labels)}) ==")
    for label in labels:
        name = label["name"]
        args = [
            "label",
            "create",
            name,
            "--force",  # create-or-update
            "--color",
            str(label.get("color", "ededed")),
            "--description",
            str(label.get("description", "")),
        ]
        print(f"  • {name}")
        runner.run(args, mutating=True)


# --------------------------------------------------------------------------- #
# Milestones
# --------------------------------------------------------------------------- #
def existing_milestones(runner: Runner) -> dict[str, int]:
    out = runner.run(
        ["api", "repos/{owner}/{repo}/milestones", "--paginate",
         "--jq", ".[] | {title: .title, number: .number}"],
        mutating=False,
        capture=True,
    )
    result: dict[str, int] = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        result[obj["title"]] = obj["number"]
    return result


def sync_milestones(runner: Runner, milestones: list[dict[str, str]]) -> None:
    print(f"\n== Milestones ({len(milestones)}) ==")
    try:
        present = existing_milestones(runner)
    except RuntimeError as exc:
        print(f"  (could not list existing milestones: {exc})")
        present = {}
    for ms in milestones:
        title = ms["title"]
        if title in present:
            print(f"  • exists: {title}")
            continue
        print(f"  • create: {title}")
        runner.run(
            [
                "api",
                "repos/{owner}/{repo}/milestones",
                "-f",
                f"title={title}",
                "-f",
                f"description={ms.get('description', '')}",
            ],
            mutating=True,
        )


# --------------------------------------------------------------------------- #
# Issues
# --------------------------------------------------------------------------- #
def existing_issue_titles(runner: Runner) -> dict[str, int]:
    out = runner.run(
        [
            "issue",
            "list",
            "--state",
            "all",
            "--limit",
            "1000",
            "--json",
            "number,title",
        ],
        mutating=False,
        capture=True,
    )
    data = json.loads(out or "[]")
    return {item["title"]: item["number"] for item in data}


def sync_issues(
    runner: Runner, issues: list[dict[str, Any]], *, update: bool
) -> None:
    print(f"\n== Issues ({len(issues)}) ==")
    try:
        present = existing_issue_titles(runner)
    except RuntimeError as exc:
        print(f"  (could not list existing issues: {exc})")
        present = {}

    for issue in issues:
        title = issue["title"]
        labels = issue.get("labels", [])
        milestone = issue.get("milestone")
        body = issue.get("body", "")

        if title in present:
            number = present[title]
            if not update:
                print(f"  • exists (skip): #{number} {title}")
                continue
            print(f"  • exists (sync labels/milestone): #{number} {title}")
            args = ["issue", "edit", str(number)]
            for label in labels:
                args += ["--add-label", label]
            if milestone:
                args += ["--milestone", milestone]
            if len(args) > 3:
                runner.run(args, mutating=True)
            continue

        print(f"  • create: {title}")
        args = ["issue", "create", "--title", title, "--body", body]
        for label in labels:
            args += ["--label", label]
        if milestone:
            args += ["--milestone", milestone]
        runner.run(args, mutating=True)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", help="owner/name (defaults to current repo)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without mutating GitHub",
    )
    parser.add_argument(
        "--only",
        choices=["labels", "milestones", "issues"],
        action="append",
        help="limit to a subset (repeatable); default is all",
    )
    parser.add_argument(
        "--no-update",
        action="store_true",
        help="do not re-apply labels/milestone to issues that already exist",
    )
    args = parser.parse_args()

    runner = Runner(repo=args.repo, dry_run=args.dry_run)

    # Resolve repo for nicer logging (and to fail fast on auth problems).
    try:
        repo = args.repo or detect_repo(runner)
    except RuntimeError as exc:
        sys.exit(
            "error: could not determine the target repo via `gh`. "
            f"Are you authenticated (`gh auth status`)?\n  {exc}"
        )
    print(f"Target repository: {repo}{' (dry-run)' if args.dry_run else ''}")

    selected = set(args.only) if args.only else {"labels", "milestones", "issues"}
    backlog = load_yaml(BACKLOG_FILE) or {}

    if "labels" in selected:
        sync_labels(runner)
    if "milestones" in selected:
        sync_milestones(runner, backlog.get("milestones", []))
    if "issues" in selected:
        sync_issues(runner, backlog.get("issues", []), update=not args.no_update)

    print("\nDone." if not args.dry_run else "\nDone (dry-run; nothing was written).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
