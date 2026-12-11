from email.message import EmailMessage

from homeserver.mail_capture import mail_to_capture, message_parts, sender_allowed

ALLOWED = ["r.hebsgaard@gmail.com", "rhb@kmd.dk"]


def test_sender_allowed_matches_case_insensitive_address():
    assert sender_allowed("R.Hebsgaard@Gmail.com", ALLOWED)
    assert sender_allowed("Rasmus <rhb@kmd.dk>", ALLOWED)


def test_sender_allowed_rejects_lookalike_domain():
    assert not sender_allowed("r.hebsgaard@gmail.com.evil.io", ALLOWED)
    assert not sender_allowed("xr.hebsgaard@gmail.com", ALLOWED)


def test_sender_allowed_uses_address_not_display_name():
    assert not sender_allowed('"r.hebsgaard@gmail.com" <x@evil.io>', ALLOWED)


def test_sender_allowed_rejects_empty_list_and_empty_header():
    assert not sender_allowed("r.hebsgaard@gmail.com", [])
    assert not sender_allowed("", ALLOWED)


def test_mail_to_capture_link_in_body():
    cap = mail_to_capture("Read later", "look at https://example.com/a?b=1 thanks")
    assert cap is not None
    assert cap.url == "https://example.com/a?b=1"
    assert cap.app == "mail"
    assert "Read later" in (cap.text or "")


def test_mail_to_capture_subject_only_is_note():
    cap = mail_to_capture("Buy milk", "")
    assert cap is not None
    assert cap.url is None
    assert cap.text == "Buy milk"
    assert cap.app == "mail"


def test_mail_to_capture_empty_returns_none():
    assert mail_to_capture("", "  \n ") is None


def test_message_parts_prefers_plain_text():
    msg = EmailMessage()
    msg["From"] = "Rasmus <rhb@kmd.dk>"
    msg["Subject"] = "Hello"
    msg.set_content("plain https://example.com")
    msg.add_alternative("<p>html only</p>", subtype="html")
    sender, subject, body = message_parts(msg.as_bytes())
    assert sender == "rhb@kmd.dk"
    assert subject == "Hello"
    assert "plain https://example.com" in body
    assert "html only" not in body


def test_message_parts_strips_html_only_mail():
    msg = EmailMessage()
    msg["From"] = "rhb@kmd.dk"
    msg["Subject"] = "Link"
    msg.set_content('<p>see <a href="https://example.com/x">this</a></p>', subtype="html")
    _, _, body = message_parts(msg.as_bytes())
    assert "https://example.com/x" in body
    assert "<p>" not in body
