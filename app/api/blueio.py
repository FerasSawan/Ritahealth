from fastapi import APIRouter, Request, HTTPException, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, Dict, List
from datetime import datetime
import hmac
import httpx
import asyncio
import json
from sqlalchemy.orm import Session
from app.graph import graph as rita_graph
from app.db.session import SessionLocal, get_db
from app.db.models import User, Message
from sqlalchemy import or_
from app.services.phone import normalize_phone_number
from app.core.config import settings
from app.core.auth import get_current_user
from app.services import message_bus

router = APIRouter()

# Based on https://blooio.com/integrations/api
BLUEIO_API_KEY = settings.BLUEIO_API_KEY  # Can be None if not configured
BLUEIO_API_BASE_URL = settings.BLUEIO_API_BASE_URL or "https://backend.blooio.com/v1/api"  # Default URL if not set

# keep refs to background sends so they don't get garbage collected mid-flight
_send_tasks: set = set()

def _spawn_send_task(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _send_tasks.add(task)
    def _on_done(t: asyncio.Task):
        _send_tasks.discard(t)
        if not t.cancelled() and t.exception():
            print(f"[Blooio] Background send failed: {t.exception()}")
    task.add_done_callback(_on_done)
    return task

class BlueIOWebhookPayload(BaseModel):
    """Expected webhook payload from BlueIO"""
    message_id: Optional[str] = None
    from_number: Optional[str] = None
    to_number: Optional[str] = None
    message_text: Optional[str] = None
    timestamp: Optional[str] = None

async def run_chat_for_blueio(user_id: str, message: str) -> str:
    """Run the chat pipeline for BlueIO messages - same graph and thread as web
    chat, so SMS and web share one conversation."""
    try:
        return await rita_graph.run_chat(int(user_id), message)
    except Exception as e:
        print(f"[Blooio] Chat pipeline error for user {user_id}: {e}")
        return "Sorry, I encountered an error. Please try again!"

@router.post("/blueio/webhook")
async def blueio_webhook(request: Request):
    """Incoming message webhook from Blooio."""
    # no secret configured means the webhook stays off
    if not settings.BLUEIO_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Webhook not configured")
    provided_secret = request.headers.get("X-Webhook-Secret", "")
    if not hmac.compare_digest(provided_secret, settings.BLUEIO_WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    try:
        try:
            payload = await request.json()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {str(e)}")

        # Blooio webhook payload structure:
        # {
        #   "event": "message.received",
        #   "message_id": "IsoSZhEbeQdAmufEXhZ9B",
        #   "external_id": "+13347280520",  # Phone number in +1XXXXXXXXXX format
        #   "text": "Hello world",
        #   "attachments": [],
        #   "protocol": "imessage",
        #   "timestamp": 1766011066769,
        #   "received_at": 1766011065771,
        #   "device_id": "705F425A"
        # }

        from_number = payload.get("external_id")
        message_text = payload.get("text")
        message_id = payload.get("message_id")
        event_type = payload.get("event")

        print(f"[Blooio Webhook] Received message from {from_number}: {message_text}")

        # Blooio also sends webhooks for messages WE send. Ignore those
        # or we end up replying to ourselves forever.
        if event_type and event_type != "message.received":
            return {"status": "ignored", "reason": f"Event type is {event_type}, not message.received"}

        # also skip if we already stored this id as one of our outgoing messages
        db = SessionLocal()
        try:
            existing_outgoing = db.query(Message).filter(
                Message.blueio_message_id == message_id,
                Message.direction == "outgoing"
            ).first()

            if existing_outgoing:
                return {"status": "ignored", "reason": "Message already exists as outgoing"}

            # and skip if the text matches something we sent in the last 30s,
            # the ids don't always line up
            from datetime import timedelta
            recent_cutoff = datetime.utcnow() - timedelta(seconds=30)
            recent_outgoing = db.query(Message).filter(
                Message.message_text == message_text,
                Message.direction == "outgoing",
                Message.source == "blueio",
                Message.created_at >= recent_cutoff
            ).first()

            if recent_outgoing:
                return {"status": "ignored", "reason": "Message matches recent outgoing message"}
        finally:
            db.close()

        if not from_number or not message_text:
            error_detail = f"Missing required fields. Payload keys: {list(payload.keys())}, external_id: {from_number}, text: {bool(message_text)}"
            raise HTTPException(status_code=400, detail=error_detail)

        # Blooio sends: "+13347280520", we store: "13347280520" (no +, with country code)
        try:
            phone_number = normalize_phone_number(from_number)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid phone number format: {str(e)}")

        # We only process messages from registered users - don't auto-create accounts
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.phone_number == phone_number).first()

            if not user:
                website_url = settings.WEBSITE_URL or "http://localhost:8001"
                account_message = (
                    f"Hi! 👋 Thanks for reaching out. To use RITA via text, please create an account on our website first.\n\n"
                    f"Visit {website_url} to sign up, then come back and text us again!"
                )

                _spawn_send_task(send_blueio_message(phone_number, account_message))

                return {"status": "unregistered", "message": "User not registered, sent account creation message"}

            incoming_message = Message(
                user_id=user.id,
                phone_number=phone_number,
                message_text=message_text,
                direction="incoming",
                source="blueio",
                blueio_message_id=message_id,
                created_at=datetime.utcnow()
            )
            db.add(incoming_message)
            db.commit()

            user_id = str(user.id)
            reply_text = await run_chat_for_blueio(user_id, message_text)

            print(f"[Blooio Webhook] Sending message to {phone_number}: {reply_text}")

            # store the outgoing row first so there is a record even if the send fails
            outgoing_message = Message(
                user_id=user.id,
                phone_number=phone_number,
                message_text=reply_text,
                direction="outgoing",
                source="blueio",
                created_at=datetime.utcnow()
            )
            db.add(outgoing_message)
            db.commit()

            _spawn_send_task(send_blueio_message(phone_number, reply_text, user_id=user.id))

            # return right away, the send finishes in the background
            return {"status": "success", "message": "Message processed and queued for sending"}
        finally:
            db.close()

    except HTTPException:
        raise
    except Exception as e:
        print(f"Error processing BlueIO webhook: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Internal server error")

async def send_blueio_message(to_number: str, message_text: str, user_id: Optional[int] = None) -> Optional[str]:
    """Send a message through the Blooio api. Returns their message_id, or None."""
    if not BLUEIO_API_KEY:
        print("Warning: BLUEIO_API_KEY not set in environment. Cannot send SMS messages.")
        return None

    try:
        # Ensure phone number has + prefix (Blooio API expects +1234567890 format)
        if not to_number.startswith("+"):
            formatted_number = f"+{to_number}"
        else:
            formatted_number = to_number

        # payload shape straight from the Blooio api docs
        payload = {
            "to": formatted_number,
            "text": message_text
        }

        url = f"{BLUEIO_API_BASE_URL}/messages"
        headers = {
            "Authorization": f"Bearer {BLUEIO_API_KEY}",
            "Content-Type": "application/json"
        }

        async with httpx.AsyncClient(follow_redirects=True) as client:
            response = await client.post(
                url,
                headers=headers,
                json=payload,
                timeout=30.0
            )

            sent_message_id = None
            try:
                try:
                    response_data = response.json()
                    if response.status_code in [200, 201]:
                        sent_message_id = response_data.get('message_id')

                        # tag our stored row with blooio's id, the loop guard above needs it
                        if user_id and sent_message_id:
                            db = SessionLocal()
                            try:
                                outgoing_msg = db.query(Message).filter(
                                    Message.user_id == user_id,
                                    Message.message_text == message_text,
                                    Message.direction == "outgoing",
                                    Message.source == "blueio",
                                    Message.blueio_message_id.is_(None)
                                ).order_by(Message.created_at.desc()).first()

                                if outgoing_msg:
                                    outgoing_msg.blueio_message_id = sent_message_id
                                    db.commit()
                            except Exception as e:
                                pass
                            finally:
                                db.close()
                except:
                    pass
            except Exception as e:
                pass

            if response.status_code in [200, 201]:
                return sent_message_id
            else:
                response.raise_for_status()
                return sent_message_id
    except httpx.HTTPStatusError as e:
        return False
    except httpx.RequestError as e:
        return False
    except Exception as e:
        return False

@router.get("/api/messages/history")
async def get_message_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get message history for the current user."""
    messages = db.query(Message).filter(
        Message.user_id == current_user.id
    ).order_by(Message.created_at.desc()).limit(100).all()

    return {
        "messages": [
            {
                "id": msg.id,
                "text": msg.message_text,
                "direction": msg.direction,
                "source": msg.source,
                "created_at": msg.created_at.isoformat()
            }
            for msg in messages
        ]
    }


@router.get("/api/messages/stream")
async def stream_messages(
    request: Request,
    token: Optional[str] = Query(None, description="JWT token (legacy; prefer the Authorization header)")
):
    """SSE stream of new messages. Auth via header, query token as fallback."""
    from app.core.auth import verify_token
    from app.services.auth import get_user_by_username

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    username = verify_token(token)
    if username is None:
        raise HTTPException(status_code=401, detail="Invalid token")

    db = SessionLocal()
    try:
        user = get_user_by_username(db, username)
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        user_id = user.id
    finally:
        db.close()

    async def event_generator():
        """Generate SSE events for new messages."""
        # start after the newest row so reconnects don't replay old messages
        db_session = SessionLocal()
        try:
            from sqlalchemy import func as sa_func
            last_message_id = db_session.query(
                sa_func.coalesce(sa_func.max(Message.id), 0)
            ).filter(Message.user_id == user_id).scalar()
        finally:
            db_session.close()

        # subscribe before the loop so we can't miss a notify that lands
        # between the initial snapshot and the first queue.get()
        queue = message_bus.subscribe(user_id)
        try:
            while True:
                try:
                    # wait for a push, or fall back to a poll every 30s in case
                    # a notify is ever dropped (connection blip, restart, etc.)
                    try:
                        await asyncio.wait_for(queue.get(), timeout=30)
                    except asyncio.TimeoutError:
                        pass

                    db_session = SessionLocal()
                    try:
                        new_messages = db_session.query(Message).filter(
                            Message.user_id == user_id,
                            Message.id > last_message_id,
                        ).order_by(Message.created_at.asc()).all()

                        for msg in new_messages:
                            data = json.dumps({
                                "type": "new_message",
                                "message": {
                                    "id": msg.id,
                                    "text": msg.message_text,
                                    "direction": msg.direction,
                                    "source": msg.source,
                                    "created_at": msg.created_at.isoformat()
                                }
                            })
                            yield f"data: {data}\n\n"

                            if last_message_id is None or msg.id > last_message_id:
                                last_message_id = msg.id
                    finally:
                        db_session.close()

                except Exception as e:
                    print(f"Error in message stream: {e}")
                    import traceback
                    traceback.print_exc()
                    break
        finally:
            message_bus.unsubscribe(user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )
