from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Time, Boolean, Text, Float
from sqlalchemy.orm import relationship
from datetime import datetime
from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=True)
    password_hash = Column(String, nullable=True)
    email = Column(String, unique=True, index=True, nullable=True)
    phone_number = Column(String, nullable=True)
    external_id = Column(String, unique=True, index=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Onboarding fields
    name = Column(String, nullable=True)
    onboarding_completed = Column(Boolean, default=False, nullable=False)
    onboarding_data = Column(Text, nullable=True)  # JSON string for storing onboarding responses

    # Physical attributes
    height_cm = Column(Float, nullable=True)
    weight_kg = Column(Float, nullable=True)

    water_settings = relationship("WaterSettings", back_populates="user", uselist=False)
    water_logs = relationship("WaterLog", back_populates="user")
    reminder_events = relationship("ReminderEvent", back_populates="user")
    food_logs = relationship("FoodLog", back_populates="user")
    nutrition_settings = relationship("NutritionSettings", back_populates="user", uselist=False)
    messages = relationship("Message", back_populates="user")


class WaterSettings(Base):
    __tablename__ = "water_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    daily_goal_ml = Column(Integer, default=2000, nullable=False)
    reminder_interval_min = Column(Integer, default=120, nullable=False)
    quiet_hours_start = Column(Time, nullable=True)
    quiet_hours_end = Column(Time, nullable=True)
    timezone = Column(String, default="UTC", nullable=False)

    user = relationship("User", back_populates="water_settings")


class WaterLog(Base):
    __tablename__ = "water_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    amount_ml = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="water_logs")


class ReminderEvent(Base):
    __tablename__ = "reminder_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scheduled_for = Column(DateTime, nullable=False)
    sent_at = Column(DateTime, nullable=True)
    status = Column(String, default="scheduled", nullable=False)  # scheduled, sent, skipped
    message = Column(Text, nullable=True)

    user = relationship("User", back_populates="reminder_events")


class FoodLog(Base):
    __tablename__ = "food_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    food_name = Column(String, nullable=False)  # e.g., "Big Mac", "large fries"
    description = Column(Text, nullable=True)  # User's description if provided

    # Nutrition values (stored in calories and grams)
    calories = Column(Integer, nullable=False)
    protein_g = Column(Float, nullable=False, default=0)
    fat_g = Column(Float, nullable=False, default=0)
    carbs_g = Column(Float, nullable=False, default=0)
    fiber_g = Column(Float, nullable=True, default=0)
    sugar_g = Column(Float, nullable=True, default=0)

    # Serving information
    serving_size = Column(String, nullable=True)  # e.g., "1 burger", "large"
    serving_amount = Column(Float, nullable=True)  # e.g., 1.0, 2.5

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    meal_type = Column(String, nullable=True)  # "breakfast", "lunch", "dinner", "snack"

    user = relationship("User", back_populates="food_logs")


class NutritionSettings(Base):
    __tablename__ = "nutrition_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)

    # Daily goals
    daily_calorie_goal = Column(Integer, default=2000, nullable=False)
    daily_protein_goal = Column(Integer, default=150, nullable=False)  # grams
    daily_fat_goal = Column(Integer, default=65, nullable=False)  # grams
    daily_carb_goal = Column(Integer, default=250, nullable=False)  # grams

    # Preferences
    preferred_units = Column(String, default="metric", nullable=False)  # metric/imperial

    user = relationship("User", back_populates="nutrition_settings")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    phone_number = Column(String, nullable=True)
    message_text = Column(Text, nullable=False)
    direction = Column(String, nullable=False)  # 'incoming' or 'outgoing'
    source = Column(String, nullable=False)  # 'web', 'blueio' (legacy 'twilio' values may exist)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    blueio_message_id = Column(String, nullable=True)

    user = relationship("User", back_populates="messages")
