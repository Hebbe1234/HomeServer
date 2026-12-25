import pytest

from homeserver.source_pages import BadgeRegistry


def test_registers_in_order_with_defaults() -> None:
    reg = BadgeRegistry()
    reg.register_badge("b", "B")
    reg.register_badge("a", "A", lambda repo, settings, clock: 3, entry="card")

    badges = reg.all()

    assert [b.id for b in badges] == ["b", "a"]
    assert badges[0].entry == "badge"
    assert badges[0].count_fn is None
    assert badges[1].entry == "card"


def test_duplicate_id_rejected() -> None:
    reg = BadgeRegistry()
    reg.register_badge("a", "A")
    with pytest.raises(ValueError):
        reg.register_badge("a", "A again")


def test_default_registry_has_a_books_badge_for_storygraph() -> None:
    from homeserver.source_pages import default_badges

    books = [b for b in default_badges.all() if b.id == "storygraph"]
    assert [(b.label, b.entry) for b in books] == [("Books", "badge")]
