

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from models import ExtractedTicket
from services.extractor import extract_ticket


# App setup

app = FastAPI(
    title="Structured Email Extractor",
    description=(
        "Send a raw customer email → get back a structured JSON ticket. "
        "Uses GPT-4o-mini + instructor for validated, type-safe extraction."
    ),
    version="1.0.0",
)



# Request / Response schemas


class ExtractRequest(BaseModel):
    """
    The JSON body you POST to /extract-ticket.

    Example:
        {"email_text": "Hi, I was double-charged on my last invoice..."}
    """
    email_text: str = Field(
        min_length=20,
        max_length=5000,
        description="Raw text of the customer email (20–5000 characters)",
    )


# Routes

@app.get("/", summary="Health check")
def root():
    """Simple health check — useful for load balancers / uptime monitors."""
    return {"status": "ok", "service": "structured-extractor"}


@app.post(
    "/extract-ticket",
    response_model=ExtractedTicket,
    summary="Extract a structured support ticket from a raw email",
)
def extract_ticket_route(body: ExtractRequest) -> ExtractedTicket:
    """
    **How this works:**

    1. FastAPI validates the request body against `ExtractRequest`
       (min 20 chars, max 5000 chars). Bad input → automatic 422 response.

    2. We call `extract_ticket()` which sends the email to GPT-4o-mini
       via the `instructor`-patched OpenAI client.

    3. Instructor validates the model's JSON output against `ExtractedTicket`.
       If the model returns bad data, instructor retries automatically.

    4. FastAPI serialises the `ExtractedTicket` Pydantic model to JSON
       and returns it with status 200.
    """
    try:
        ticket = extract_ticket(body.email_text)
        return ticket
    except Exception as exc:
        # Surface unexpected errors as a clean HTTP 500
        raise HTTPException(status_code=500, detail=str(exc)) from exc
