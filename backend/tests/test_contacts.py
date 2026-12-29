CONTACT_PAYLOAD = {
    "name": "Visitor",
    "email": "visitor@example.com",
    "subject": "Hello",
    "message": "This is a test message.",
}


def _configure_smtp(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "contact_email_to", "owner@example.com")
    monkeypatch.setattr(settings, "contact_email_from", "noreply@example.com")


def test_contact_is_not_sent_when_smtp_unconfigured(client):
    # No database means a submission with no SMTP configured has nowhere to
    # go at all - this must fail loudly (503), never silently succeed.
    response = client.post("/api/contact", json=CONTACT_PAYLOAD)
    assert response.status_code == 503


def test_public_can_submit_contact_message(client, monkeypatch):
    _configure_smtp(monkeypatch)
    sent = {}

    def fake_send(name, email, subject, message):
        sent.update(name=name, email=email, subject=subject, message=message)

    monkeypatch.setattr("app.services.contact_service.send_contact_email", fake_send)

    response = client.post("/api/contact", json=CONTACT_PAYLOAD)
    assert response.status_code == 201
    assert response.json()["success"] is True
    assert sent == CONTACT_PAYLOAD


def test_contact_requires_valid_email(client, monkeypatch):
    _configure_smtp(monkeypatch)
    payload = {**CONTACT_PAYLOAD, "email": "not-an-email"}
    response = client.post("/api/contact", json=payload)
    assert response.status_code == 422


def test_contact_failure_returns_502_not_a_stack_trace(client, monkeypatch):
    _configure_smtp(monkeypatch)

    def fake_send(*args):
        from app.services.email_service import EmailSendError

        raise EmailSendError("Could not send your message right now. Please try again later.")

    monkeypatch.setattr("app.services.contact_service.send_contact_email", fake_send)

    response = client.post("/api/contact", json=CONTACT_PAYLOAD)
    assert response.status_code == 502
    assert response.json()["success"] is False


def test_there_is_no_admin_inbox_for_messages(client, admin_csrf):
    # Nothing is stored, so there is nothing to list/moderate - only POST
    # /api/contact exists now. GET on that same path is 405 Method Not
    # Allowed; the by-id routes don't exist at all, so those are 404.
    assert client.get("/api/contact").status_code == 405
    assert client.patch("/api/contact/1", json={"status": "read"}).status_code == 404
    assert client.delete("/api/contact/1").status_code == 404


import pytest


@pytest.fixture(autouse=True)
def isolate_whatsapp(monkeypatch):
    # Contact routes use neither the retired JSON store nor Supabase.
    for key in ("ACCESS_TOKEN", "PHONE_NUMBER_ID", "TEMPLATE_NAME", "TEMPLATE_LANGUAGE", "TEMPLATE_FIELDS"):
        monkeypatch.delenv("WHATSAPP_" + key, raising=False)


def configure_whatsapp(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "mock-only")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_NAME", "portfolio_contact")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_LANGUAGE", "en_US")


def test_whatsapp_disabled(client):
    assert not client.get("/api/contact/whatsapp").json()["data"]["enabled"]
    assert client.post("/api/contact/whatsapp", json=CONTACT_PAYLOAD).status_code == 503


def test_whatsapp_notification(client, monkeypatch):
    import httpx
    configure_whatsapp(monkeypatch)
    calls = []

    def mock_post(url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"messages": [{"id": "wamid.test", "message_status": "accepted"}]})

    monkeypatch.setattr(httpx, "post", mock_post)
    path = "/api/contact/whatsapp"
    assert client.get(path).json()["data"] == {"enabled": True}
    result = client.post(path, json={**CONTACT_PAYLOAD, "to": "99999"})
    assert result.status_code == 202
    assert calls[0]["to"] == "919456712198"
    params = calls[0]["template"]["components"][0]["parameters"]
    assert params == [{"type": "text", "text": CONTACT_PAYLOAD["message"]}]
    assert client.post(path, json=CONTACT_PAYLOAD).status_code == 429
    assert len(calls) == 1


def test_whatsapp_rejected(client, monkeypatch):
    import httpx
    configure_whatsapp(monkeypatch)
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(
        401, request=httpx.Request("POST", a[0]), json={"error": "private"}))
    result = client.post("/api/contact/whatsapp", json={"message": "Hello"})
    assert result.status_code == 502
    assert "private" not in result.text



def test_whatsapp_rejects_old_template_configuration(client, monkeypatch):
    configure_whatsapp(monkeypatch)
    monkeypatch.setenv("WHATSAPP_TEMPLATE_FIELDS", "name,email,message")
    assert not client.get("/api/contact/whatsapp").json()["data"]["enabled"]
