import os
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

client = Hindsight(
    api_key=os.getenv("HINDSIGHT_API_KEY"),
    base_url=os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
)
BANK_ID = os.getenv("HINDSIGHT_BANK_ID", "outage-recall")

INCIDENTS = [
    {
        "id": "INC-2026-114",
        "service": "payments-api",
        "content": (
            "Incident INC-2026-114 on payments-api (Azure App Service). "
            "Symptom: HTTP 502 spike and timeouts after release v2.4.1. "
            "Root cause: SQL connection pool exhaustion caused by unclosed async sessions. "
            "FAILED FIX (DO NOT TRY): Auto-scaling App Service instances from 4 to 12 doubled active connections and caused a cascading database lock. "
            "WINNING FIX: Roll back payments-api to v2.4.0, restart the worker pool, and cap SQL max pool size at 50."
        ),
    },
    {
        "id": "INC-2026-109",
        "service": "auth-gateway",
        "content": (
            "Incident INC-2026-109 on auth-gateway (Azure API Management). "
            "Symptom: Sudden 401 Unauthorized errors across all mobile clients. "
            "Root cause: Managed Identity token rotation expired without cache invalidation. "
            "FAILED FIX (DO NOT TRY): Restarting APIM nodes alone kept stale cached tokens. "
            "WINNING FIX: Force-flush the Redis auth token cache, trigger Managed Identity renewal, and verify health endpoint /health/auth."
        ),
    },
    {
        "id": "INC-2026-098",
        "service": "order-processor",
        "content": (
            "Incident INC-2026-098 on order-processor (AKS Kubernetes). "
            "Symptom: Pods stuck in CrashLoopBackOff with exit code 137 (OOMKilled). "
            "Root cause: Large batch invoice PDFs loaded fully into memory instead of streaming. "
            "FAILED FIX (DO NOT TRY): Increasing replica count from 3 to 8 just caused all 8 pods to crash simultaneously. "
            "WINNING FIX: Bump pod memory limit from 1Gi to 2Gi as immediate mitigation and switch PDF parser to streaming chunks."
        ),
    },
    {
        "id": "INC-2026-085",
        "service": "checkout-web",
        "content": (
            "Incident INC-2026-085 on checkout-web (Azure Redis Cache). "
            "Symptom: p99 latency jumped from 120ms to 8.4s during flash sale traffic. "
            "Root cause: Cache stampede when hot product keys expired at the exact same second. "
            "FAILED FIX (DO NOT TRY): Clearing the entire Redis cache made database CPU hit 100%. "
            "WINNING FIX: Enable circuit breaker fallback and apply random TTL jitter (+30 to +120 seconds) on product cache keys."
        ),
    },
    {
        "id": "INC-2026-072",
        "service": "notification-worker",
        "content": (
            "Incident INC-2026-072 on notification-worker (Azure Service Bus). "
            "Symptom: Dead-letter queue grew to 40,000 messages; email alerts delayed 2 hours. "
            "Root cause: Downstream SMTP provider rate-limited batch sends with HTTP 429. "
            "FAILED FIX (DO NOT TRY): Replaying the dead-letter queue at full concurrency triggered a longer provider ban. "
            "WINNING FIX: Throttle worker concurrency to 5, add exponential backoff with jitter, and drain dead-letter queue in batches of 500."
        ),
    },
    {
        "id": "INC-2026-061",
        "service": "inventory-sync",
        "content": (
            "Incident INC-2026-061 on inventory-sync (Azure SQL Database). "
            "Symptom: Midnight batch job failed with SQL deadlock victim errors (Error 1205). "
            "Root cause: Concurrent updates acquiring row locks on warehouse_stock in inconsistent order. "
            "FAILED FIX (DO NOT TRY): Retrying the entire batch immediately worsened lock contention. "
            "WINNING FIX: Sort product IDs ascending before batch updates and pause the analytics sync cron during the 00:00–00:30 UTC window."
        ),
    },
]

if __name__ == "__main__":
    print(f"Seeding {len(INCIDENTS)} incidents into Hindsight bank '{BANK_ID}'...")
    for inc in INCIDENTS:
        client.retain(bank_id=BANK_ID, content=inc["content"])
        print(f"  [OK] Retained {inc['id']} ({inc['service']})")
    print("Done! Your Hindsight memory bank is ready.")