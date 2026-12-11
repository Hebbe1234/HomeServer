from datetime import date

import httpx
import pytest
import respx

from homeserver.sources.ynab.client import (
    YnabClient,
    YnabError,
    milliunits_to_units,
)

BASE = "https://api.ynab.com/v1/"
BUDGET = "budget-1"
TOKEN = "s3cret-token-value"  # noqa: S105 - fake test value


def wrap(data: dict[str, object]) -> dict[str, object]:
    return {"data": data}


def test_milliunits_to_units() -> None:
    assert milliunits_to_units(1000) == 1.0
    assert milliunits_to_units(-12340) == -12.34
    assert milliunits_to_units(0) == 0.0


async def test_currency_from_budget_settings() -> None:
    body = wrap({"settings": {"currency_format": {"iso_code": "DKK", "decimal_digits": 2}}})
    with respx.mock:
        route = respx.get(BASE + f"budgets/{BUDGET}/settings").respond(json=body)
        currency = await YnabClient(TOKEN, BUDGET).get_currency()

    assert currency == "DKK"
    assert route.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"


async def test_month_converts_milliunits_and_drop_deleted_and_hidden() -> None:
    body = wrap(
        {
            "month": {
                "month": "2026-11-01",
                "categories": [
                    {
                        "id": "c1",
                        "category_group_name": "Bills",
                        "name": "Rent",
                        "budgeted": 5000000,
                        "activity": -4500000,
                        "balance": 500000,
                        "hidden": False,
                        "deleted": False,
                    },
                    {
                        "id": "c2",
                        "category_group_name": "Bills",
                        "name": "Old",
                        "budgeted": 0,
                        "activity": 0,
                        "balance": 0,
                        "hidden": False,
                        "deleted": True,
                    },
                    {
                        "id": "c3",
                        "category_group_name": "Bills",
                        "name": "Hidden",
                        "budgeted": 0,
                        "activity": 0,
                        "balance": 0,
                        "hidden": True,
                        "deleted": False,
                    },
                ],
            },
            "server_knowledge": 42,
        }
    )
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/months/current").respond(json=body)
        budget_month = await YnabClient(TOKEN, BUDGET).get_month("current")
    cats = budget_month.categories
    assert budget_month.month == "2026-11-01"

    assert len(cats) == 1
    assert (cats[0].id, cats[0].group, cats[0].name) == ("c1", "Bills", "Rent")
    assert (cats[0].budgeted, cats[0].activity, cats[0].balance) == (5000.0, -4500.0, 500.0)


async def test_accounts_delta_parameter_and_server_knowledge() -> None:
    body = wrap(
        {
            "accounts": [
                {
                    "id": "a1",
                    "name": "Checking",
                    "type": "checking",
                    "on_budget": True,
                    "closed": False,
                    "deleted": False,
                    "balance": 1234560,
                },
                {
                    "id": "a2",
                    "name": "Gone",
                    "type": "cash",
                    "on_budget": True,
                    "closed": True,
                    "deleted": True,
                    "balance": 0,
                },
            ],
            "server_knowledge": 77,
        }
    )
    with respx.mock:
        route = respx.get(BASE + f"budgets/{BUDGET}/accounts").respond(json=body)
        result = await YnabClient(TOKEN, BUDGET).get_accounts(since=70)

    assert route.calls.last.request.url.params["last_knowledge_of_server"] == "70"
    assert result.server_knowledge == 77
    assert [a.id for a in result.items] == ["a1", "a2"]
    assert result.items[0].balance == 1234.56
    assert result.items[1].deleted is True


async def test_no_delta_parameter_on_first_request() -> None:
    with respx.mock:
        route = respx.get(BASE + f"budgets/{BUDGET}/accounts").respond(
            json=wrap({"accounts": [], "server_knowledge": 1})
        )
        await YnabClient(TOKEN, BUDGET).get_accounts()

    assert "last_knowledge_of_server" not in route.calls.last.request.url.params


async def test_scheduled_transactions_have_no_payee_or_memo() -> None:
    body = wrap(
        {
            "scheduled_transactions": [
                {
                    "id": "s1",
                    "date_next": "2026-12-01",
                    "frequency": "monthly",
                    "amount": -99000,
                    "category_name": "Subscriptions",
                    "payee_name": "Secret Payee",
                    "memo": "private memo",
                    "deleted": False,
                }
            ],
            "server_knowledge": 5,
        }
    )
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/scheduled_transactions").respond(json=body)
        result = await YnabClient(TOKEN, BUDGET).get_scheduled_transactions()

    item = result.items[0]
    assert (item.id, item.date_next, item.amount, item.category) == (
        "s1",
        "2026-12-01",
        -99.0,
        "Subscriptions",
    )
    assert "Secret" not in repr(item) and "memo" not in repr(item)


