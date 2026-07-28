from pydantic import field_validator
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    DATABASE_URL: str

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        # Managed Postgres providers (e.g. Render) hand out postgres:// URLs;
        # SQLAlchemy 2 only accepts the postgresql:// scheme
        if v.startswith("postgres://"):
            v = v.replace("postgres://", "postgresql://", 1)
        return v
    OPENAI_API_KEY: str
    OPENAI_MODEL: str = "gpt-4.1-mini"
    BLUEIO_API_KEY: Optional[str] = None  # BlueIO API key from environment
    BLUEIO_API_BASE_URL: Optional[str] = None  # BlueIO API base URL from environment
    BLUEIO_WEBHOOK_SECRET: Optional[str] = None  # If Blooio provides webhook verification
    WEBSITE_URL: Optional[str] = None  # Website URL for SMS signup links

    CREATE_DEMO_USER: bool = False  # Create demo/demo user on startup (dev only)
    ADMIN_PASSWORD: Optional[str] = None  # Unlocks /admin/evals; unset = disabled

    # JWT Authentication settings
    SECRET_KEY: str  # Must be set in environment - no default!
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()


