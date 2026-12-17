import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from groq import Groq
from hindsight_client import Hindsight

load_dotenv()

app = FastAPI(title="OutageRecall")
app.mount("/static", StaticFiles(directory="static"), name="static")

BANK_ID = os.getenv("HINDSIGHT_BANK_ID", "outage-recall")
MODEL = "openai/gpt-oss-120b"

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
hindsight = Hindsight(
    api_key=os.getenv("HINDSIGHT_API_KEY"),
    base_url=os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
)


class DiagnoseRequest(BaseModel):
    service: str
    error_log: str


class FeedbackRequest(BaseModel):
    incident_id: str
    service: str
    symptom: str
    failed_fix: str
    winning_fix: str


import re



def extract_memory_text(recall_response, service: str = "", max_chars: int = 4500) -> tuple[str, list[str]]:
    """Extracts unique recalled facts, prioritizes service matches, and returns incident IDs."""
    results = getattr(recall_response, "results", None) or []
    seen = set()
    matched_chunks = []
    other_chunks = []
    incident_ids = []
    svc = service.lower().strip()

    for item in results:
        text = getattr(item, "text", None) or (item.get("text") if isinstance(item, dict) else str(item))
        if not text:
            continue
        cleaned = text.strip()
        norm = re.sub(r"\s+", " ", cleaned.lower())
        if norm in seen:
            continue
        seen.add(norm)

        if svc and svc in norm:
            matched_chunks.append(cleaned)
        else:
            other_chunks.append(cleaned)

        for inc_id in re.findall(r"INC-\d{4}-\d{3}", cleaned):
            if inc_id not in incident_ids:
                incident_ids.append(inc_id)

    ordered = matched_chunks + other_chunks
    combined = "\n---\n".join(ordered)
    return (combined[:max_chars] if combined else "No matching past incidents found."), incident_ids


@app.post("/diagnose")
def diagnose(req: DiagnoseRequest):
    try:
        # 1. Recall relevant past outages from Hindsight (deduplicated)
        query = f"{req.service} {req.error_log}"
        recalled = hindsight.recall(bank_id=BANK_ID, query=query)
        memory_text, recalled_ids = extract_memory_text(recalled, service=req.service)

        # Check if the service name or strong keywords actually appear in recalled memory
        has_match = bool(recalled_ids) and (
            req.service.lower() in memory_text.lower()
            or any(word in memory_text.lower() for word in req.error_log.lower().split() if len(word) > 5)
        )
        confidence_label = f"High Confidence Match ({', '.join(recalled_ids[:2])})" if has_match else "No Prior Incident Found"

        # 2. Stateless LLM (NO memory - the "Before" panel)
        stateless_resp = groq_client.chat.completions.create(
            model=MODEL,
            max_tokens=1500,
            messages=[
                {
                    "role": "system",
                    "content": "You are an SRE assistant. Give concise troubleshooting steps for the incident below.",
                },
                {
                    "role": "user",
                    "content": f"Service: {req.service}\nError Log: {req.error_log}",
                },
            ],
        )

        # 3. Memory-Enabled LLM (WITH Hindsight - the "After" panel)
        memory_resp = groq_client.chat.completions.create(
            model=MODEL,
            max_tokens=1500,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are OutageRecall, an incident response copilot with organizational memory. "
                        "Use ONLY the recalled past incidents below that directly match this service/symptom. "
                        "If none of the recalled incidents match this exact alert, clearly say 'No matching past incident found' "
                        "and provide general Azure SRE guidance instead of forcing a wrong match. "
                        "Otherwise, respond concisely in clean Markdown with:\n"
                        "1. **Matched Incident(s)** (ID + 1-line summary).\n"
                        "2. **What NOT to do** (failed fixes that worsened the outage).\n"
                        "3. **Winning Fix Runbook** (compact table of exact steps).\n"
                        "4. **Verification Metric** (1 line confirming recovery)."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Service: {req.service}\n"
                        f"Error Log: {req.error_log}\n\n"
                        f"Recalled Past Incidents:\n{memory_text}"
                    ),
                },
            ],
        )
        memory_answer = memory_resp.choices[0].message.content
        # Strict badge check: match what the LLM actually concluded
        said_no_match = "no matching past incident" in memory_answer.lower()
        service_matched = req.service.lower() in memory_text.lower()
        has_match = (not said_no_match) and bool(recalled_ids) and service_matched
        confidence_label = (
            f"High Confidence Match ({', '.join(recalled_ids[:2])})"
            if has_match
            else "No Prior Incident Found"
        )

        return {
            "stateless_answer": stateless_resp.choices[0].message.content,
            "memory_answer": memory_resp.choices[0].message.content,
            "memory_answer": memory_answer,
            "recalled_memory": memory_text,
            "confidence": confidence_label,
            "has_match": has_match,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/")
def serve_home():
    return FileResponse("static/index.html")



@app.post("/feedback")
def save_feedback(req: FeedbackRequest):
    try:
        content = (
            f"Incident {req.incident_id} on {req.service}. "
            f"Symptom: {req.symptom}. "
            f"FAILED FIX (DO NOT TRY): {req.failed_fix}. "
            f"WINNING FIX: {req.winning_fix}."
        )
        hindsight.retain(bank_id=BANK_ID, content=content)
        return {"status": "saved", "message": f"Retained {req.incident_id} into Hindsight memory."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))