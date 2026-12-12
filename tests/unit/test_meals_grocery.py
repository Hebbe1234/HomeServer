from datetime import date

from homeserver.meals.grocery import GroceryItem, grocery_list, iso_week, item_text, week_range
from homeserver.meals.repo import Ingredient, PlanEntry, Recipe

D1, D2, D3 = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


def recipe(rid: int, servings: int, *ings: Ingredient) -> Recipe:
    return Recipe(rid, f"r{rid}", servings, list(ings), "")


def test_merges_case_insensitively_and_sums_with_first_seen_name() -> None:
    recipes = [
        recipe(1, 4, Ingredient("Milk", 1, "l"), Ingredient("egg", 2, "")),
        recipe(2, 4, Ingredient("milk", 0.5, "L")),
    ]
    plan = [PlanEntry(D1, 1, None), PlanEntry(D2, 2, None)]
    assert grocery_list(plan, recipes) == [
        GroceryItem("egg", 2, ""),
        GroceryItem("Milk", 1.5, "l"),
    ]


def test_same_name_different_unit_stays_separate() -> None:
    recipes = [recipe(1, 2, Ingredient("flour", 300, "g"), Ingredient("flour", 2, "dl"))]
    got = grocery_list([PlanEntry(D1, 1, None)], recipes)
    assert got == [GroceryItem("flour", 2, "dl"), GroceryItem("flour", 300, "g")]


def test_scaling_by_factor_and_rounding() -> None:
    recipes = [recipe(1, 3, Ingredient("rice", 100, "g"))]
    plan = [PlanEntry(D1, 1, None)]
    assert grocery_list(plan, recipes, servings_factor=1.5) == [GroceryItem("rice", 150, "g")]
    assert grocery_list(plan, [recipe(1, 3, Ingredient("rice", 1, "g"))], 1 / 3) == [
        GroceryItem("rice", 0.33, "g")
    ]


def test_free_text_unknown_recipe_and_empty_contribute_nothing() -> None:
    plan = [PlanEntry(D1, None, "takeaway"), PlanEntry(D2, 99, None)]
    assert grocery_list(plan, [recipe(1, 2, Ingredient("a", 1, ""))]) == []
    assert grocery_list([], []) == []


def test_same_recipe_twice_counts_twice() -> None:
    recipes = [recipe(1, 2, Ingredient("oil", 1, "dl"))]
    plan = [PlanEntry(D1, 1, None), PlanEntry(D3, 1, "and more")]
    assert grocery_list(plan, recipes) == [GroceryItem("oil", 2, "dl")]


def test_item_text_formats_quantity() -> None:
    assert item_text(GroceryItem("milk", 2, "l")) == "milk 2 l"
    assert item_text(GroceryItem("egg", 3, "")) == "egg 3"
    assert item_text(GroceryItem("rice", 0.33, "g")) == "rice 0.33 g"
    assert item_text(GroceryItem("salt", 0, "")) == "salt"


def test_iso_week_helpers() -> None:
    assert iso_week(date(2026, 12, 14)) == "2026-W51"
    assert week_range("2026-W51") == (date(2026, 12, 14), date(2026, 12, 20))
    for bad in ("2026-51", "nope", "2026-W54", "2026-W00"):
        try:
            week_range(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
