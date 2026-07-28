# RITA, your health tracking buddy

Every calorie-tracking app I tried wanted a subscription and made me fill out three forms just to log a sandwich. Texting a friend is easier, so I built the friend. RITA is an AI agent you just talk to: *"had a big mac and fries"*, *"drank 500ml"*, or send a photo of your plate. It estimates the nutrition, logs it, and keeps score against your goals. No forms, no barcode hunting, no subscription.

![RITA demo preview](docs/rita-preview.gif)

**▶ [Watch the full 90-second demo](docs/rita-demo.mp4)**

## What it does

- **Chat is the interface**: natural language in, streamed replies out. The agent estimates calories/macros itself, handles units ("16 oz", "a gallon"), logs multiple foods from one message, and undoes mistakes ("remove the eggs").
- **Photo logging**: snap your meal and a vision model identifies the items, then the agent logs each one.
- **It knows you**: remembers your conversation (Postgres-backed memory), your goals, your timezone, your logging streak 🔥, and your habits: *"the usual for breakfast"* logs what you typically eat.
- **Proactive coach**: around 9pm it reviews your day unprompted and sends a short wrap-up with one suggestion for tomorrow.
- **Live dashboard**: animated water glass that fills as you drink, macro bars, 30-day trends, streaks, a 3-step onboarding that calculates your goals from your body stats, and a stats page with theme personalization.
- **Tested like a product**: a 31-case eval suite runs real prompts against the live model and asserts the agent picks the right tool with sane arguments (100% passing). A hidden password-gated dashboard streams eval results live.

## How it's built

FastAPI + PostgreSQL + a LangGraph tool-calling agent (OpenAI `gpt-4.1-mini`, ~$0.001 per message):

```
user message → [LLM + 12 bound tools] ⇄ [ToolNode: DB operations] → streamed reply
```

The model does intent detection, entity extraction, and unit conversion; 12 tools (`app/graph/tools.py`) do the real database work. Conversation state checkpoints to Postgres per user, so memory survives restarts.

```
app/
├── api/          # FastAPI routes (auth, chat, account, admin, blueio)
├── core/         # Config, JWT auth
├── db/           # SQLAlchemy models, session, migrations
├── graph/        # LangGraph agent: graph.py, tools.py, vision.py
└── services/     # Reminders, daily coach, auth helpers
static/           # Frontend (vanilla JS, no framework)
evals/            # Agent eval suite
```

## Run it locally

Prerequisites: Python 3.12+, PostgreSQL, an OpenAI API key.

```bash
createdb ritahealth
cp .env.example .env   # fill in DATABASE_URL, OPENAI_API_KEY, SECRET_KEY
./scripts/run_dev.sh
```

Open http://127.0.0.1:8001. Set `CREATE_DEMO_USER=true` in `.env` for a `demo`/`demo` account (dev only).

Run the evals: `.venv/bin/python evals/run_evals.py` (~2¢ per run).

