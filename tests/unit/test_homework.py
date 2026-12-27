from homeserver.homework import HomeworkTask, homework_queue, skip_reason


def _t(task_id: str, content: str = "Find en tandlæge", *labels: str, desc: bool = False):
    return HomeworkTask(task_id, content, labels or ("lektie",), desc)


def test_only_labelled_unanswered_tasks_newest_first() -> None:
    tasks = [
        _t("10"),
        _t("30"),
        _t("20", "Andet", "gemt"),
        _t("25", "Sammenlign cykellåse", "Lektie"),
        _t("40"),
    ]
    result = homework_queue(tasks, answered={"40"})
    assert [t.id for t in result.queue] == ["30", "25", "10"]
    assert result.skipped == []


def test_limit_applies_to_safe_tasks() -> None:
    tasks = [_t(str(i)) for i in range(1, 8)]
    assert [t.id for t in homework_queue(tasks, set()).queue] == ["7", "6", "5"]
    assert len(homework_queue(tasks, set(), limit=5).queue) == 5


def test_relabelled_task_is_requeued_once_it_is_no_longer_answered() -> None:
    tasks = [_t("1")]
    assert homework_queue(tasks, {"1"}).queue == []
    assert [t.id for t in homework_queue(tasks, set()).queue] == ["1"]


def test_skip_list_reports_reasons_and_keeps_tasks_out_of_queue() -> None:
    tasks = [
        _t("1", "Find en gave", desc=True),
        _t(
            "2",
            "Hvilke dæk til Emma's bil",
        ),
        _t("3", "Elektriker til Strandvejen 12"),
        _t("4", "Find lån på 50.000 kr"),
        _t("5", "Ring 12345678 om pris"),
        _t("6", "Sammenlign tre cykellåse"),
    ]
    result = homework_queue(tasks, set(), skip_words=["emma"])
    assert [t.id for t in result.queue] == ["6"]
    assert {s.id: s.skip_reason for s in result.skipped} == {
        "1": "description",
        "2": "skip word",
        "3": "address",
        "4": "money",
        "5": "contact",
    }


def test_plain_titles_are_not_skipped() -> None:
    for title in [
        "Find tandlæge med aftentider",
        "Vinterdæk 205/55 R16 pris",
        "Sammenlign 3 cykellåse",
    ]:
        assert skip_reason(_t("1", title)) is None, title


def test_money_variants() -> None:
    for title in ["pris 200 kr", "budget kr. 500", "max 1.500,- ", "under 50 eur", "$20 gave"]:
        assert skip_reason(_t("1", title)) == "money", title
