"""Admin endpoints, password gated, not linked anywhere in the UI.
No ADMIN_PASSWORD in the env means these stay disabled."""
import asyncio
import hmac
import json

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse

from app.core.config import settings

router = APIRouter()


def _check_password(password: str):
    if not settings.ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Admin access not configured")
    if not hmac.compare_digest(password or "", settings.ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Wrong password")


@router.post("/admin/evals/run")
async def run_evals(x_admin_password: str = Header(default="")):
    """Run the eval suite against the live model, streaming one SSE event per
    case as results come in, then a final summary event."""
    _check_password(x_admin_password)
    from evals.run_evals import CASES, build_model, run_case

    model = build_model()

    async def gen():
        def evt(obj):
            return f"data: {json.dumps(obj)}\n\n"

        yield evt({"type": "start", "total": len(CASES), "model": settings.OPENAI_MODEL})
        passed_count = 0
        tasks = [asyncio.create_task(run_case(model, m, c)) for m, c in CASES]
        for task in asyncio.as_completed(tasks):
            try:
                passed, message, shown = await task
            except Exception as e:
                yield evt({"type": "case", "passed": False, "message": "(case crashed)", "calls": str(e)})
                continue
            passed_count += passed
            yield evt({"type": "case", "passed": passed, "message": message, "calls": shown})
        yield evt({"type": "done", "passed": passed_count, "total": len(CASES)})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
