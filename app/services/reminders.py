from datetime import datetime, timedelta, time as dt_time
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from app.db.models import User, WaterSettings, WaterLog, ReminderEvent, Message
from app.db.session import SessionLocal
from app.core.config import settings
from openai import OpenAI
from typing import List, Optional


client = OpenAI(api_key=settings.OPENAI_API_KEY)


def get_users_due_for_reminder(db: Session) -> List[User]:
    """Get users who are due for a reminder."""
    users = db.query(User).all()
    due_users = []

    for user in users:
        settings_obj = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
        if not settings_obj:
            settings_obj = WaterSettings(user_id=user.id, daily_goal_ml=2000, reminder_interval_min=120)
            db.add(settings_obj)
            db.commit()
            continue

        # Skip if interval is very long (treated as disabled)
        if settings_obj.reminder_interval_min >= 1440:  # 24 hours
            continue

        # Check if there's already a pending (scheduled) reminder that hasn't been sent yet
        # Don't create duplicates
        pending_reminder = db.query(ReminderEvent).filter(
            and_(
                ReminderEvent.user_id == user.id,
                ReminderEvent.status == "scheduled"
            )
        ).first()

        if pending_reminder:
            continue

        # Check last SENT reminder to see if enough time has passed
        last_sent_reminder = db.query(ReminderEvent).filter(
            and_(
                ReminderEvent.user_id == user.id,
                ReminderEvent.status == "sent"
            )
        ).order_by(ReminderEvent.sent_at.desc()).first()

        if last_sent_reminder and last_sent_reminder.sent_at:
            time_since = datetime.utcnow() - last_sent_reminder.sent_at
            if time_since.total_seconds() < settings_obj.reminder_interval_min * 60:
                continue
        # If no sent reminders exist, create one immediately (first reminder)

        # Check quiet hours
        if settings_obj.quiet_hours_start and settings_obj.quiet_hours_end:
            now = datetime.utcnow().time()
            start = settings_obj.quiet_hours_start
            end = settings_obj.quiet_hours_end

            # Handle overnight quiet hours
            if start > end:
                if now >= start or now <= end:
                    continue
            else:
                if start <= now <= end:
                    continue

        # Check if goal already met
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_total = db.query(func.sum(WaterLog.amount_ml)).filter(
            and_(
                WaterLog.user_id == user.id,
                WaterLog.created_at >= today_start
            )
        ).scalar() or 0

        today_total = max(0, int(today_total))

        if today_total >= settings_obj.daily_goal_ml:
            continue

        due_users.append(user)

    return due_users


def generate_reminder_message(user: User, db: Session) -> str:
    """Generate a friendly reminder message."""
    settings_obj = user.water_settings
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_total = db.query(func.sum(WaterLog.amount_ml)).filter(
        and_(
            WaterLog.user_id == user.id,
            WaterLog.created_at >= today_start
        )
    ).scalar() or 0

    today_total = max(0, int(today_total))
    remaining = max(0, settings_obj.daily_goal_ml - today_total)
    percentage = (today_total / settings_obj.daily_goal_ml * 100) if settings_obj.daily_goal_ml > 0 else 0

    # Format amounts for reminders - ALWAYS use ML/L (not gallons, cups, etc.)
    if today_total >= 1000:
        total_display = f"{today_total/1000:.1f}L"
    else:
        total_display = f"{today_total}ml"

    if remaining >= 1000:
        remaining_display = f"{remaining/1000:.1f}L"
    else:
        remaining_display = f"{remaining}ml"

    if settings_obj.daily_goal_ml >= 1000:
        goal_display = f"{settings_obj.daily_goal_ml/1000:.1f}L"
    else:
        goal_display = f"{settings_obj.daily_goal_ml}ml"

    try:
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": "You're RITA, a Gen Z friend who helps with water tracking. Text like you're messaging a friend - casual, short, real. No AI vibes. No emojis. Keep reminders under 40 words."},
                {"role": "user", "content": f"Generate a friendly water reminder. Today: {total_display}/{goal_display} ({percentage:.0f}%). Remaining: {remaining_display}. Be casual and encouraging."}
            ],
            temperature=0.8,
            max_tokens=80
        )
        message = response.choices[0].message.content.strip()
    except Exception as e:
        if percentage >= 100:
            message = f"Yo! You crushed it today - hit {total_display} out of {goal_display}! Keep it up!"
        elif percentage >= 75:
            message = f"Hey! You're at {total_display}/{goal_display} - almost there! Just {remaining_display} left."
        elif percentage >= 50:
            message = f"Reminder: You're at {total_display}/{goal_display}. {remaining_display} to go. You got this!"
        else:
            message = f"Time for water! You've had {total_display} today. Goal is {goal_display}. Let's get it!"

    return message


