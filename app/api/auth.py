from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional
from app.db.session import SessionLocal
from app.services.auth import authenticate_user, create_user, get_user_by_username
from app.services.phone import normalize_phone_number
from app.core.auth import create_access_token, verify_token, get_current_user
from app.db.models import User, WaterSettings

router = APIRouter()


class RegisterRequest(BaseModel):
    username: str
    password: str
    phone_number: Optional[str] = None  # Only needed for SMS
    name: Optional[str] = None
    email: Optional[str] = None
    daily_water_goal_ml: Optional[int] = None
    fitness_goals: Optional[str] = None
    activity_level: Optional[str] = None
    timezone: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str
    timezone: Optional[str] = None


class AuthResponse(BaseModel):
    success: bool
    token: Optional[str] = None
    user: Optional[dict] = None
    message: Optional[str] = None


class UserInfoResponse(BaseModel):
    id: int
    username: str
    name: Optional[str] = None
    email: Optional[str] = None
    phone_number: Optional[str] = None
    onboarding_completed: bool


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.post("/auth/register", response_model=AuthResponse)
async def register(request: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new user."""
    if len(request.username) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username must be at least 2 characters long"
        )

    if len(request.password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long"
        )

    # Phone is optional (web-only accounts); validate only when provided
    normalized_phone = None
    if request.phone_number and request.phone_number.strip():
        try:
            normalized_phone = normalize_phone_number(request.phone_number)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid phone number: {str(e)}"
            )

    try:
        onboarding_data = {}
        if request.daily_water_goal_ml is not None:
            onboarding_data["daily_water_goal_ml"] = request.daily_water_goal_ml
        if request.fitness_goals:
            onboarding_data["fitness_goals"] = request.fitness_goals
        if request.activity_level:
            onboarding_data["activity_level"] = request.activity_level

        user = create_user(
            db=db,
            username=request.username,
            password=request.password,
            name=request.name,
            phone_number=normalized_phone,
            email=request.email,
            onboarding_data=onboarding_data if onboarding_data else None
        )

        # create_user made the WaterSettings row; apply signup preferences to it
        water_settings = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
        if not water_settings:
            water_settings = WaterSettings(user_id=user.id)
            db.add(water_settings)
        if request.daily_water_goal_ml and 500 <= request.daily_water_goal_ml <= 15000:
            water_settings.daily_goal_ml = request.daily_water_goal_ml
        if request.timezone:
            water_settings.timezone = request.timezone
        db.commit()

        token = create_access_token(user.username)

        return AuthResponse(
            success=True,
            token=token,
            user={
                "id": user.id,
                "username": user.username,
                "name": user.name,
                "email": user.email,
                "phone_number": user.phone_number,
                "onboarding_completed": user.onboarding_completed
            },
            message="Account created successfully"
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/auth/login", response_model=AuthResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    """Login with username and password."""
    user = authenticate_user(db, request.username, request.password)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )

    # Keep the stored timezone in sync with the user's browser so daily
    # totals roll over at their local midnight
    if request.timezone:
        ws = db.query(WaterSettings).filter(WaterSettings.user_id == user.id).first()
        if not ws:
            ws = WaterSettings(user_id=user.id)
            db.add(ws)
        if ws.timezone != request.timezone:
            ws.timezone = request.timezone
        db.commit()

    token = create_access_token(user.username)

    return AuthResponse(
        success=True,
        token=token,
        user={
            "id": user.id,
            "username": user.username,
            "name": user.name,
            "email": user.email,
            "phone_number": user.phone_number,
            "onboarding_completed": user.onboarding_completed
        },
        message="Login successful"
    )


@router.post("/auth/logout")
async def logout():
    """Logout (client should remove token)."""
    return {"success": True, "message": "Logged out successfully"}


@router.get("/auth/me", response_model=UserInfoResponse)
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    """Get current user information."""
    return UserInfoResponse(
        id=current_user.id,
        username=current_user.username,
        name=current_user.name,
        email=current_user.email,
        phone_number=current_user.phone_number,
        onboarding_completed=current_user.onboarding_completed
    )


@router.post("/auth/verify-session")
async def verify_session(current_user: User = Depends(get_current_user)):
    """Verify if session token is valid."""
    return {
        "valid": True,
        "user": {
            "id": current_user.id,
            "username": current_user.username,
            "onboarding_completed": current_user.onboarding_completed,
        },
    }

