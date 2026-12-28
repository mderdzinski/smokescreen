#!/usr/bin/env python3
"""Validate the proposed squash commit subject and report its release effect."""

import os
import re

# Mirrors semantic-release's default rules for the angular preset in
# .releaserc.json. Update this table whenever that configuration changes.
RELEASES = {
    "build": None,
    "chore": None,
    "ci": None,
    "docs": None,
    "feat": "minor",
    "fix": "patch",
    "perf": "patch",
    "refactor": None,
    "revert": None,
    "style": None,
    "test": None,
}


def check_title(title: str) -> str | None:
    """Return a reason for rejection, or None for a valid title."""
    if not title:
        return "PULL_REQUEST_TITLE is missing or empty."
    if title.splitlines() != [title]:
        return "The title must be one line."

    header, colon, subject = title.partition(":")
    if not colon:
        return "Missing colon after the type or scope."
    # History never uses ! and we haven't verified that the installed angular
    # preset parses it. It could lose the type and skip the release entirely.
    # Use the documented footer until the owner decides otherwise.
    if header.endswith("!"):
        return (
            "Drop ! and keep the plain type. Put a BREAKING CHANGE: <what breaks> "
            "footer in the squash commit body."
        )

    kind, opening, scope = header.partition("(")
    if kind not in RELEASES:
        return f"Use one of these types: {', '.join(RELEASES)}."
    if opening and not re.fullmatch(r"[a-z0-9_./-]+\)", scope):
        return "Use a non-empty scope in parentheses with only a-z, 0-9 and -_/."
    if not subject.strip():
        return "The subject must be non-empty."
    if not re.match(r" \S", subject):
        return "Use exactly one space after the colon."
    return None


def main() -> int:
    title = os.environ.get("PULL_REQUEST_TITLE", "")
    reason = check_title(title)
    if reason:
        print(f"Title: {title!r}")
        print(reason)
        print("Example: feat(dashboard): show the state transition timeline")
        return 1

    kind = title.partition(":")[0].partition("(")[0]
    release = RELEASES[kind]
    effect = f"a {release} release" if release else "no release and therefore no deploy"
    print(f"When squash-merged, {kind} will trigger {effect}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
