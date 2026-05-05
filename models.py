"""
models.py — Pydantic v2 data schemas for the structured ticket extractor.

These schemas define exactly what shape the LLM must return.
Instructor uses them to validate and re-try if the model returns bad data.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Priority(str, Enum):
    """How urgently does this ticket need attention?"""
    LOW    = "LOW"      # general question, curiosity
    MEDIUM = "MEDIUM"   # problem exists but not blocking work
    HIGH   = "HIGH"     # actively impacting the customer's work
    URGENT = "URGENT"   # outage, data loss, legal, billing fraud


class Category(str, Enum):
    """What department should handle this ticket?"""
    BILLING   = "BILLING"    # invoices, charges, refunds
    TECHNICAL = "TECHNICAL"  # bugs, errors, performance
    ACCOUNT   = "ACCOUNT"    # login, permissions, profile
    GENERAL   = "GENERAL"    # everything else


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class CustomerInfo(BaseModel):
    """Who sent the email? Both fields are optional — emails often lack one."""
    name:  Optional[str] = Field(None, description="Full name of the customer, if mentioned")
    email: Optional[str] = Field(None, description="Email address of the customer, if mentioned")


# ---------------------------------------------------------------------------
# Main extraction target
# ---------------------------------------------------------------------------

class ExtractedTicket(BaseModel):
    """
    The complete structured ticket extracted from a raw customer email.

    Instructor patches the OpenAI client so it calls the API, validates
    the JSON response against this model, and retries automatically if
    validation fails (up to max_retries attempts).
    """

    category: Category = Field(
        description="Which department should handle this ticket"
    )

    priority: Priority = Field(
        description=(
            "LOW=question/curiosity, MEDIUM=non-urgent problem, "
            "HIGH=impacting work, URGENT=outage/data-loss/legal"
        )
    )

    summary: str = Field(
        max_length=200,
        description="One crisp sentence summarising the ticket (max 200 chars)"
    )

    customer: CustomerInfo = Field(
        description="Name and email extracted from the message"
    )

    sentiment: str = Field(
        description='Exactly one of: "positive", "neutral", "negative", "angry"',
        pattern=r"^(positive|neutral|negative|angry)$",   # ← Pydantic v2 regex
    )

    action_required: bool = Field(
        description=(
            "True if support must DO something (refund, fix, escalate). "
            "False for FYI / informational messages."
        )
    )

    key_points: list[str] = Field(
        max_length=5,
        description="Up to 5 short bullet facts extracted from the email"
    )
