from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional, Dict, Any
import json
from app.db.session import SessionLocal
from app.db.models import User, WaterSettings, NutritionSettings
from app.core.auth import get_current_user
from app.services.auth import verify_password, hash_password
from app.services.phone import normalize_phone_number

router = APIRouter()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class OnboardingRequest(BaseModel):
    onboarding_data: Optional[Dict[str, Any]] = None
    water_goal_ml: Optional[int] = None
    calorie_goal: Optional[int] = None
    protein_goal: Optional[int] = None


class AccountUpdateRequest(BaseModel):
    username: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    phone_number: Optional[str] = None
    onboarding_data: Optional[Dict[str, Any]] = None
    water_goal_ml: Optional[int] = None
    calorie_goal: Optional[int] = None
    protein_goal: Optional[int] = None
    fat_goal: Optional[int] = None
    carb_goal: Optional[int] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None


@router.post("/account/onboarding")
async def complete_onboarding(
    request: OnboardingRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Complete onboarding process."""
    try:
        user = db.query(User).filter(User.id == current_user.id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )

        if request.onboarding_data:
            user.onboarding_data = json.dumps(request.onboarding_data)
            # Persist body stats to the columns the rest of the app reads
            weight = request.onboarding_data.get("weight_kg")
            height = request.onboarding_data.get("height_cm")
            if isinstance(weight, (int, float)) and 30 <= weight <= 350:
                user.weight_kg = float(weight)
            if isinstance(height, (int, float)) and 100 <= height <= 250:
                user.height_cm = float(height)
        user.onboarding_completed = True

        water_settings = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
        if not water_settings:
            water_settings = WaterSettings(user_id=user.id)
            db.add(water_settings)

        if request.water_goal_ml:
            water_settings.daily_goal_ml = request.water_goal_ml

        nutrition_settings = db.query(NutritionSettings).filter(NutritionSettings.user_id == user.id).first()
        if not nutrition_settings:
            nutrition_settings = NutritionSettings(user_id=user.id)
            db.add(nutrition_settings)

        if request.calorie_goal:
            nutrition_settings.daily_calorie_goal = request.calorie_goal

        if request.protein_goal:
            nutrition_settings.daily_protein_goal = request.protein_goal

        db.commit()
        db.refresh(user)

        return {
            "success": True,
            "message": "Onboarding completed successfully",
            "user": {
                "id": user.id,
                "username": user.username,
                "name": user.name,
                "email": user.email,
                "phone_number": user.phone_number,
                "onboarding_completed": user.onboarding_completed
            }
        }
    except Exception as e:
        db.rollback()
        print(f"Error saving onboarding data: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save onboarding data"
        )


@router.get("/stats")
async def get_today_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Today's totals vs goals, for the live dashboard panel."""
    from sqlalchemy import func
    from app.db.models import WaterLog, FoodLog
    from app.graph.tools import _today_utc_range, logging_streak

    start, end = _today_utc_range(db, current_user.id)

    water_total = db.query(func.coalesce(func.sum(WaterLog.amount_ml), 0)).filter(
        WaterLog.user_id == current_user.id,
        WaterLog.created_at >= start,
        WaterLog.created_at < end,
    ).scalar()

    row = db.query(
        func.coalesce(func.sum(FoodLog.calories), 0),
        func.coalesce(func.sum(FoodLog.protein_g), 0),
        func.coalesce(func.sum(FoodLog.fat_g), 0),
        func.coalesce(func.sum(FoodLog.carbs_g), 0),
    ).filter(
        FoodLog.user_id == current_user.id,
        FoodLog.created_at >= start,
        FoodLog.created_at < end,
    ).one()

    ws = db.query(WaterSettings).filter(WaterSettings.user_id == current_user.id).first()
    ns = db.query(NutritionSettings).filter(NutritionSettings.user_id == current_user.id).first()

    return {
        "water": {"total_ml": max(0, int(water_total)), "goal_ml": ws.daily_goal_ml if ws else 2000},
        "calories": {"total": max(0, int(row[0])), "goal": ns.daily_calorie_goal if ns else 2000},
        "protein_g": {"total": max(0, round(float(row[1]), 1)), "goal": ns.daily_protein_goal if ns else 150},
        "fat_g": {"total": max(0, round(float(row[2]), 1)), "goal": ns.daily_fat_goal if ns else 65},
        "carbs_g": {"total": max(0, round(float(row[3]), 1)), "goal": ns.daily_carb_goal if ns else 250},
        "streak_days": logging_streak(db, current_user.id),
    }


class QuickWaterRequest(BaseModel):
    amount_ml: int


@router.post("/water/quick")
async def quick_add_water(
    request: QuickWaterRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """One-tap water logging from the dashboard, no LLM round-trip."""
    from app.db.models import WaterLog

    if not 1 <= request.amount_ml <= 2000:
        raise HTTPException(status_code=400, detail="Amount must be 1-2000ml")
    db.add(WaterLog(user_id=current_user.id, amount_ml=request.amount_ml))
    db.commit()
    return await get_today_stats(current_user=current_user, db=db)


@router.get("/history")
async def get_history_days(
    days: int = 7,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Per-day totals for the trends chart and the stats page."""
    from app.graph.tools import daily_history, logging_streak

    days = max(2, min(30, days))
    rows = daily_history(db, current_user.id, days)

    ws = db.query(WaterSettings).filter(WaterSettings.user_id == current_user.id).first()
    ns = db.query(NutritionSettings).filter(NutritionSettings.user_id == current_user.id).first()
    return {
        "days": rows,
        "streak_days": logging_streak(db, current_user.id),
        "goals": {
            "water_ml": ws.daily_goal_ml if ws else 2000,
            "calories": ns.daily_calorie_goal if ns else 2000,
            "protein_g": ns.daily_protein_goal if ns else 150,
            "fat_g": ns.daily_fat_goal if ns else 65,
            "carbs_g": ns.daily_carb_goal if ns else 250,
        },
    }


@router.get("/account/settings")
async def get_account_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user account settings."""
    water_settings = db.query(WaterSettings).filter(WaterSettings.user_id == current_user.id).first()

    nutrition_settings = db.query(NutritionSettings).filter(NutritionSettings.user_id == current_user.id).first()

    onboarding_data = None
    if current_user.onboarding_data:
        try:
            onboarding_data = json.loads(current_user.onboarding_data)
        except:
            onboarding_data = {}

    return {
        "onboarding_data": onboarding_data,
        "water_goal_ml": water_settings.daily_goal_ml if water_settings else 2000,
        "calorie_goal": nutrition_settings.daily_calorie_goal if nutrition_settings else 2000,
        "protein_goal": nutrition_settings.daily_protein_goal if nutrition_settings else 150,
        "fat_goal": nutrition_settings.daily_fat_goal if nutrition_settings else 65,
        "carb_goal": nutrition_settings.daily_carb_goal if nutrition_settings else 250,
        "height_cm": current_user.height_cm,
        "weight_kg": current_user.weight_kg
    }


@router.post("/account/update")
async def update_account(
    request: AccountUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update user account settings."""
    try:
        user = db.query(User).filter(User.id == current_user.id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )

        if request.username and request.username != user.username:
            existing_user = db.query(User).filter(User.username == request.username).first()
            if existing_user and existing_user.id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Username already taken"
                )
            user.username = request.username

        if request.name is not None:
            user.name = request.name

        if request.email is not None:
            if request.email:
                existing_user = db.query(User).filter(User.email == request.email).first()
                if existing_user and existing_user.id != user.id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Email already taken"
                    )
            user.email = request.email

        if request.phone_number:
            try:
                normalized_phone = normalize_phone_number(request.phone_number)
                user.phone_number = normalized_phone
            except ValueError as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid phone number: {str(e)}"
                )

        if request.height_cm is not None:
            user.height_cm = request.height_cm

        if request.weight_kg is not None:
            user.weight_kg = request.weight_kg

        if request.new_password:
            if not request.current_password:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Current password required to change password"
                )

            if not verify_password(request.current_password, user.password_hash):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Current password is incorrect"
                )

            if len(request.new_password) < 8:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="New password must be at least 8 characters long"
                )

            user.password_hash = hash_password(request.new_password)

        if request.onboarding_data is not None:
            user.onboarding_data = json.dumps(request.onboarding_data)
            user.onboarding_completed = True

        if request.water_goal_ml is not None:
            water_settings = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
            if not water_settings:
                water_settings = WaterSettings(user_id=user.id)
                db.add(water_settings)
            water_settings.daily_goal_ml = request.water_goal_ml

        nutrition_settings = None
        goal_updates = (request.calorie_goal, request.protein_goal, request.fat_goal, request.carb_goal)
        if any(g is not None for g in goal_updates):
            nutrition_settings = db.query(NutritionSettings).filter(NutritionSettings.user_id == user.id).first()
            if not nutrition_settings:
                nutrition_settings = NutritionSettings(user_id=user.id)
                db.add(nutrition_settings)

            if request.calorie_goal is not None:
                nutrition_settings.daily_calorie_goal = int(request.calorie_goal)

            if request.protein_goal is not None:
                nutrition_settings.daily_protein_goal = int(request.protein_goal)

            if request.fat_goal is not None:
                nutrition_settings.daily_fat_goal = int(request.fat_goal)

            if request.carb_goal is not None:
                nutrition_settings.daily_carb_goal = int(request.carb_goal)

        db.commit()

        db.refresh(user)
        if nutrition_settings:
            db.refresh(nutrition_settings)

        return {
            "success": True,
            "message": "Account updated successfully",
            "user": {
                "id": user.id,
                "username": user.username,
                "name": user.name,
                "email": user.email,
                "phone_number": user.phone_number,
                "height_cm": user.height_cm,
                "weight_kg": user.weight_kg,
                "onboarding_completed": user.onboarding_completed
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        print(f"Error updating account: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update account"
        )

