from datetime import date, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.meals.grocery import (
    GroceryNotConfigured,
    current_week,
    item_text,
    push_grocery,
    week_items,
)
from homeserver.meals.repo import (
    Ingredient,
    MealsRepo,
    PlanEntry,
    Recipe,
    UnknownRecipeError,
)
from homeserver.sources.todoist.client import TodoistWriteError
from homeserver.store.repo import Repository

router = APIRouter(prefix="/meals")


class IngredientModel(BaseModel):
    name: str = Field(max_length=200)
    qty: float = Field(ge=0)
    unit: str = Field(default="", max_length=32)

    @field_validator("name")
    @classmethod
    def _named(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
        return v


class RecipeIn(BaseModel):
    name: str = Field(max_length=200)
    servings: int = Field(ge=1)
    ingredients: list[IngredientModel] = []
    notes: str = ""

    @field_validator("name")
    @classmethod
    def _named(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
        return v


class RecipeOut(RecipeIn):
    id: int

    @classmethod
    def of(cls, r: Recipe) -> "RecipeOut":
        return cls(
            id=r.id,
            name=r.name,
            servings=r.servings,
            ingredients=[
                IngredientModel(name=i.name, qty=i.qty, unit=i.unit) for i in r.ingredients
            ],
            notes=r.notes,
        )


class PlanIn(BaseModel):
    recipe_id: int | None = None
    free_text: str | None = Field(default=None, max_length=500)


class PlanOut(BaseModel):
    date: date
    recipe_id: int | None
    free_text: str | None

    @classmethod
    def of(cls, e: PlanEntry) -> "PlanOut":
        return cls(date=e.day, recipe_id=e.recipe_id, free_text=e.free_text)


def _ingredients(body: RecipeIn) -> list[Ingredient]:
    return [Ingredient(i.name, i.qty, i.unit) for i in body.ingredients]


@router.get("/recipes")
def list_recipes(repo: Annotated[Repository, Depends(get_repo)]) -> list[RecipeOut]:
    return [RecipeOut.of(r) for r in MealsRepo(repo.session).list_recipes()]


@router.post("/recipes", status_code=201)
def add_recipe(body: RecipeIn, repo: Annotated[Repository, Depends(get_repo)]) -> RecipeOut:
    r = MealsRepo(repo.session).add_recipe(body.name, body.servings, _ingredients(body), body.notes)
    repo.session.commit()
    return RecipeOut.of(r)


@router.put("/recipes/{recipe_id}")
def update_recipe(
    recipe_id: int, body: RecipeIn, repo: Annotated[Repository, Depends(get_repo)]
) -> RecipeOut:
    r = MealsRepo(repo.session).update_recipe(
        recipe_id, body.name, body.servings, _ingredients(body), body.notes
    )
    if r is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    repo.session.commit()
    return RecipeOut.of(r)


@router.delete("/recipes/{recipe_id}", status_code=204)
def delete_recipe(recipe_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    """Plan entries with free text keep it; entries that only used the recipe are removed."""
    if not MealsRepo(repo.session).delete_recipe(recipe_id):
        raise HTTPException(status_code=404, detail="unknown recipe")
    repo.session.commit()
    return Response(status_code=204)


class Dinner(BaseModel):
    date: date
    name: str  # the recipe's name, or the free text when no recipe is set
    recipe_id: int | None


class MealsToday(BaseModel):
    today: Dinner | None
    tomorrow: Dinner | None


@router.get("/today")
def meals_today(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> MealsToday:
    """Tonight's dinner and tomorrow's (local dates); each is null when nothing is planned."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    tomorrow = today + timedelta(days=1)
    meals = MealsRepo(repo.session)
    names = {r.id: r.name for r in meals.list_recipes()}
    found: dict[date, Dinner] = {}
    for e in meals.get_plan(today, tomorrow):
        name = names.get(e.recipe_id) if e.recipe_id is not None else None
        name = name or e.free_text
        if name:
            found[e.day] = Dinner(date=e.day, name=name, recipe_id=e.recipe_id)
    return MealsToday(today=found.get(today), tomorrow=found.get(tomorrow))


@router.get("/plan")
def get_plan(
    repo: Annotated[Repository, Depends(get_repo)],
    start: Annotated[date, Query(alias="from")],
    to: date,
) -> list[PlanOut]:
    if to < start:
        raise HTTPException(status_code=422, detail="'to' is before 'from'")
    return [PlanOut.of(e) for e in MealsRepo(repo.session).get_plan(start, to)]


@router.put("/plan/{day}")
def set_plan(day: date, body: PlanIn, repo: Annotated[Repository, Depends(get_repo)]) -> PlanOut:
    text = body.free_text.strip() if body.free_text else None
    if body.recipe_id is None and not text:
        raise HTTPException(status_code=422, detail="give a recipe_id or free_text")
    try:
        entry = MealsRepo(repo.session).set_plan(day, body.recipe_id, text or None)
    except UnknownRecipeError:
        raise HTTPException(status_code=404, detail="unknown recipe") from None
    repo.session.commit()
    return PlanOut.of(entry)


@router.delete("/plan/{day}", status_code=204)
def clear_plan(day: date, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not MealsRepo(repo.session).clear_plan(day):
        raise HTTPException(status_code=404, detail="nothing planned that day")
    repo.session.commit()
    return Response(status_code=204)


class GroceryItemOut(BaseModel):
    name: str
    qty: float
    unit: str
    text: str


class GroceryOut(BaseModel):
    week: str
    items: list[GroceryItemOut]


class PushOut(BaseModel):
    week: str
    created: int
    skipped: int


def _week(request: Request, week: str | None) -> str:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return week or current_week(settings, clock.now())


@router.get("/grocery")
def get_grocery(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    week: str | None = None,
    factor: Annotated[float, Query(gt=0)] = 1.0,
) -> GroceryOut:
    """The merged grocery list of an ISO week (`2026-W51`, default this week); pushes nothing."""
    wk = _week(request, week)
    try:
        items = week_items(repo, wk, factor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return GroceryOut(
        week=wk,
        items=[
            GroceryItemOut(name=i.name, qty=i.qty, unit=i.unit, text=item_text(i)) for i in items
        ],
    )


@router.post("/grocery/push")
async def push_grocery_list(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    week: str | None = None,
    factor: Annotated[float, Query(gt=0)] = 1.0,
) -> PushOut:
    """Create one Todoist task per grocery item of the week; items pushed before are skipped."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        result = await push_grocery(repo, settings, clock.now(), _week(request, week), factor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except GroceryNotConfigured:
        raise HTTPException(status_code=503, detail="todoist is not configured") from None
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    return PushOut(week=result.week, created=result.created, skipped=result.skipped)
