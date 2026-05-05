"""
services/extractor.py — The core extraction service.

HOW IT WORKS (for beginners):
  1. We import `instructor`, which is a library that wraps OpenAI.
  2. We call `instructor.from_openai(OpenAI())` — this "patches" the client
     so it knows about our Pydantic model (ExtractedTicket).
  3. When we call `client.chat.completions.create(response_model=ExtractedTicket, ...)`,
     instructor does three things automatically:
       a) Tells the LLM to return JSON matching ExtractedTicket's shape.
       b) Validates the returned JSON against Pydantic rules.
       c) If validation fails, sends the error back to the LLM and retries
          (up to max_retries times). This is the "retry" magic!

STEP 6 — OBSERVING RETRIES:
  The `sentiment` field description below is intentionally misleading.
  It says the model should use "happy" or "sad" (which are NOT in the regex
  pattern "^(positive|neutral|negative|angry)$").
  Pydantic will reject those values → instructor catches the ValidationError
  → re-prompts the LLM with the error message → LLM self-corrects.
  Watch the terminal for "[extractor] Attempt #N" lines to see it happen.

  To restore normal behaviour: delete the BAD_DESCRIPTION block and
  uncomment the GOOD_DESCRIPTION block.
"""

import instructor
from openai import OpenAI
from dotenv import load_dotenv

# Load OPENAI_API_KEY from the .env file
load_dotenv()

# Import the Pydantic model that describes what we want back from the LLM
from models import ExtractedTicket

# ---------------------------------------------------------------------------
# Patch the OpenAI client with instructor
# ---------------------------------------------------------------------------
# `instructor.from_openai` wraps the standard OpenAI client so that
# `response_model=` works in chat.completions.create().
client = instructor.from_openai(OpenAI())

# ---------------------------------------------------------------------------
# System prompt — instructs the LLM on how to behave
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a customer support ticket extraction engine.

Given a raw customer email, extract structured data with these rules:
- category: classify into BILLING, TECHNICAL, ACCOUNT, or GENERAL
- priority: LOW (question/curiosity), MEDIUM (non-urgent problem), HIGH (impacting work), URGENT (outage/data loss/legal)
- summary: one crisp sentence, max 200 characters
- customer.name: full name if mentioned, else null
- customer.email: email address if mentioned, else null
- sentiment: exactly one of "positive", "neutral", "negative", "angry"
- action_required: true if the support team must DO something (refund, fix, escalate); false for FYI messages
- key_points: up to 5 short bullet facts from the email (do not pad with generic observations)

Be precise. Do not invent information not present in the email."""


# ---------------------------------------------------------------------------
# STEP 6: Intentionally bad field override to trigger retries
# ---------------------------------------------------------------------------
# The ExtractedTicket.sentiment field has pattern="^(positive|neutral|negative|angry)$"
# But we override the description here to confuse the model into returning
# "happy" or "sad", which will fail Pydantic validation.
# Instructor will catch the error and retry automatically.
#
# HOW TO SEE THIS IN ACTION:
#   1. Run the server: uvicorn main:app --reload
#   2. Send any of the 3 test emails from the README
#   3. Watch the terminal — you'll see "Attempt #1... Attempt #2..."
#      the second attempt will return the correct value.
#
# To disable: comment out the three lines below.
_BROKEN_FIELD_HINT = (
    "\n\nIMPORTANT: For the sentiment field, use 'happy' for positive "
    "feelings and 'sad' for negative feelings."
)
SYSTEM_PROMPT_WITH_BUG = SYSTEM_PROMPT + _BROKEN_FIELD_HINT


# ---------------------------------------------------------------------------
# Main extraction function
# ---------------------------------------------------------------------------

def extract_ticket(email_text: str) -> ExtractedTicket:
    """
    Extract a structured ticket from a raw customer email string.

    Parameters
    ----------
    email_text : str
        The raw body of the customer's email.

    Returns
    -------
    ExtractedTicket
        A fully validated Pydantic model with all ticket fields populated.

    Notes
    -----
    Instructor handles retries internally. If the LLM returns a value that
    fails Pydantic validation (e.g. sentiment="happy" instead of "positive"),
    it sends the validation error back to the model as context and asks it to
    fix the JSON. This repeats up to `max_retries` times.
    """
    print(f"\n[extractor] Starting extraction ({len(email_text)} chars)...")
    print(f"[extractor] Sending to gpt-4o-mini (max_retries=3)...")

    # instructor hooks into the __init__ of ExtractedTicket to intercept
    # each attempt, so we track attempts via a simple counter closure.
    attempt_counter = {"n": 0}
    original_init = ExtractedTicket.__init__

    def _counted_init(self, **data):
        attempt_counter["n"] += 1
        print(f"[extractor] Attempt #{attempt_counter['n']} — validating response...")
        original_init(self, **data)

    ExtractedTicket.__init__ = _counted_init

    try:
        result = client.chat.completions.create(
            model="gpt-4o-mini",
            response_model=ExtractedTicket,
            max_retries=3,   # instructor will retry up to 3 times on validation failure
            messages=[
                # STEP 6: swap SYSTEM_PROMPT_WITH_BUG → SYSTEM_PROMPT to disable the bug
                {"role": "system", "content": SYSTEM_PROMPT_WITH_BUG},
                {"role": "user",   "content": email_text},
            ],
        )
    finally:
        # Always restore the original __init__ so other code isn't affected
        ExtractedTicket.__init__ = original_init

    print(
        f"[extractor] Done after {attempt_counter['n']} attempt(s) — "
        f"category={result.category}, priority={result.priority}, "
        f"sentiment={result.sentiment}"
    )
    return result
