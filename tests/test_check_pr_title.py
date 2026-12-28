from pathlib import Path

import pytest

from scripts.check_pr_title import main


@pytest.mark.parametrize(
    "title",
    [
        "chore(infra): add artifact registry cleanup policies",
        "chore(release): v0.32.0 [skip ci]",
        "feat: show state transition timeline in Needs Attention expanded row",
        "fix: alternate-sender detection filters by date and validates replies",
        "ci: Check pull request titles against the commit types semantic-release reads",
        "test(api-v2/a_b.c): handle colons: and punctuation!",
    ],
)
def test_valid_titles(title, monkeypatch):
    monkeypatch.setenv("PULL_REQUEST_TITLE", title)
    assert main() == 0


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        (None, "missing or empty"),
        ("", "missing or empty"),
        ("fix: one\ntwo", "one line"),
        ("fix: one\r", "one line"),
        ("fix a bug", "Missing colon"),
        ("feature: new", "Use one of these types"),
        ("Feat: new", "Use one of these types"),
        ("fix(): bug", "non-empty scope"),
        ("fix(API): bug", "only a-z"),
        ("fix(a b): bug", "only a-z"),
        ("fix(api: bug", "parentheses"),
        ("fix:bug", "exactly one space"),
        ("fix:  bug", "exactly one space"),
        ("fix:\tbug", "exactly one space"),
        ("fix:", "non-empty"),
        ("fix:   ", "non-empty"),
        ("feat!: change API", "keep the plain type"),
        ("fix(api)!: change API", "BREAKING CHANGE: <what breaks> footer"),
    ],
)
def test_invalid_titles(title, reason, monkeypatch, capsys):
    if title is None:
        monkeypatch.delenv("PULL_REQUEST_TITLE", raising=False)
    else:
        monkeypatch.setenv("PULL_REQUEST_TITLE", title)
    assert main() == 1
    shown, message, example = capsys.readouterr().out.splitlines()
    assert repr(title or "") in shown
    assert reason in message
    assert example.startswith("Example: feat(dashboard): ")


@pytest.mark.parametrize(
    ("kind", "effect"),
    [
        ("feat", "a minor release"),
        ("fix", "a patch release"),
        ("perf", "a patch release"),
        *[
            (kind, "no release and therefore no deploy")
            for kind in [
                "build",
                "chore",
                "ci",
                "docs",
                "refactor",
                "revert",
                "style",
                "test",
            ]
        ],
    ],
)
def test_release_effect(kind, effect, monkeypatch, capsys):
    monkeypatch.setenv("PULL_REQUEST_TITLE", f"{kind}(api): update endpoint")
    assert main() == 0
    assert (
        capsys.readouterr().out
        == f"When squash-merged, {kind} will trigger {effect}.\n"
    )


def test_workflow_passes_title_as_environment_variable():
    workflow = Path(".github/workflows/pr-title.yml").read_text(encoding="utf-8")
    assert (
        "env:\n          PULL_REQUEST_TITLE: ${{ github.event.pull_request.title }}"
        in workflow
    )
    commands = [
        line.partition("run:")[2].strip()
        for line in workflow.splitlines()
        if "run:" in line
    ]
    assert all("${{" not in command for command in commands)
    assert commands == ["python3 scripts/check_pr_title.py"]
