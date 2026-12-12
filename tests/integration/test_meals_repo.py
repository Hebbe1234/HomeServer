from datetime import date

import pytest
from sqlalchemy.orm import Session

from homeserver.meals.repo import (
    Ingredient,
    MealsRepo,
    UnknownRecipeError,
)


def _ing(name: str = "milk", qty: float = 2, unit: str = "l") -> Ingredient:
    return Ingredient(name=name, qty=qty, unit=unit)


def test_recipe_crud(session: Session) -> None:
    repo = MealsRepo(session)
    r = repo.add_recipe("Pancakes", 4, [_ing(), _ing("flour", 300, "g")], "sweet")
    assert r.id and r.name == "Pancakes" and r.servings == 4 and r.notes == "sweet"
    assert [i.name for i in r.ingredients] == ["milk", "flour"]
    assert [x.id for x in repo.list_recipes()] == [r.id]

    u = repo.update_recipe(r.id, "Crepes", 2, [_ing("egg", 3, "")], "")
    assert u is not None and u.name == "Crepes" and u.ingredients == [Ingredient("egg", 3, "")]
    assert repo.update_recipe(999999, "x", 1, [], "") is None

    assert repo.delete_recipe(r.id) is True
    assert repo.delete_recipe(r.id) is False
    assert repo.list_recipes() == []


def test_plan_set_range_and_clear(session: Session) -> None:
    repo = MealsRepo(session)
    r = repo.add_recipe("Soup", 2, [], "")
    repo.set_plan(date(2026, 12, 14), r.id, None)
    repo.set_plan(date(2026, 12, 15), None, "takeaway")
    repo.set_plan(date(2026, 12, 21), None, "outside range")

    got = repo.get_plan(date(2026, 12, 14), date(2026, 12, 20))
    assert [(e.day, e.recipe_id, e.free_text) for e in got] == [
        (date(2026, 12, 14), r.id, None),
        (date(2026, 12, 15), None, "takeaway"),
    ]

    # one dinner per date: setting again replaces it
    repo.set_plan(date(2026, 12, 14), None, "pizza")
    again = repo.get_plan(date(2026, 12, 14), date(2026, 12, 14))
    assert [(e.recipe_id, e.free_text) for e in again] == [(None, "pizza")]

    assert repo.clear_plan(date(2026, 12, 14)) is True
    assert repo.clear_plan(date(2026, 12, 14)) is False


def test_set_plan_unknown_recipe_raises(session: Session) -> None:
    with pytest.raises(UnknownRecipeError):
        MealsRepo(session).set_plan(date(2026, 12, 14), 999999, None)


def test_deleting_a_recipe_keeps_free_text_and_clears_the_rest(session: Session) -> None:
    repo = MealsRepo(session)
    r = repo.add_recipe("Stew", 4, [], "")
    repo.set_plan(date(2026, 12, 14), r.id, None)
    repo.set_plan(date(2026, 12, 15), r.id, "stew at mum's")
    assert repo.delete_recipe(r.id)
    got = repo.get_plan(date(2026, 12, 14), date(2026, 12, 20))
    assert [(e.day, e.recipe_id, e.free_text) for e in got] == [
        (date(2026, 12, 15), None, "stew at mum's")
    ]
