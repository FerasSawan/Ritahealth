"""In-process pub/sub for new-message notifications.

Listens on the Postgres 'rita_messages' channel (see the messages_notify_trigger
migration) and fans out message ids to whichever user is subscribed. This
replaces polling in the SSE stream: instead of the endpoint checking the db
every 2s, Postgres tells us the instant a row is inserted.
"""
import asyncio
import json
import psycopg
from app.core.config import settings

CHANNEL = "rita_messages"
MAX_BACKOFF_SECONDS = 30


def _raw_connect_url() -> str:
    """SQLAlchemy's DATABASE_URL may say postgresql+psycopg2://; psycopg3
    wants a plain postgresql:// scheme, no driver suffix."""
    url = settings.DATABASE_URL
    scheme, _, rest = url.partition("://")
    scheme = scheme.split("+")[0]
    return f"{scheme}://{rest}"

# user_id -> set of queues, one queue per open SSE connection for that user
_subscribers: dict[int, set[asyncio.Queue]] = {}
_listen_task: asyncio.Task | None = None


def subscribe(user_id: int) -> asyncio.Queue:
    """Register a new listener for a user. Call unsubscribe() when done."""
    queue: asyncio.Queue = asyncio.Queue()
    _subscribers.setdefault(user_id, set()).add(queue)
    return queue


def unsubscribe(user_id: int, queue: asyncio.Queue) -> None:
    queues = _subscribers.get(user_id)
    if not queues:
        return
    queues.discard(queue)
    if not queues:
        _subscribers.pop(user_id, None)


def _dispatch(user_id: int, message_id: int) -> None:
    for queue in _subscribers.get(user_id, ()):
        queue.put_nowait(message_id)


async def _listen_forever() -> None:
    """Own a single dedicated connection, LISTEN for notifies, reconnect on failure."""
    backoff = 1
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(
                _raw_connect_url(), autocommit=True
            ) as conn:
                await conn.execute(f"LISTEN {CHANNEL};")
                print("[message_bus] listening for notifies")
                backoff = 1  # reset once we're connected cleanly
                async for notify in conn.notifies():
                    try:
                        payload = json.loads(notify.payload)
                        _dispatch(payload["user_id"], payload["id"])
                    except (json.JSONDecodeError, KeyError) as e:
                        print(f"[message_bus] bad notify payload: {e}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[message_bus] listen connection died: {e}, retrying in {backoff}s")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)


def start(loop: asyncio.AbstractEventLoop) -> None:
    global _listen_task
    _listen_task = loop.create_task(_listen_forever())


async def stop() -> None:
    global _listen_task
    if _listen_task is not None:
        _listen_task.cancel()
        try:
            await _listen_task
        except asyncio.CancelledError:
            pass
        _listen_task = None
