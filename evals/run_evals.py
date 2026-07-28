"""Eval harness for RITA's tool-calling accuracy.

Sends canned user messages to the real model with the real system prompt and
tool schemas, then asserts the model picked the right tool with sane arguments.
Tools are never executed, so nothing touches the database.

Run:  .venv/bin/python evals/run_evals.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain.chat_models import init_chat_model
from langchain.messages import HumanMessage, SystemMessage

from app.core.config import settings
from app.graph.graph import SYSTEM_PROMPT
from app.graph.tools import TOOLS

# Fixed fake context so evals are reproducible regardless of who runs them
CONTEXT = (
    "\n\nCurrent context:\n"
    "- Local date and time: Tuesday July 21, 2:00 PM\n"
    "- User's name: Demo\n"
    "- Weight: 82.5kg\n"
    "- Height: 180cm"
)

# a brand new user, no stats saved yet, onboarding not done
FRESH_CONTEXT = (
    "\n\nCurrent context:\n"
    "- Local date and time: Tuesday July 21, 2:00 PM\n"
    "- User's name: NewUser\n"
    "- Onboarding: not completed yet"
)


# assertion helpers. calls is a list of (tool_name, args_dict) from one message.

def no_tool(calls):
    return len(calls) == 0


def calls_tool(name, **arg_ranges):
    """Exactly one call to `name`; each kwarg is (lo, hi) bounds for that arg."""
    def check(calls):
        matching = [args for n, args in calls if n == name]
        if len(matching) != 1:
            return False
        args = matching[0]
        for arg, (lo, hi) in arg_ranges.items():
            if arg not in args or not (lo <= float(args[arg]) <= hi):
                return False
        return True
    return check


def logs_n_foods(n, total_cal_lo, total_cal_hi):
    """Exactly n log_food calls; combined calories (x servings) within bounds."""
    def check(calls):
        foods = [args for name, args in calls if name == "log_food"]
        if len(foods) != n:
            return False
        total = sum(a.get("calories", 0) * a.get("servings", 1) for a in foods)
        return total_cal_lo <= total <= total_cal_hi
    return check


def undo_food_named(fragment):
    """Undoing right away or listing today's logs first are both fine here."""
    def check(calls):
        if [args for n, args in calls if n == "list_today_logs"]:
            return True
        matching = [args for n, args in calls if n == "undo_last_log"]
        return (
            len(matching) == 1
            and matching[0].get("kind") == "food"
            and fragment in matching[0].get("food_name", "").lower()
        )
    return check


CASES = [
    # water logging + unit conversion
    ("drank a big glass of water", calls_tool("log_water", amount_ml=(200, 500))),
    ("just chugged a liter of water", calls_tool("log_water", amount_ml=(1000, 1000))),
    ("had 16 oz of water", calls_tool("log_water", amount_ml=(450, 500))),
    ("drank 2 cups of water", calls_tool("log_water", amount_ml=(450, 500))),
    ("finished my water bottle", calls_tool("log_water", amount_ml=(300, 1000))),
    # food logging + estimation
    ("I ate a big mac", logs_n_foods(1, 500, 650)),
    ("ate 2 scrambled eggs and toast", logs_n_foods(2, 200, 450)),
    ("had 2 slices of pepperoni pizza", logs_n_foods(1, 400, 800)),
    ("protein shake and a banana for breakfast", logs_n_foods(2, 200, 500)),
    ("just a black coffee", logs_n_foods(1, 0, 20)),
    ("had a chipotle chicken bowl for lunch", logs_n_foods(1, 600, 1100)),
    # status + history
    ("how am I doing today?", calls_tool("get_status")),
    ("how much water have I had?", calls_tool("get_status")),
    ("what did I eat today?", calls_tool("list_today_logs")),
    ("how did I do this week?", calls_tool("get_history")),
    # habit memory
    ("I'll have the usual for breakfast", calls_tool("get_usual_foods")),
    ("gimme the usual", calls_tool("get_usual_foods")),
    # goals + unit conversion
    ("set my water goal to 3 liters", calls_tool("set_water_goal", goal_ml=(3000, 3000))),
    ("I want to drink a gallon a day", calls_tool("set_water_goal", goal_ml=(3700, 3850))),
    ("change my calorie goal to 2200", calls_tool("set_nutrition_goals", calorie_goal=(2200, 2200))),
    ("set my protein goal to 150 grams", calls_tool("set_nutrition_goals", protein_goal_g=(150, 150))),
    # profile + unit conversion
    ("I weigh 200 pounds now", calls_tool("update_profile", weight_kg=(90, 91))),
    ("I'm 6 feet tall btw", calls_tool("update_profile", height_cm=(182, 184))),
    # undo
    ("undo that last water log", calls_tool("undo_last_log")),
    ("remove the eggs", undo_food_named("egg")),
    # reminders
    ("remind me to drink water every 2 hours", calls_tool("set_water_reminder", interval_minutes=(120, 120))),
    ("stop reminding me", calls_tool("set_water_reminder", interval_minutes=(0, 0))),
    ("when is my next reminder?", calls_tool("get_reminder_info")),
    # must NOT log or call tools
    ("whats the capital of france?", no_tool),
    ("yesterday I ate a whole pizza", no_tool),
    ("how much protein is in one egg?", no_tool),
    # chat onboarding, fresh user context
    (
        "i'm 180 pounds and 6 feet tall",
        calls_tool("update_profile", weight_kg=(81, 82), height_cm=(182, 184)),
        FRESH_CONTEXT,
    ),
    # should ask a question first, not guess numbers and set goals blind
    ("set me up", no_tool, FRESH_CONTEXT),
]


def build_model():
    return init_chat_model(
        f"openai:{settings.OPENAI_MODEL}",
        temperature=0.3,
        api_key=settings.OPENAI_API_KEY,
    ).bind_tools(TOOLS)


async def run_case(model, message, check, context=CONTEXT):
    msgs = [SystemMessage(content=SYSTEM_PROMPT + context), HumanMessage(content=message)]
    response = await model.ainvoke(msgs)
    calls = [(tc["name"], tc["args"]) for tc in (response.tool_calls or [])]
    passed = check(calls)
    shown = "; ".join(f"{n}({', '.join(f'{k}={v}' for k, v in a.items())})" for n, a in calls) or "no tool"
    return passed, message, shown


async def main():
    model = build_model()
    results = await asyncio.gather(*(run_case(model, *case) for case in CASES))

    passed = 0
    for ok, message, shown in results:
        print(f"{'PASS' if ok else 'FAIL'}  {message!r:55} -> {shown}")
        passed += ok
    total = len(results)
    print(f"\n{passed}/{total} passed ({passed / total:.0%}) on {settings.OPENAI_MODEL}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
