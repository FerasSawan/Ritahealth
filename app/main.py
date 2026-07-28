from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.executors.pool import ThreadPoolExecutor
from app.api import chat, auth, blueio, account, admin
from app.core.config import settings
from app.services.reminders import process_reminders
from app.services.auth import create_user, get_user_by_username
from app.db.session import SessionLocal
from app.db.migrations import ensure_database_schema
import os
import atexit
import asyncio

scheduler = BackgroundScheduler(executors={'default': ThreadPoolExecutor(20)})


def create_default_user():
    """Create a default demo user if it doesn't exist."""
    db = SessionLocal()
    try:
        demo_user = get_user_by_username(db, "demo")
        if not demo_user:
            create_user(db, "demo", "demo")
            print("Created default user: demo / demo")
        else:
            print("Default user already exists: demo / demo")
    except Exception as e:
        print(f"Could not create default user: {e}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_database_schema()

    # Create default demo user only when explicitly enabled (dev/testing)
    if settings.CREATE_DEMO_USER:
        create_default_user()

    # Agent graph + Postgres-backed conversation memory
    from app.graph.graph import init_graph, close_graph
    await init_graph()

    # push-based message stream: listens for pg_notify on new message rows
    from app.services import message_bus
    message_bus.start(asyncio.get_running_loop())

    scheduler.start()
    scheduler.add_job(
        process_reminders,
        "interval",
        seconds=5,
        id="process_reminders",
        replace_existing=True
    )
    from app.services.coach import process_coach_summaries
    scheduler.add_job(
        process_coach_summaries,
        "interval",
        minutes=10,  # fires within the 9pm local hour for each user
        id="coach_summaries",
        replace_existing=True
    )
    atexit.register(lambda: scheduler.shutdown())
    yield
    scheduler.shutdown()
    await message_bus.stop()
    await close_graph()


app = FastAPI(
    title="Food Buddy RITA",
    description="Water tracking buddy with multi-agent LangGraph",
    lifespan=lifespan
)

static_dir = os.path.join(os.path.dirname(__file__), "..", "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def root():
    """Redirect to login page."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/login")

@app.get("/login")
async def login_page():
    """Serve the login page."""
    static_file = os.path.join(static_dir, "login.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Login page not found"}

@app.get("/signup")
async def signup_page():
    """Serve the signup page."""
    static_file = os.path.join(static_dir, "signup.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Signup page not found"}

@app.get("/app")
async def app_page():
    """Serve the main app page."""
    static_file = os.path.join(static_dir, "app.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "App page not found"}

@app.get("/onboarding")
async def onboarding_page():
    """Serve the onboarding page."""
    static_file = os.path.join(static_dir, "onboarding.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Onboarding page not found"}

@app.get("/account")
async def account_page():
    """Serve the account management page."""
    static_file = os.path.join(static_dir, "account.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Account page not found"}


@app.get("/stats")
async def stats_page():
    """Serve the stats & personalization page."""
    static_file = os.path.join(static_dir, "stats.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Stats page not found"}


@app.get("/admin/evals")
async def admin_evals_page():
    """Hidden evals dashboard, not linked anywhere, password-gated by the API."""
    static_file = os.path.join(static_dir, "admin.html")
    if os.path.exists(static_file):
        return FileResponse(static_file)
    return {"message": "Admin page not found"}


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


app.include_router(auth.router, prefix="/api", tags=["auth"])
app.include_router(account.router, prefix="/api", tags=["account"])
app.include_router(chat.router, tags=["chat"])
app.include_router(blueio.router, tags=["blueio"])
app.include_router(admin.router, prefix="/api", tags=["admin"])

