from passlib.context import CryptContext
from sqlalchemy.orm import Session
from app.db.models import User, WaterSettings
from typing import Optional, Dict, Any
import json

# Use bcrypt_sha256 as primary scheme (handles passwords longer than 72 bytes automatically)
# Also support bcrypt for backward compatibility with existing hashes
pwd_context = CryptContext(schemes=["bcrypt_sha256", "bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """Hash a password using bcrypt_sha256.

    bcrypt_sha256 automatically handles passwords longer than 72 bytes by
    pre-hashing with SHA-256 before applying bcrypt.
    """
    if not isinstance(password, str):
        password = str(password)

    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    if not hashed_password:
        return False

    if not isinstance(plain_password, str):
        plain_password = str(plain_password)

    return pwd_context.verify(plain_password, hashed_password)


def authenticate_user(db: Session, username: str, password: str) -> Optional[User]:
    """Authenticate a user by username (case-insensitive) and password."""
    from sqlalchemy import func
    user = db.query(User).filter(func.lower(User.username) == username.strip().lower()).first()
    if not user:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_user(
    db: Session,
    username: str,
    password: str,
    name: Optional[str] = None,
    phone_number: Optional[str] = None,
    email: Optional[str] = None,
    onboarding_data: Optional[Dict[str, Any]] = None
) -> User:
    """Create a new user with hashed password and onboarding details."""
    # Check if username already exists (case-insensitive, since login is too)
    from sqlalchemy import func
    username = username.strip()
    existing_user = db.query(User).filter(func.lower(User.username) == username.lower()).first()
    if existing_user:
        raise ValueError("Username already exists")

    if email:
        existing_email = db.query(User).filter(User.email == email).first()
        if existing_email:
            raise ValueError("Email already exists")

    if phone_number:
        existing_phone = db.query(User).filter(User.phone_number == phone_number).first()
        if existing_phone:
            raise ValueError("Phone number already registered")

    password_hash = hash_password(password)

    onboarding_data_json = None
    if onboarding_data:
        onboarding_data_json = json.dumps(onboarding_data)

    user = User(
        username=username,
        password_hash=password_hash,
        name=name,
        phone_number=phone_number,
        email=email,
        onboarding_completed=False,
        onboarding_data=onboarding_data_json
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # If onboarding_data includes water goal, use it; otherwise default to 2000ml
    daily_goal = 2000
    if onboarding_data and "daily_water_goal_ml" in onboarding_data:
        daily_goal = onboarding_data["daily_water_goal_ml"]

    settings = WaterSettings(
        user_id=user.id,
        daily_goal_ml=daily_goal,
        reminder_interval_min=120
    )
    db.add(settings)
    db.commit()

    return user


def get_user_by_username(db: Session, username: str) -> Optional[User]:
    """Get user by username."""
    return db.query(User).filter(User.username == username).first()


def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    """Get user by ID."""
    return db.query(User).filter(User.id == user_id).first()