def create_reminder_event(user: User, db: Session) -> ReminderEvent:
    """Create a reminder event for a user."""
    message = generate_reminder_message(user, db)
    now = datetime.utcnow()
    event = ReminderEvent(
        user_id=user.id,
        scheduled_for=now,
        status="scheduled",  # Will be marked as "sent" when user retrieves it
        message=message
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def send_reminder_to_user(user: User, message: str, db: Session):
    """Deliver one reminder: SMS if the user has a phone, always a chat row."""
    if user.phone_number:
        try:
            from app.api.blueio import send_blueio_message
            import asyncio
            # Send SMS via BlueIO (run in new event loop since we're in sync context from scheduler)
            # In a background thread, there's no event loop, so we can safely use asyncio.run()
            asyncio.run(send_blueio_message(user.phone_number, message, user.id))
        except Exception as e:
            print(f"Error sending SMS reminder to user {user.id}: {e}")

    # For web users (with or without phone), also create a Message record
    web_message = Message(
        user_id=user.id,
        phone_number=user.phone_number,  # May be None for web-only users
        message_text=message,
        direction="outgoing",
        source="reminder",  # Special source to identify reminder messages
        created_at=datetime.utcnow()
    )
    db.add(web_message)
    # Note: db.commit() is called in process_reminders() after all reminders are processed


def process_reminders():
    """Scheduler tick: send due reminders, then queue each user's next one."""
    db = SessionLocal()
    try:
        now = datetime.utcnow()

        due_reminders = db.query(ReminderEvent).filter(
            and_(
                ReminderEvent.status == "scheduled",
                ReminderEvent.scheduled_for <= now
            )
        ).all()

        for reminder in due_reminders:
            user = db.query(User).filter(User.id == reminder.user_id).first()
            if not user:
                # User doesn't exist, just delete the reminder
                db.delete(reminder)
                continue

            settings = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
            if not settings:
                settings = WaterSettings(user_id=user.id, daily_goal_ml=2000, reminder_interval_min=120)
                db.add(settings)
                db.commit()

            if settings.reminder_interval_min >= 1440:
                db.delete(reminder)
                db.commit()
                continue

            # Generate message if not already generated (prevents regenerating on each run)
            if not reminder.message:
                reminder.message = generate_reminder_message(user, db)

            send_reminder_to_user(user, reminder.message, db)

            db.delete(reminder)

            next_reminder_time = now + timedelta(minutes=settings.reminder_interval_min)
            existing_next = db.query(ReminderEvent).filter(
                and_(
                    ReminderEvent.user_id == user.id,
                    ReminderEvent.status == "scheduled",
                    ReminderEvent.scheduled_for > now
                )
            ).first()
            if not existing_next:
                next_reminder = ReminderEvent(
                    user_id=user.id,
                    scheduled_for=next_reminder_time,
                    status="scheduled",
                    message=None  # Will be generated when it's due
                )
                db.add(next_reminder)

        if due_reminders:
            db.commit()
    except Exception as e:
        print(f"Error processing reminders: {e}")
        db.rollback()
    finally:
        db.close()


def get_next_reminder(user_id: int, db: Session) -> Optional[ReminderEvent]:
    """Get the next unsent reminder for a user."""
    return db.query(ReminderEvent).filter(
        and_(
            ReminderEvent.user_id == user_id,
            ReminderEvent.status == "scheduled"
        )
    ).order_by(ReminderEvent.scheduled_for.asc()).first()


def reschedule_user_reminders(user_id: int, db: Session):
    """Interval changed: wipe the user's queued reminders, schedule a fresh one."""
    settings = db.query(WaterSettings).filter(WaterSettings.user_id == user_id).first()
    if not settings:
        return

    if settings.reminder_interval_min >= 1440:
        db.query(ReminderEvent).filter(
            and_(
                ReminderEvent.user_id == user_id,
                ReminderEvent.status == "scheduled"
            )
        ).delete()
        db.commit()
        return

    db.query(ReminderEvent).filter(
        and_(
            ReminderEvent.user_id == user_id,
            ReminderEvent.status == "scheduled"
        )
    ).delete()

    now = datetime.utcnow()
    next_reminder_time = now + timedelta(minutes=settings.reminder_interval_min)
    next_reminder = ReminderEvent(
        user_id=user_id,
        scheduled_for=next_reminder_time,
        status="scheduled",
        message=None  # Will be generated when it's due
    )
    db.add(next_reminder)
    db.commit()

