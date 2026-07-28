"""The agent's tools. Each one does a db operation for the current user and
returns a short string for the model to work with."""
import json
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool
from sqlalchemy import func

from app.db.models import (
    FoodLog,
    NutritionSettings,
    User,
    WaterLog,
    WaterSettings,
)
from app.db.session import SessionLocal
from app.graph.state import RitaState
from app.services.reminders import get_next_reminder, reschedule_user_reminders


def _today_utc_range(db, user_id: int):
    """Start/end of the user's current local day, expressed in naive UTC to
    match how created_at timestamps are stored."""
    settings = db.query(WaterSettings).filter(WaterSettings.user_id == user_id).first()
    tz_name = (settings.timezone if settings else None) or "UTC"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")
    local_now = datetime.now(tz)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return start_utc, start_utc + timedelta(days=1)


def _water_settings(db, user_id: int) -> WaterSettings:
    ws = db.query(WaterSettings).filter(WaterSettings.user_id == user_id).first()
    if not ws:
        ws = WaterSettings(user_id=user_id)
        db.add(ws)
        db.commit()
        db.refresh(ws)
    return ws


def _nutrition_settings(db, user_id: int) -> NutritionSettings:
    ns = db.query(NutritionSettings).filter(NutritionSettings.user_id == user_id).first()
    if not ns:
        ns = NutritionSettings(user_id=user_id)
        db.add(ns)
        db.commit()
        db.refresh(ns)
    return ns


def _water_summary(db, user_id: int) -> str:
    start, end = _today_utc_range(db, user_id)
    total = db.query(func.coalesce(func.sum(WaterLog.amount_ml), 0)).filter(
        WaterLog.user_id == user_id,
        WaterLog.created_at >= start,
        WaterLog.created_at < end,
    ).scalar()
    total = max(0, int(total))
    goal = _water_settings(db, user_id).daily_goal_ml
    pct = round(total / goal * 100) if goal else 0
    return f"Water today: {total}ml of {goal}ml goal ({pct}%), {max(0, goal - total)}ml remaining."


def _nutrition_summary(db, user_id: int) -> str:
    start, end = _today_utc_range(db, user_id)
    row = db.query(
        func.coalesce(func.sum(FoodLog.calories), 0),
        func.coalesce(func.sum(FoodLog.protein_g), 0),
        func.coalesce(func.sum(FoodLog.fat_g), 0),
        func.coalesce(func.sum(FoodLog.carbs_g), 0),
    ).filter(
        FoodLog.user_id == user_id,
        FoodLog.created_at >= start,
        FoodLog.created_at < end,
    ).one()
    cals, protein, fat, carbs = (max(0, v) for v in (int(row[0]), round(row[1], 1), round(row[2], 1), round(row[3], 1)))
    ns = _nutrition_settings(db, user_id)
    return (
        f"Nutrition today: {cals}/{ns.daily_calorie_goal} cal, "
        f"protein {protein}/{ns.daily_protein_goal}g, "
        f"fat {fat}/{ns.daily_fat_goal}g, "
        f"carbs {carbs}/{ns.daily_carb_goal}g."
    )


@tool
def log_water(amount_ml: int, runtime: ToolRuntime[None, RitaState]) -> str:
    """Log water the user drank. Convert whatever unit they used to milliliters
    first (1 L = 1000 ml, 1 US fl oz = 29.6 ml, 1 cup = 240 ml, 1 gallon = 3785 ml).

    Args:
        amount_ml: Amount of water in milliliters. Must be positive.
    """
    if amount_ml <= 0:
        return "Error: amount must be positive. Use undo_last_log to remove an entry."
    if amount_ml > 10000:
        return "Error: that is more than 10 liters at once, confirm with the user before logging."
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        db.add(WaterLog(user_id=user_id, amount_ml=amount_ml))
        db.commit()
        return f"Logged {amount_ml}ml. " + _water_summary(db, user_id)
    finally:
        db.close()


