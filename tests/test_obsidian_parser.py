from datetime import UTC, datetime

from homeserver.sources.obsidian.parser import parse_note

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def parse(text: str, path: str = "Mappe/Note.md"):  # type: ignore[no-untyped-def]
    return parse_note(path, text.encode(), NOW)


def test_title_from_first_h1_else_file_name() -> None:
    assert parse("intro\n# Min titel\n## Under").title == "Min titel"
    assert parse("ingen overskrift").title == "Note"
    assert parse("## kun h2").title == "Note"


def test_inline_tags_and_frontmatter_tags_merge_without_duplicates() -> None:
    note = parse("---\ntags: [a, '#b']\n---\nTekst #b #c/d og #a\n")
    assert note.tags == ("a", "b", "c/d")


def test_frontmatter_tags_as_list_and_string() -> None:
    assert parse("---\ntags:\n  - x\n  - y\n---\n").tags == ("x", "y")
    assert parse("---\ntags: x, y\n---\n").tags == ("x", "y")


def test_numeric_hash_and_headings_and_urls_are_not_tags() -> None:
    note = parse("# Titel\nsag #123 og http://x.dk/a#frag og a&#38; ok #ægte\n")
    assert note.tags == ("ægte",)


def test_links_strip_alias_and_heading_and_dedupe() -> None:
    note = parse("[[A|alias]] [[B#Afsnit]] [[A]] ![[C.png]] [[D#E|F]]")
    assert note.links == ("A", "B", "C.png", "D")


def test_code_fences_and_inline_code_are_ignored() -> None:
    text = "ok #ja [[Ja]]\n```py\n#nej [[Nej]]\n```\n`#nej2 [[Nej2]]` efter\n~~~\n#nej3\n~~~\n"
    note = parse(text)
    assert note.tags == ("ja",)
    assert note.links == ("Ja",)


def test_unclosed_fence_swallows_the_rest() -> None:
    assert parse("#ja\n```\n#nej\n").tags == ("ja",)


def test_private_via_frontmatter_and_via_tag() -> None:
    assert parse("---\nprivate: true\n---\nx").private
    assert parse("---\nprivate: false\n---\nx").private is False
    assert parse("hej #private").private
    assert parse("---\ntags: [Private]\n---\n").private
    assert parse("hej #privat-ikke").private is False


def test_bad_yaml_is_tolerated() -> None:
    note = parse("---\ntags: [uafsluttet\n: : x\n---\n# Titel\nbrød #ok")
    assert note.title == "Titel"
    assert note.tags == ("ok",)
    assert note.private is False
    assert "brød" in note.text


def test_frontmatter_that_is_not_a_mapping_is_ignored() -> None:
    assert parse("---\n- a\n- b\n---\n# T").title == "T"


def test_danish_characters_and_crlf() -> None:
    note = parse("---\r\ntags: [blåbær]\r\n---\r\n# Æblegrød\r\nSe [[Øl og Ål]] #rødgrød\r\n")
    assert note.title == "Æblegrød"
    assert note.tags == ("blåbær", "rødgrød")
    assert note.links == ("Øl og Ål",)
    assert "\r" not in note.text
    assert not note.text.startswith("---")


def test_sha_and_mtime() -> None:
    a = parse("x")
    assert a.sha == parse("x").sha != parse("y").sha
    assert a.mtime == NOW
    stamped = parse_note("n.md", b"x", 0.0)
    assert stamped.mtime == datetime(1970, 1, 1, tzinfo=UTC)


def test_invalid_utf8_does_not_raise() -> None:
    assert parse_note("n.md", b"# T\xff\xfe", NOW).title == "T\ufffd\ufffd"