TX_BODY = wrap(
    {
        "transactions": [
            {
                "id": "t1",
                "date": "2026-11-20",
                "amount": -340000,
                "category_id": "c1",
                "category_name": "Eating out",
                "payee_name": "Netflix",
                "memo": "private memo",
                "account_name": "Secret Account",
                "account_id": "acc-1",
                "deleted": False,
                "subtransactions": [],
            },
            {
                "id": "t2",
                "date": "2026-11-21",
                "amount": -500000,
                "category_id": "c-split",
                "category_name": "Split",
                "payee_name": "Netflix",
                "memo": "private memo",
                "deleted": False,
                "subtransactions": [
                    {"amount": -200000, "category_id": "c1", "category_name": "Eating out"},
                    {"amount": -300000, "category_id": "c2", "category_name": "Fun"},
                ],
            },
            {
                "id": "t3",
                "date": "2026-11-22",
                "amount": -1000,
                "category_id": None,
                "category_name": None,
                "deleted": True,
            },
        ],
        "server_knowledge": 9,
    }
)


async def test_transactions_keep_only_date_amount_and_category() -> None:
    with respx.mock:
        route = respx.get(BASE + f"budgets/{BUDGET}/transactions").respond(json=TX_BODY)
        result = await YnabClient(TOKEN, BUDGET).get_transactions(date(2024, 11, 25), None)

    params = route.calls.last.request.url.params
    assert params["since_date"] == "2024-11-25"
    assert "last_knowledge_of_server" not in params
    assert result.server_knowledge == 9
    plain, split, gone = result.items
    assert (plain.id, plain.date, plain.amount) == ("t1", "2026-11-20", -340.0)
    assert (plain.category_id, plain.category_name, plain.deleted) == ("c1", "Eating out", False)
    assert plain.splits == []
    assert [(s.category_name, s.amount) for s in split.splits] == [
        ("Eating out", -200.0),
        ("Fun", -300.0),
    ]
    assert gone.deleted is True and gone.category_name is None
    text = repr(result.items).lower()
    assert "secret" not in text and "memo" not in text and "acc-1" not in text


async def test_transactions_parse_payee_and_transfer_in_memory() -> None:
    body = wrap(
        {
            "transactions": [
                {"id": "a", "date": "2026-11-20", "amount": -1000, "payee_name": "Netflix"},
                {"id": "b", "date": "2026-11-20", "amount": -1000, "transfer_account_id": "x"},
            ],
            "server_knowledge": 1,
        }
    )
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/transactions").respond(json=body)
        result = await YnabClient(TOKEN, BUDGET).get_transactions(date(2024, 11, 25), None)

    plain, transfer = result.items
    assert (plain.payee_name, plain.transfer) == ("Netflix", False)
    assert (transfer.payee_name, transfer.transfer) == (None, True)


async def test_transactions_delta_sends_knowledge_instead_of_date() -> None:
    with respx.mock:
        route = respx.get(BASE + f"budgets/{BUDGET}/transactions").respond(json=TX_BODY)
        await YnabClient(TOKEN, BUDGET).get_transactions(date(2024, 11, 25), 7)

    params = route.calls.last.request.url.params
    assert params["last_knowledge_of_server"] == "7"
    assert "since_date" not in params


@pytest.mark.parametrize(
    ("status", "text"), [(401, "HTTP 401"), (429, "rate limit"), (500, "HTTP 500")]
)
async def test_http_errors_are_clear_and_never_contain_the_token(status: int, text: str) -> None:
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/accounts").respond(status, text=TOKEN)
        with pytest.raises(YnabError) as info:
            await YnabClient(TOKEN, BUDGET).get_accounts()

    assert text in str(info.value)
    assert TOKEN not in str(info.value)


async def test_network_error_and_bad_body_raise_ynab_error() -> None:
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/accounts").mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(YnabError, match="ConnectError"):
            await YnabClient(TOKEN, BUDGET).get_accounts()
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/accounts").respond(text="not json")
        with pytest.raises(YnabError, match="non-JSON"):
            await YnabClient(TOKEN, BUDGET).get_accounts()
    with respx.mock:
        respx.get(BASE + f"budgets/{BUDGET}/accounts").respond(json=wrap({"nope": 1}))
        with pytest.raises(YnabError, match="accounts"):
            await YnabClient(TOKEN, BUDGET).get_accounts()
