from homeserver.api.tasks import first_step_content


def test_first_step_content_prefixes_the_task() -> None:
    assert first_step_content("Skriv rapport") == "Første skridt: Skriv rapport"


def test_first_step_content_does_not_stack_prefixes() -> None:
    once = first_step_content("Skriv rapport")

    assert first_step_content(once) == once


def test_first_step_content_trims_whitespace() -> None:
    assert first_step_content("  Ring til mor \n") == "Første skridt: Ring til mor"
