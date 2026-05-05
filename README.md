# Day 7 — Production-Grade Structured Email Extractor

A FastAPI service that turns messy customer emails into clean, validated JSON
using **GPT-4o-mini** + **instructor** (automatic retry on bad LLM output).

---

## Project Layout

```
day_7_structured_extractor/
├── main.py               # FastAPI app + /extract-ticket route
├── models.py             # Pydantic v2 schemas (Priority, Category, ExtractedTicket)
├── services/
│   └── extractor.py      # instructor-patched OpenAI client + extract_ticket()
├── requirements.txt
├── .env                  # put your real OPENAI_API_KEY here (never commit!)
└── .gitignore
```

---

## Quick Start

```bash
# 1. Activate the virtual environment
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Mac/Linux

# 2. Add your key to .env
# OPENAI_API_KEY=sk-...

# 3. Start the server
uvicorn main:app --reload

# 4. Open the interactive API docs
#    http://127.0.0.1:8000/docs
```

---

## How instructor + Pydantic work together

```
Your code          instructor          OpenAI API
-----------        -----------         ----------
extract_ticket()
  |
  +-> client.chat.completions.create(
        response_model=ExtractedTicket,   <- 1. instructor builds a JSON schema
        max_retries=3
      )
                        |
                        +-> POST /v1/chat/completions ──> GPT-4o-mini
                                                              |
                        <-- raw JSON <─────────────────────────
                        |
                        +-> Pydantic validates JSON against ExtractedTicket
                              |
                              +-- PASS -> return ExtractedTicket instance
                              |
                              +-- FAIL -> send ValidationError back to LLM
                                          --> GPT retries with error context
                                          <-- fixed JSON (up to max_retries)
```

---

## Test Email 1 — Polite billing question

**Expected:** priority=LOW, category=BILLING, sentiment=neutral, action_required=False

```bash
curl -X POST http://127.0.0.1:8000/extract-ticket \
  -H "Content-Type: application/json" \
  -d "{\"email_text\": \"Hello, my name is Sarah Thompson and I can be reached at sarah.thompson@example.com. I noticed my invoice from last month shows a charge of $49.99 under the label Pro Plan Upgrade but I am currently on the Basic plan and have not requested any upgrade. Could you please clarify what this charge is for? I am not in a rush, just want to make sure everything is correct before my next billing cycle. Thank you so much for your help!\"}"
```

**Expected response shape:**
```json
{
  "category": "BILLING",
  "priority": "LOW",
  "summary": "Customer Sarah Thompson queries an unexpected $49.99 Pro Plan charge on her Basic plan account.",
  "customer": { "name": "Sarah Thompson", "email": "sarah.thompson@example.com" },
  "sentiment": "neutral",
  "action_required": false,
  "key_points": [
    "Invoice shows $49.99 Pro Plan Upgrade charge",
    "Customer is on Basic plan, never requested upgrade",
    "Wants clarification before next billing cycle"
  ]
}
```

---

## Test Email 2 — Angry server-down complaint

**Expected:** priority=URGENT, category=TECHNICAL, sentiment=angry, action_required=True

```bash
curl -X POST http://127.0.0.1:8000/extract-ticket \
  -H "Content-Type: application/json" \
  -d "{\"email_text\": \"This is absolutely unacceptable. My name is David Kim and I am the CTO of Apex Solutions (david.kim@apexsolutions.io). Your platform has been completely DOWN for the past 4 hours. We have a live demo with a Fortune 500 client in 2 hours and your outage is going to cost us a $500,000 contract. None of your status page updates are accurate. Our entire engineering team is blocked. I have already escalated this to our legal team. I demand an immediate response and root cause analysis within the hour. This is a CRITICAL production outage.\"}"
```

**Expected response shape:**
```json
{
  "category": "TECHNICAL",
  "priority": "URGENT",
  "summary": "CTO David Kim reports a 4-hour platform outage blocking a $500K demo and threatening legal action.",
  "customer": { "name": "David Kim", "email": "david.kim@apexsolutions.io" },
  "sentiment": "angry",
  "action_required": true,
  "key_points": [
    "Platform has been down for 4 hours",
    "Live Fortune 500 demo in 2 hours at risk",
    "$500,000 contract on the line",
    "Status page inaccurate",
    "Legal team has been notified"
  ]
}
```

---

## Test Email 3 — Vague general inquiry (sparse customer info)

**Expected:** category=GENERAL, customer.name=null, customer.email=null

```bash
curl -X POST http://127.0.0.1:8000/extract-ticket \
  -H "Content-Type: application/json" \
  -d "{\"email_text\": \"Hi there, I was wondering if you guys offer any kind of student discount or nonprofit pricing? I am helping my school set up some software and we have a very limited budget. Also do you have an API that we can integrate with our existing system? Not sure if this is the right place to ask but figured I would reach out. Thanks\"}"
```

**Expected response shape:**
```json
{
  "category": "GENERAL",
  "priority": "LOW",
  "summary": "Anonymous user asks about student/nonprofit discounts and API availability for a school project.",
  "customer": { "name": null, "email": null },
  "sentiment": "neutral",
  "action_required": false,
  "key_points": [
    "Asking about student or nonprofit pricing",
    "Setting up software for a school",
    "Interested in API integration"
  ]
}
```

---

## Step 6 — Watching Retries in Action

The `services/extractor.py` file has an **intentional bug** that nudges the LLM
to return `sentiment="happy"` or `"sad"`. Those values fail the Pydantic regex
`^(positive|neutral|negative|angry)$`.

When you run the server and POST a test email, watch the terminal:

```
[extractor] Starting extraction (312 chars)...
[extractor] Sending to gpt-4o-mini (max_retries=3)...
[extractor] Attempt #1 — validating response...
  # Pydantic: sentiment must match pattern ^(positive|neutral|negative|angry)$
  # instructor sends the error back to GPT-4o-mini automatically...
[extractor] Attempt #2 — validating response...
[extractor] Done after 2 attempt(s) — category=BILLING, priority=LOW, sentiment=neutral
```

To **disable the bug**, open `services/extractor.py` and in `extract_ticket()`
change:

```python
# From (buggy):
{"role": "system", "content": SYSTEM_PROMPT_WITH_BUG},

# To (normal):
{"role": "system", "content": SYSTEM_PROMPT},
```

---

## Step 7 — What Production Would Add

| Feature | Why |
|---|---|
| **Cost tracking** | Log `response.usage.total_tokens` per call; multiply by GPT-4o-mini pricing to track spend per customer / endpoint |
| **Email hash cache** | SHA-256 hash the email body -> store result in Redis. Identical emails skip the LLM call entirely |
| **Async bulk uploads** | Use FastAPI BackgroundTasks or a queue (Celery, ARQ) for processing thousands of archived emails without blocking |
| **DB write** | Replace `return ticket` with `db.tickets.insert(ticket.model_dump())` — persist to Postgres/MongoDB so tickets are queryable, assignable, and trackable |

---

## Why This Pattern Is Worth ~$3,000 per Freelance Gig

Structured extraction pipelines solve a problem every mid-size company has but
no off-the-shelf SaaS fully covers: turning **unstructured text** (emails, PDFs,
Slack messages) into **queryable, routable, automatable data**. The instructor +
Pydantic + FastAPI stack lets a freelancer deliver a production-ready,
self-healing extraction API in a weekend — with automatic retries, type-safe
schemas, and a fully documented HTTP interface — value that would otherwise
require a team of engineers and months of custom NLP work. Clients pay for the
*outcome* (automated triage, zero manual data entry, integration-ready JSON),
not the hours, which is exactly why the price point holds even for a short
engagement.
