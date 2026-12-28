import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "human_tasks_sync", ROOT / "deploy" / "human_tasks_sync.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ht = load()


def issue(
    number: int, title: str, body: str = "", labels: tuple[str, ...] = ("needs-human",)
) -> dict:
    return {
        "number": number,
        "title": title,
        "body": body,
        "labels": [{"name": n} for n in labels],
    }


def test_concrete_human_issue_is_doable() -> None:
    ok, _ = ht.doable(issue(1, "Human: install the cron job"), {1})
    assert ok


def test_issues_without_the_label_are_ignored() -> None:
    ok, why = ht.doable(issue(1, "Human: x", labels=("feature",)), {1})
    assert not ok and "needs-human" in why


def test_ideas_and_epics_are_decisions_not_tasks() -> None:
    assert not ht.doable(issue(2, "Idea: Tap tags"), {2})[0]
    assert not ht.doable(issue(3, "Human: x", labels=("needs-human", "epic")), {3})[0]


def test_open_dependency_blocks_the_task() -> None:
    body = "Part of #10\n\n**Depends on:** #7 and #8"
    ok, why = ht.doable(issue(5, "Human: later", body), {5, 8})
    assert not ok and "#8" in why


def test_closed_dependency_and_part_of_do_not_block() -> None:
    body = "Part of #10\nDepends on #7"
    assert ht.doable(issue(5, "Human: now", body), {5, 10})[0]


def test_unclear_dependency_or_condition_keeps_the_task_out() -> None:
    assert not ht.doable(issue(5, "Human: x", "Depends on: children 1-3"), {5})[0]
    assert not ht.doable(issue(6, "Human: x", "Once the receiver is registered, try it"), {6})[0]
    assert not ht.doable(issue(7, "Human: x", "only after the two children are merged"), {7})[0]


def test_waiting_label_keeps_the_task_out() -> None:
    assert not ht.doable(issue(8, "Human: x", labels=("needs-human", "waiting")), {8})[0]


def test_ready_label_overrides_dependency_text() -> None:
    body = "Depends on: the gate script child. Once the receiver is registered."
    assert ht.doable(issue(9, "Human: x", body, labels=("needs-human", "ready")), {9})[0]
    assert not ht.doable(issue(9, "Human: x", body, labels=("ready",)), {9})[0]


def test_task_text_strips_the_prefix_and_carries_the_marker() -> None:
    content, description = ht.task_text(issue(1750, "Human: install the cron job"))
    assert content == "Install the cron job (#1750)"
    assert "gh-issue: #1750" in description
    assert "issues/1750" in description


def test_plan_creates_new_and_closes_finished_but_never_recreates() -> None:
    issues = [issue(1, "Human: a"), issue(2, "Human: b"), issue(3, "Idea: c")]
    state = {"2": "t2", "9": "t9"}  # 2 already has a task, 9's issue is closed now
    actions = ht.plan(issues, {1, 2, 3}, state, {})

    assert [a for a in actions if a[0] == "create"] == [("create", 1)]
    assert [a for a in actions if a[0] == "close"] == [("close", 9, "t9")]


def test_plan_adopts_a_task_todoist_already_has() -> None:
    actions = ht.plan([issue(1, "Human: a")], {1}, {}, {"1": "t1"})

    assert actions == [("adopt", 1, "t1")]