@tool
def log_food(
    food_name: str,
    calories: int,
    runtime: ToolRuntime[None, RitaState],
    protein_g: float = 0,
    fat_g: float = 0,
    carbs_g: float = 0,
    servings: float = 1,
) -> str:
    """Log food the user ate. Estimate realistic nutrition values yourself from
    the food name and serving size, the user should not have to provide numbers.
    Call once per distinct food item (e.g. "a bigmac and large fries" = two calls).
    Values are PER SINGLE SERVING; use servings for quantity ("two bigmacs" =
    servings=2, not doubled calories).

    Args:
        food_name: Short name of the food, e.g. "Big Mac" or "large fries".
        calories: Estimated calories per serving.
        protein_g: Estimated protein grams per serving.
        fat_g: Estimated fat grams per serving.
        carbs_g: Estimated carb grams per serving.
        servings: Number of servings eaten.
    """
    user_id = runtime.state["user_id"]
    if calories < 0 or servings <= 0:
        return "Error: calories must be >= 0 and servings > 0."
    if calories > 10000 or servings > 50:
        return "Error: that is an unusually large amount, confirm with the user before logging."
    db = SessionLocal()
    try:
        db.add(FoodLog(
            user_id=user_id,
            food_name=food_name,
            calories=int(calories * servings),
            protein_g=round(protein_g * servings, 1),
            fat_g=round(fat_g * servings, 1),
            carbs_g=round(carbs_g * servings, 1),
            serving_amount=servings,
        ))
        db.commit()
        qty = f"{servings:g}x " if servings != 1 else ""
        return f"Logged {qty}{food_name} ({int(calories * servings)} cal). " + _nutrition_summary(db, user_id)
    finally:
        db.close()


@tool
def get_status(runtime: ToolRuntime[None, RitaState], topic: str = "all") -> str:
    """Get the user's progress for today: totals, goals, and remaining amounts.

    Args:
        topic: "water", "nutrition", or "all".
    """
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        parts = []
        if topic in ("water", "all"):
            parts.append(_water_summary(db, user_id))
        if topic in ("nutrition", "all"):
            parts.append(_nutrition_summary(db, user_id))
        return " ".join(parts) or "Unknown topic."
    finally:
        db.close()


@tool
def set_water_goal(goal_ml: int, runtime: ToolRuntime[None, RitaState]) -> str:
    """Set the user's daily water goal. Convert to milliliters first.

    Args:
        goal_ml: New daily goal in milliliters (500-15000).
    """
    if not 500 <= goal_ml <= 15000:
        return "Error: goal must be between 500ml and 15000ml."
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        ws = _water_settings(db, user_id)
        ws.daily_goal_ml = goal_ml
        db.commit()
        return f"Water goal set to {goal_ml}ml. " + _water_summary(db, user_id)
    finally:
        db.close()


@tool
def set_nutrition_goals(
    runtime: ToolRuntime[None, RitaState],
    calorie_goal: Optional[int] = None,
    protein_goal_g: Optional[int] = None,
    fat_goal_g: Optional[int] = None,
    carb_goal_g: Optional[int] = None,
) -> str:
    """Set one or more of the user's daily nutrition goals. Only pass the values
    the user asked to change.

    Args:
        calorie_goal: Daily calorie goal.
        protein_goal_g: Daily protein goal in grams.
        fat_goal_g: Daily fat goal in grams.
        carb_goal_g: Daily carb goal in grams.
    """
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        ns = _nutrition_settings(db, user_id)
        if calorie_goal is not None:
            if not 800 <= calorie_goal <= 10000:
                return "Error: calorie goal must be between 800 and 10000."
            ns.daily_calorie_goal = calorie_goal
        if protein_goal_g is not None:
            ns.daily_protein_goal = protein_goal_g
        if fat_goal_g is not None:
            ns.daily_fat_goal = fat_goal_g
        if carb_goal_g is not None:
            ns.daily_carb_goal = carb_goal_g
        db.commit()
        return "Goals updated. " + _nutrition_summary(db, user_id)
    finally:
        db.close()


