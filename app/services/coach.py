"""Evening coach: around 9pm local time, users who logged something today get
a short wrap-up message. Goes through the agent so it lands in chat memory."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func

from app.db.models import FoodLog, Message, User, WaterLog, WaterSettings
from app.db.session import SessionLocal

COACH_HOUR = 21  # 9pm local

COACH_INSTRUCTION = (
    "[scheduled evening check-in, the user did not send a message] "
    "Look at my water and food totals for today with get_status, then send me a "
    "short evening wrap-up: how I did against my goals and one specific, "
    "encouraging suggestion for tomorrow. Two or three sentences, no greeting."
)


def _sent_coach_message_today(db, user_id: int, tz: ZoneInfo) -> bool:
    local_now = datetime.now(tz)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return db.query(Message).filter(
        Message.user_id == user_id,
        Message.source == "coach",
        Message.created_at >= start_utc,
    ).first() is not None


def _logged_something_today(db, user_id: int, tz: ZoneInfo) -> bool:
    local_now = datetime.now(tz)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    water = db.query(WaterLog).filter(
        WaterLog.user_id == user_id, WaterLog.created_at >= start_utc).first()
    if water:
        return True
    return db.query(FoodLog).filter(
        FoodLog.user_id == user_id, FoodLog.created_at >= start_utc).first() is not None


def send_coach_summary(user: User, db) -> bool:
    """Generate and store the evening wrap-up for one user. Returns True if sent."""
    from app.graph import graph as rita_graph

    if rita_graph.graph is None or rita_graph.main_loop is None:
        return False
    try:
        # can't asyncio.run here, the graph's db connection belongs to the
        # server's loop, so send the work over there instead
        future = asyncio.run_coroutine_threadsafe(
            rita_graph.run_chat(user.id, COACH_INSTRUCTION), rita_graph.main_loop)
        reply = future.result(timeout=120)
    except Exception as e:
        print(f"Coach summary failed for user {user.id}: {e}")
        return False

    db.add(Message(
        user_id=user.id,
        phone_number=user.phone_number,
        message_text=reply,
        direction="outgoing",
        source="coach",
        created_at=datetime.utcnow(),
    ))
    db.commit()
    return True


def process_coach_summaries():
    """Scheduler entry point: send wrap-ups to users whose local time is in the
    coach hour, who logged something today, and haven't gotten one yet."""
    db = SessionLocal()
    try:
        for user in db.query(User).all():
            ws = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
            try:
                tz = ZoneInfo((ws.timezone if ws else None) or "UTC")
            except Exception:
                tz = ZoneInfo("UTC")
            if datetime.now(tz).hour != COACH_HOUR:
                continue
            if _sent_coach_message_today(db, user.id, tz):
                continue
            if not _logged_something_today(db, user.id, tz):
                continue
            send_coach_summary(user, db)
    except Exception as e:
        print(f"Error processing coach summaries: {e}")
    finally:
        db.close()
