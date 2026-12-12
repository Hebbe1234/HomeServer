"""Storage for the meal planner: recipes and the dinner plan.

Deleting a recipe that is used in the plan: plan entries that also carry free text keep that
text (their recipe is cleared); entries that only referenced the recipe are removed.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from homeserver.store.models import MealPlanRow, RecipeRow


class UnknownRecipeError(LookupError):
    """A plan entry referred to a recipe id that does not exist."""


@dataclass(frozen=True)
class Ingredient:
    name: str
    qty: float
    unit: str = ""


@dataclass(frozen=True)
class Recipe:
    id: int
    name: str
    servings: int
    ingredients: list[Ingredient]
    notes: str


@dataclass(frozen=True)
class PlanEntry:
    day: date
    recipe_id: int | None
    free_text: str | None


def _recipe(row: RecipeRow) -> Recipe:
    return Recipe(
        id=row.id,
        name=row.name,
        servings=row.servings,
        ingredients=[
            Ingredient(str(i["name"]), float(i["qty"]), str(i.get("unit", "")))
            for i in row.ingredients
        ],
        notes=row.notes,
    )


def _dump(ingredients: list[Ingredient]) -> list[dict[str, object]]:
    return [{"name": i.name, "qty": i.qty, "unit": i.unit} for i in ingredients]


class MealsRepo:
    def __init__(self, session: Session) -> None:
        self._s = session

    def add_recipe(
        self, name: str, servings: int, ingredients: list[Ingredient], notes: str
    ) -> Recipe:
        row = RecipeRow(name=name, servings=servings, ingredients=_dump(ingredients), notes=notes)
        self._s.add(row)
        self._s.flush()
        return _recipe(row)

    def update_recipe(
        self, recipe_id: int, name: str, servings: int, ingredients: list[Ingredient], notes: str
    ) -> Recipe | None:
        row = self._s.get(RecipeRow, recipe_id)
        if row is None:
            return None
        row.name, row.servings, row.notes = name, servings, notes
        row.ingredients = _dump(ingredients)
        self._s.flush()
        return _recipe(row)

    def get_recipe(self, recipe_id: int) -> Recipe | None:
        row = self._s.get(RecipeRow, recipe_id)
        return None if row is None else _recipe(row)

    def list_recipes(self) -> list[Recipe]:
        return [
            _recipe(r)
            for r in self._s.scalars(select(RecipeRow).order_by(RecipeRow.name, RecipeRow.id))
        ]

    def delete_recipe(self, recipe_id: int) -> bool:
        if self._s.get(RecipeRow, recipe_id) is None:
            return False
        self._s.execute(
            delete(MealPlanRow).where(
                MealPlanRow.recipe_id == recipe_id, MealPlanRow.free_text.is_(None)
            )
        )
        self._s.execute(
            update(MealPlanRow).where(MealPlanRow.recipe_id == recipe_id).values(recipe_id=None)
        )
        self._s.execute(delete(RecipeRow).where(RecipeRow.id == recipe_id))
        self._s.expire_all()
        return True

    def set_plan(self, day: date, recipe_id: int | None, free_text: str | None) -> PlanEntry:
        """Set the dinner of `day`, replacing what was there."""
        if recipe_id is not None and self._s.get(RecipeRow, recipe_id) is None:
            raise UnknownRecipeError(recipe_id)
        row = self._s.get(MealPlanRow, day)
        if row is None:
            row = MealPlanRow(day=day)
            self._s.add(row)
        row.recipe_id, row.free_text = recipe_id, free_text
        self._s.flush()
        return PlanEntry(day, recipe_id, free_text)

    def clear_plan(self, day: date) -> bool:
        row = self._s.get(MealPlanRow, day)
        if row is None:
            return False
        self._s.delete(row)
        self._s.flush()
        return True

    def get_plan(self, start: date, end: date) -> list[PlanEntry]:
        """Entries with `start <= day <= end`, by date."""
        stmt = (
            select(MealPlanRow)
            .where(MealPlanRow.day >= start, MealPlanRow.day <= end)
            .order_by(MealPlanRow.day)
        )
        return [PlanEntry(r.day, r.recipe_id, r.free_text) for r in self._s.scalars(stmt)]