@tool
def update_profile(
    runtime: ToolRuntime[None, RitaState],
    weight_kg: Optional[float] = None,
    height_cm: Optional[float] = None,
) -> str:
    """Update the user's body stats. Convert units first (1 lb = 0.4536 kg,
    1 inch = 2.54 cm).

    Args:
        weight_kg: New weight in kilograms (30-350).
        height_cm: New height in centimeters (100-250).
    """
    user_id = runtime.state["user_id"]
    updated = []
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return "Error: user not found."
        if weight_kg is not None:
            if not 30 <= weight_kg <= 350:
                return "Error: weight must be between 30kg and 350kg."
            user.weight_kg = weight_kg
            updated.append(f"weight {weight_kg:g}kg")
        if height_cm is not None:
            if not 100 <= height_cm <= 250:
                return "Error: height must be between 100cm and 250cm."
            user.height_cm = height_cm
            updated.append(f"height {height_cm:g}cm")
        db.commit()
        return "Updated " + " and ".join(updated) + "." if updated else "Nothing to update."
    finally:
        db.close()


@tool
def set_water_reminder(interval_minutes: int, runtime: ToolRuntime[None, RitaState]) -> str:
    """Set how often the user gets water reminders, or disable them.

    Args:
        interval_minutes: Minutes between reminders (15-720), or 0 to disable.
    """
    if interval_minutes != 0 and not 15 <= interval_minutes <= 720:
        return "Error: interval must be 15-720 minutes, or 0 to disable."
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        ws = _water_settings(db, user_id)
        ws.reminder_interval_min = interval_minutes if interval_minutes > 0 else 1440
        db.commit()
        reschedule_user_reminders(user_id, db)
        if interval_minutes == 0:
            return "Reminders disabled."
        return f"Reminders set to every {interval_minutes} minutes."
    finally:
        db.close()


