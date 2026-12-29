from fastapi import APIRouter, Request

from app.core.rate_limit import limiter
from app.schemas.contact import ContactMessageCreate, WhatsAppMessage
from app.services import contact_service
from app.utils.helpers import success_response

router = APIRouter(prefix="/api/contact", tags=["contact"])


@router.post("", status_code=201)
@limiter.limit("5/minute")
def submit_message(request: Request, payload: ContactMessageCreate):
    # Forwarded by email, not stored - there is no database and so no admin
    # inbox to browse later. See services/contact_service.py.
    contact_service.send_message(payload)
    return success_response(None, "Message sent successfully", status_code=201)


@router.get("/whatsapp")
def whatsapp_status():
    response = success_response({"enabled": bool(contact_service.whatsapp_config())})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/whatsapp", status_code=202)
@limiter.limit("3/hour")
@limiter.limit("1/minute")
def submit_whatsapp(request: Request, payload: WhatsAppMessage):
    contact_service.send_whatsapp(payload)
    return success_response(None, "Accepted by WhatsApp", status_code=202)
