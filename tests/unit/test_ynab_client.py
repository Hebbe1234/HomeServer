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