@tool
def get_reminder_info(runtime: ToolRuntime[None, RitaState]) -> str:
    """Get the user's current reminder settings and when the next reminder fires."""
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        ws = _water_settings(db, user_id)
        if ws.reminder_interval_min >= 1440:
            return "Reminders are currently disabled."
        nxt = get_next_reminder(user_id, db)
        when = ""
        if nxt:
            mins = max(0, int((nxt.scheduled_for - datetime.utcnow()).total_seconds() // 60))
            when = f" Next reminder in about {mins} minutes."
        return f"Reminders every {ws.reminder_interval_min} minutes.{when}"
    finally:
        db.close()


def _user_tz(db, user_id: int) -> ZoneInfo:
    ws = db.query(WaterSettings).filter(WaterSettings.user_id == user_id).first()
    try:
        return ZoneInfo((ws.timezone if ws else None) or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def daily_history(db, user_id: int, days: int) -> list:
    """Per-local-day totals for the last `days` days (oldest first). Shared by
    the get_history tool and the /api/history dashboard endpoint."""
    tz = _user_tz(db, user_id)
    today_local = datetime.now(tz).date()
    first_local = today_local - timedelta(days=days - 1)
    start_utc = datetime.combine(first_local, datetime.min.time(), tzinfo=tz).astimezone(
        ZoneInfo("UTC")).replace(tzinfo=None)

    buckets = {
        first_local + timedelta(days=i): {"water_ml": 0, "calories": 0, "protein_g": 0.0, "fat_g": 0.0, "carbs_g": 0.0}
        for i in range(days)
    }

    def local_date(ts):
        return ts.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()

    for w in db.query(WaterLog).filter(WaterLog.user_id == user_id, WaterLog.created_at >= start_utc).all():
        d = local_date(w.created_at)
        if d in buckets:
            buckets[d]["water_ml"] += max(0, w.amount_ml)
    for f in db.query(FoodLog).filter(FoodLog.user_id == user_id, FoodLog.created_at >= start_utc).all():
        d = local_date(f.created_at)
        if d in buckets:
            buckets[d]["calories"] += max(0, f.calories or 0)
            buckets[d]["protein_g"] += max(0, f.protein_g or 0)
            buckets[d]["fat_g"] += max(0, f.fat_g or 0)
            buckets[d]["carbs_g"] += max(0, f.carbs_g or 0)

    return [{"date": d.isoformat(), "weekday": d.strftime("%a"), **v} for d, v in sorted(buckets.items())]


def logging_streak(db, user_id: int) -> int:
    """Consecutive local days with at least one water or food log, counting back
    from today. Today not being logged yet doesn't break the streak, we fall
    back to counting from yesterday."""
    tz = _user_tz(db, user_id)
    today = datetime.now(tz).date()
    start_utc = datetime.combine(today - timedelta(days=365), datetime.min.time(), tzinfo=tz).astimezone(
        ZoneInfo("UTC")).replace(tzinfo=None)

    logged = set()
    for model in (WaterLog, FoodLog):
        for (ts,) in db.query(model.created_at).filter(
            model.user_id == user_id, model.created_at >= start_utc
        ).all():
            logged.add(ts.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date())

    day = today if today in logged else today - timedelta(days=1)
    streak = 0
    while day in logged:
        streak += 1
        day -= timedelta(days=1)
    return streak


@tool
def get_usual_foods(runtime: ToolRuntime[None, RitaState], meal: str = "any") -> str:
    """The user's most-repeated foods from the last 14 days. Use when the user
    says "the usual", "my usual breakfast", or "same as always", then log each
    relevant food with log_food.

    Args:
        meal: "breakfast", "lunch", "dinner", or "any" to filter by time of day.
    """
    hours = {"breakfast": (4, 11), "lunch": (11, 16), "dinner": (16, 23)}.get(meal)
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        tz = _user_tz(db, user_id)
        start_utc = datetime.utcnow() - timedelta(days=14)
        rows = db.query(FoodLog).filter(
            FoodLog.user_id == user_id, FoodLog.created_at >= start_utc
        ).all()

        # Group repeats by name (case-insensitive), keep average nutrition
        groups = {}
        for f in rows:
            local_hour = f.created_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).hour
            if hours and not (hours[0] <= local_hour < hours[1]):
                continue
            g = groups.setdefault(f.food_name.strip().lower(),
                                  {"name": f.food_name, "count": 0, "cal": 0, "protein": 0.0})
            g["count"] += 1
            g["cal"] += f.calories or 0
            g["protein"] += f.protein_g or 0

        usual = sorted((g for g in groups.values() if g["count"] >= 2), key=lambda g: -g["count"])[:5]
        if not usual:
            which = f" around {meal}" if hours else ""
            return f"No repeated foods{which} in the last 14 days, ask the user what they'd like to log."
        items = "; ".join(
            f"{g['name']} (logged {g['count']}x, ~{round(g['cal'] / g['count'])} cal, "
            f"~{round(g['protein'] / g['count'])}g protein)"
            for g in usual
        )
        return f"Usual foods (last 14 days): {items}. Log the relevant ones with log_food."
    finally:
        db.close()


@tool
def get_history(runtime: ToolRuntime[None, RitaState], days: int = 7) -> str:
    """Summarize the user's logging over the last N days, one line per day.
    Use for questions about trends, streaks, or how the user did this week.

    Args:
        days: How many days to include, counting today (2-30).
    """
    days = max(2, min(30, days))
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        rows = daily_history(db, user_id, days)
        ws = _water_settings(db, user_id)
        ns = _nutrition_settings(db, user_id)
        lines = [
            f"{r['weekday']} {r['date']}: {r['water_ml']}ml water, "
            f"{r['calories']} cal, {round(r['protein_g'])}g protein"
            for r in rows
        ]
        return (
            f"Goals: {ws.daily_goal_ml}ml water, {ns.daily_calorie_goal} cal, "
            f"{ns.daily_protein_goal}g protein. Last {days} days:\n" + "\n".join(lines)
        )
    finally:
        db.close()


@tool
def list_today_logs(runtime: ToolRuntime[None, RitaState], kind: str = "all") -> str:
    """List each item the user logged today with its time, newest first. Use this
    when the user asks what they ate or drank, or before removing a specific entry.

    Args:
        kind: "water", "food", or "all".
    """
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        start, end = _today_utc_range(db, user_id)
        tz = _user_tz(db, user_id)

        def local_time(ts):
            return ts.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).strftime("%-I:%M %p")

        parts = []
        if kind in ("food", "all"):
            foods = db.query(FoodLog).filter(
                FoodLog.user_id == user_id,
                FoodLog.created_at >= start,
                FoodLog.created_at < end,
            ).order_by(FoodLog.created_at.desc()).all()
            if foods:
                items = "; ".join(f"{local_time(f.created_at)} {f.food_name} ({f.calories} cal)" for f in foods)
                parts.append(f"Food today: {items}.")
            else:
                parts.append("No food logged today.")
        if kind in ("water", "all"):
            waters = db.query(WaterLog).filter(
                WaterLog.user_id == user_id,
                WaterLog.created_at >= start,
                WaterLog.created_at < end,
            ).order_by(WaterLog.created_at.desc()).all()
            if waters:
                items = "; ".join(f"{local_time(w.created_at)} {w.amount_ml}ml" for w in waters)
                parts.append(f"Water today: {items}.")
            else:
                parts.append("No water logged today.")
        return " ".join(parts) or 'Error: kind must be "water", "food", or "all".'
    finally:
        db.close()


@tool
def undo_last_log(kind: str, runtime: ToolRuntime[None, RitaState], food_name: Optional[str] = None) -> str:
    """Delete a log entry. By default removes the most recent one; for food, pass
    food_name to remove the most recent entry matching that name instead.

    Args:
        kind: "water" or "food".
        food_name: Optional name (or part of it) of the food entry to remove.
    """
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        if kind == "water":
            last = db.query(WaterLog).filter(WaterLog.user_id == user_id).order_by(
                WaterLog.created_at.desc(), WaterLog.id.desc()).first()
            if not last:
                return "No water logs to undo."
            db.delete(last)
            db.commit()
            return f"Removed the {last.amount_ml}ml entry. " + _water_summary(db, user_id)
        if kind == "food":
            q = db.query(FoodLog).filter(FoodLog.user_id == user_id)
            if food_name:
                q = q.filter(FoodLog.food_name.ilike(f"%{food_name.strip()}%"))
            last = q.order_by(FoodLog.created_at.desc(), FoodLog.id.desc()).first()
            if not last:
                if food_name:
                    return f'No food log matching "{food_name}" found. Use list_today_logs to see today\'s entries.'
                return "No food logs to undo."
            db.delete(last)
            db.commit()
            return f"Removed {last.food_name} ({last.calories} cal). " + _nutrition_summary(db, user_id)
        return 'Error: kind must be "water" or "food".'
    finally:
        db.close()


@tool
def complete_onboarding(
    age: int,
    gender: str,
    activity_level: str,
    runtime: ToolRuntime[None, RitaState],
) -> str:
    """Mark chat onboarding done and save the intake answers. Call this once,
    after weight/height are saved and water/nutrition goals are set.

    Args:
        age: User's age in years (13-100).
        gender: "male", "female", or "other".
        activity_level: "sedentary", "light", "moderate", or "very".
    """
    if not 13 <= age <= 100:
        return "Error: age must be between 13 and 100."
    if gender not in ("male", "female", "other"):
        return 'Error: gender must be "male", "female", or "other".'
    if activity_level not in ("sedentary", "light", "moderate", "very"):
        return 'Error: activity_level must be "sedentary", "light", "moderate", or "very".'
    user_id = runtime.state["user_id"]
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return "Error: user not found."
        user.onboarding_completed = True
        user.onboarding_data = json.dumps({
            "age": age,
            "gender": gender,
            "activity_level": activity_level,
        })
        db.commit()
        return "Onboarding complete, the user's plan is set."
    finally:
        db.close()


TOOLS = [
    log_water,
    log_food,
    get_status,
    get_history,
    get_usual_foods,
    list_today_logs,
    set_water_goal,
    set_nutrition_goals,
    update_profile,
    set_water_reminder,
    get_reminder_info,
    undo_last_log,
    complete_onboarding,
]
