import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.auth import get_current_user
from app.db.models import Message, User
from app.db.session import SessionLocal
from app.graph import graph as rita_graph

router = APIRouter()

ERROR_REPLY = "I encountered an error. Please try again!"


def _persist_pair(user_id: int, phone_number, text: str, reply_text: str):
    """Save the incoming/outgoing message rows; returns their ids (or Nones)."""
    db = SessionLocal()
    try:
        incoming = Message(
            user_id=user_id,
            phone_number=phone_number,
            message_text=text,
            direction="incoming",
            source="web",
            created_at=datetime.utcnow(),
        )
        outgoing = Message(
            user_id=user_id,
            phone_number=phone_number,
            message_text=reply_text,
            direction="outgoing",
            source="web",
            created_at=datetime.utcnow(),
        )
        db.add_all([incoming, outgoing])
        db.commit()
        db.refresh(incoming)
        db.refresh(outgoing)
        return incoming.id, outgoing.id
    except Exception as e:
        print(f"Error saving chat messages: {e}")
        db.rollback()
        return None, None
    finally:
        db.close()


def _evt(obj) -> str:
    """Format one SSE event."""
    return f"data: {json.dumps(obj)}\n\n"


# tool name -> friendly status label shown while the agent works
TOOL_LABELS = {
    "log_water": "logging water",
    "log_food": "logging food",
    "get_status": "checking today's totals",
    "get_history": "reading your week",
    "get_usual_foods": "looking up your usual",
    "list_today_logs": "checking today's log",
    "undo_last_log": "removing an entry",
    "set_water_goal": "updating your water goal",
    "set_nutrition_goals": "updating your goals",
    "update_profile": "updating your profile",
    "set_water_reminder": "setting reminders",
    "get_reminder_info": "checking reminders",
}


def _tool_label(name: str, args_preview: str) -> str:
    if name == "log_food" and args_preview:
        return f"logging {args_preview}"
    return TOOL_LABELS.get(name, "working...")


def _sse(gen) -> StreamingResponse:
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream_reply_events(user: User, agent_message: str, stored_incoming: str):
    """One agent turn as SSE: token events while it generates, then done."""
    parts = []
    try:
        async for event in rita_graph.stream_chat(user.id, agent_message):
            if event["type"] == "tool":
                label = _tool_label(event["name"], event.get("args_preview", ""))
                yield _evt({"type": "tool", "label": label})
            elif event["type"] == "token":
                parts.append(event["text"])
                yield _evt({"type": "token", "text": event["text"]})
    except Exception as e:
        print(f"Error streaming chat for user {user.id}: {e}")
        if not parts:
            parts.append(ERROR_REPLY)
            yield _evt({"type": "token", "text": ERROR_REPLY})

    reply = "".join(parts).strip() or "I'm here to help you track your water and food!"
    incoming_id, outgoing_id = _persist_pair(user.id, user.phone_number, stored_incoming, reply)
    yield _evt({
        "type": "done",
        "reply": reply,
        "incoming_message_id": incoming_id,
        "outgoing_message_id": outgoing_id,
    })


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
    data: Optional[dict] = None
    reminders: Optional[List[str]] = None
    incoming_message_id: Optional[int] = None
    outgoing_message_id: Optional[int] = None


def _validate_text(text: str) -> Optional[str]:
    """Returns a canned reply if the message can't be sent to the agent."""
    if not text:
        return "Say something and I'll help you track it!"
    if len(text) > 2000:
        return "That message is a bit long for me, keep it under 2000 characters."
    return None


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, current_user: User = Depends(get_current_user)):
    """Non-streaming chat: used by the SMS webhook and as a simple API."""
    text = (request.message or "").strip()
    canned = _validate_text(text)
    if canned:
        return ChatResponse(reply=canned)

    try:
        reply_text = await rita_graph.run_chat(current_user.id, text)
    except Exception as e:
        print(f"Error running chat graph for user {current_user.id}: {e}")
        return ChatResponse(reply=ERROR_REPLY)

    incoming_message_id, outgoing_message_id = _persist_pair(
        current_user.id, current_user.phone_number, text, reply_text
    )

    return ChatResponse(
        reply=reply_text,
        incoming_message_id=incoming_message_id,
        outgoing_message_id=outgoing_message_id,
    )


@router.post("/chat/stream")
async def chat_stream(request: ChatRequest, current_user: User = Depends(get_current_user)):
    """Streaming chat for the web UI: token events, then one done event."""
    text = (request.message or "").strip()

    async def gen():
        canned = _validate_text(text)
        if canned:
            yield _evt({"type": "done", "reply": canned})
            return
        async for event in _stream_reply_events(current_user, text, stored_incoming=text):
            yield event

    return _sse(gen())


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024


@router.post("/chat/photo")
async def chat_photo(photo: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    """Photo logging: vision reads the photo, then the normal agent logs
    each item. Only the text analysis is kept, not the image."""
    from app.graph.vision import estimate_meal

    content_type = (photo.content_type or "").lower()
    image_bytes = await photo.read()

    async def gen():
        if content_type not in ALLOWED_IMAGE_TYPES:
            yield _evt({"type": "done", "reply": "I can only read JPEG, PNG, or WebP photos, try a different format."})
            return
        if len(image_bytes) > MAX_IMAGE_BYTES:
            yield _evt({"type": "done", "reply": "That photo is too large, keep it under 8MB."})
            return

        try:
            estimate = await estimate_meal(image_bytes, content_type)
        except Exception as e:
            print(f"Vision error for user {current_user.id}: {e}")
            yield _evt({"type": "done", "reply": "I couldn't read that photo. Please try again!"})
            return

        if not estimate.items:
            note = estimate.note or "I couldn't spot any food in that photo."
            reply = f"{note} Try a clearer shot of the food."
            _persist_pair(current_user.id, current_user.phone_number, "[sent a photo]", reply)
            yield _evt({"type": "done", "reply": reply})
            return

        item_lines = "; ".join(
            f"{i.name} ({i.calories} cal, {i.protein_g:g}g protein, {i.fat_g:g}g fat, {i.carbs_g:g}g carbs)"
            for i in estimate.items
        )
        agent_message = (
            f"I just sent you a photo of my food. Photo analysis: {estimate.note} "
            f"Identified items: {item_lines}. Log each item for me."
        )

        async for event in _stream_reply_events(
            current_user, agent_message, stored_incoming=f"[photo] {estimate.note}"
        ):
            yield event

    return _sse(gen())
