from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def test_add_list_update_delete(session: Session) -> None:
    repo = Repository(session)
    p = repo.add_parcel("AB12345", "Shoes", T0)
    assert repo.add_parcel("AB12345", "dup", T0) is None
    assert (p.status, p.archived, p.carrier, p.created_at) == ("unknown", False, None, T0)
    assert repo.list_parcels() == [p]
    q = repo.update_parcel(p.id, {"label": "Boots", "archived": True})
    assert q is not None and q.label == "Boots" and q.archived
    assert repo.update_parcel(999, {"label": "x"}) is None
    assert repo.delete_parcel(p.id) and not repo.delete_parcel(p.id)


def test_migration_creates_parcel_table(engine: Engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("parcel")}
    assert {
        "tracking_number",
        "carrier",
        "label",
        "status",
        "status_text",
        "eta",
        "last_event_at",
        "delivered_at",
        "archived",
        "created_at",
    } <= cols
