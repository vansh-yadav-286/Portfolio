from app.core.config import settings
from app.schemas.contact import ContactMessageCreate
from app.services.email_service import EmailSendError, send_contact_email
from app.utils.helpers import api_error


def send_message(payload: ContactMessageCreate) -> None:
    if not settings.smtp_configured:
        raise api_error("The contact form is not configured on this server", status_code=503)
    try:
        send_contact_email(payload.name, payload.email, payload.subject, payload.message)
    except EmailSendError as exc:
        raise api_error(str(exc), status_code=502)


# Only the server chooses the destination and the approved template.
def whatsapp_config():
    import os
    import re

    sender = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    template = os.getenv("WHATSAPP_TEMPLATE_NAME", "").strip()
    language = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "").strip()
    fields = os.getenv("WHATSAPP_TEMPLATE_FIELDS", "name,email,message").split(",")
    fields = [field.strip() for field in fields]
    version = os.getenv("WHATSAPP_GRAPH_VERSION", "v25.0").strip()
    if not (sender.isdigit() and token and re.fullmatch(r"[a-z0-9_]+", template)
            and re.fullmatch(r"[a-z]{2,3}(_[A-Z]{2})?", language)
            and re.fullmatch(r"v[0-9]+[.]0", version)
            and sorted(fields) == ["email", "message", "name"]):
        return None
    return sender, token, template, language, fields, version


def send_whatsapp(payload: ContactMessageCreate) -> None:
    import httpx

    config = whatsapp_config()
    if not config:
        raise api_error("WhatsApp notifications unavailable.", 503)
    sender, token, template, language, fields, version = config
    values = [" ".join(str(getattr(payload, key)).split()) for key in fields]
    if not all(values) or sum(map(len, values)) > 900:
        raise api_error("Check your details or shorten your message.", 422)
    body = {
        "messaging_product": "whatsapp",
        "to": "919456712198",
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": value} for value in values],
            }],
        },
    }
    try:
        result = httpx.post(
            f"https://graph.facebook.com/{version}/{sender}/messages",
            json=body, headers={"Authorization": f"Bearer {token}"}, timeout=9,
        )
        result.raise_for_status()
        message = result.json()["messages"][0]
        if message.get("id") and message.get("message_status", "accepted") == "accepted":
            return
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        pass
    raise api_error("WhatsApp submission could not be confirmed.", 502)
