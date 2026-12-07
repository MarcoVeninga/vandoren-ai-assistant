import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from enum import Enum
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx
import strawberry
from strawberry.fastapi import GraphQLRouter

OLLAMA_URL = os.getenv("LOCAL_AI_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
DB_PATH = Path(__file__).with_name("chat.db")


# ============================================================================
# GRAPHQL TYPES & BESCHIKBARE MACHINES
# ============================================================================
@strawberry.enum
class Role(Enum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"
    SYSTEM = "SYSTEM"


@strawberry.enum
class MessageStatus(Enum):
    PENDING = "PENDING"
    STREAMING = "STREAMING"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


@strawberry.type
class Machine:
    id: strawberry.ID
    name: str
    location: str
    plc_endpoint: str


@strawberry.type
class Message:
    id: strawberry.ID
    machine_id: strawberry.ID
    role: Role
    content: str
    status: MessageStatus
    created_at: str
    reply_to_id: strawberry.ID | None = None
    user_name: str | None = None


MACHINES: list[Machine] = [
    Machine(
        id=strawberry.ID("lijn-1-casepacker"),
        name="Lijn 1 — Casepacker",
        location="Hal A",
        plc_endpoint="opc.tcp://10.0.1.10:4840",
    ),
    Machine(
        id=strawberry.ID("lijn-2-palletiser"),
        name="Lijn 2 — Palletiser",
        location="Hal A",
        plc_endpoint="opc.tcp://10.0.1.20:4840",
    ),
    Machine(
        id=strawberry.ID("menger-3"),
        name="Doseer- & Menginstallatie 3",
        location="Hal B",
        plc_endpoint="opc.tcp://10.0.2.15:4840",
    ),
    Machine(
        id=strawberry.ID("koeltunnel-1"),
        name="Koeltunnel & Transport 1",
        location="Hal C",
        plc_endpoint="opc.tcp://10.0.3.12:4840",
    ),
]
DEFAULT_MACHINE_ID = str(MACHINES[0].id)


def find_machine(machine_id: str) -> Machine:
    return next((m for m in MACHINES if str(m.id) == machine_id), MACHINES[0])


# ============================================================================
# SQLITE OPSLAG (WAL-modus + index per machine)
# ============================================================================
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


with get_db() as _conn:
    _conn.execute("PRAGMA journal_mode=WAL;")
    _conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            machine_id TEXT NOT NULL DEFAULT '{DEFAULT_MACHINE_ID}',
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            reply_to_id TEXT,
            user_name TEXT
        )
        """
    )
    _cols = {r["name"] for r in _conn.execute("PRAGMA table_info(messages)").fetchall()}
    if "machine_id" not in _cols:
        _conn.execute(
            f"ALTER TABLE messages ADD COLUMN machine_id TEXT NOT NULL DEFAULT '{DEFAULT_MACHINE_ID}'"
        )
    if "user_name" not in _cols:
        _conn.execute("ALTER TABLE messages ADD COLUMN user_name TEXT")
    _conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_machine_created ON messages(machine_id, created_at)"
    )


def row_to_message(row: sqlite3.Row) -> Message:
    return Message(
        id=strawberry.ID(row["id"]),
        machine_id=strawberry.ID(row["machine_id"] or DEFAULT_MACHINE_ID),
        role=Role(row["role"]),
        content=row["content"],
        status=MessageStatus(row["status"]),
        created_at=row["created_at"],
        reply_to_id=strawberry.ID(row["reply_to_id"]) if row["reply_to_id"] else None,
        user_name=row["user_name"],
    )


def save_message(msg: Message) -> None:
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, machine_id, role, content, status, created_at, reply_to_id, user_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET content = excluded.content, status = excluded.status
            """,
            (
                str(msg.id),
                str(msg.machine_id),
                msg.role.value,
                msg.content,
                msg.status.value,
                msg.created_at,
                str(msg.reply_to_id) if msg.reply_to_id else None,
                msg.user_name,
            ),
        )


# ============================================================================
# IN-MEMORY PUBSUB & OLLAMA STREAMING MET MACHINE-CONTEXT
# ============================================================================
subscribers: set[asyncio.Queue[tuple[str, object]]] = set()
active_tasks: dict[str, set[asyncio.Task[None]]] = {}


def publish(topic: str, payload: object) -> None:
    for queue in list(subscribers):
        queue.put_nowait((topic, payload))


async def subscribe_events(topic: str) -> AsyncGenerator[object, None]:
    queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()
    subscribers.add(queue)
    try:
        while True:
            ev_topic, payload = await queue.get()
            if ev_topic == topic:
                yield payload
    finally:
        subscribers.discard(queue)


async def stream_ollama(ai_msg: Message, user_name: str | None) -> None:
    machine = find_machine(str(ai_msg.machine_id))
    # shortcut: stuurt alle voltooide berichten van deze machine mee; inkorten bij hele lange sessies
    with get_db() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE machine_id = ? AND status = 'COMPLETED' ORDER BY created_at",
            (str(machine.id),),
        ).fetchall()

    clean_user = (user_name or "")[:60].replace("\n", " ").strip()
    operator_info = f"Ingelogde operator: {clean_user}. " if clean_user else ""
    system_prompt = (
        "Je bent een Nederlandstalige industriële AI-assistent van Vandoren. "
        f"{operator_info}"
        f"Deze sessie is ingelogd op machine '{machine.name}' "
        f"(locatie: {machine.location}, PLC-verbinding: {machine.plc_endpoint}). "
        "Betrek vragen en storingsanalyses op deze specifieke machine en antwoord kort en duidelijk in het Nederlands."
    )

    history = [
        {"role": "system", "content": system_prompt},
        *[{"role": r["role"].lower(), "content": r["content"]} for r in rows],
    ]

    chunks: list[str] = []
    last_push = 0.0

    try:
        timeout = httpx.Timeout(300.0, connect=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                OLLAMA_URL,
                json={
                    "model": OLLAMA_MODEL,
                    "stream": True,
                    "options": {"num_predict": 512, "repeat_penalty": 1.15},
                    "messages": history,
                },
            ) as res:
                if res.status_code >= 400:
                    body = (await res.aread()).decode("utf-8", errors="replace")
                    raise RuntimeError(f"Ollama HTTP {res.status_code}: {body}")

                async for line in res.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if "error" in part:
                        raise RuntimeError(part["error"])
                    token = part.get("message", {}).get("content", "")
                    if token:
                        chunks.append(token)

                    now = time.monotonic()
                    if chunks and now - last_push > 0.08:
                        ai_msg.content = "".join(chunks)
                        ai_msg.status = MessageStatus.STREAMING
                        publish("updated", ai_msg)
                        last_push = now

        ai_msg.content = "".join(chunks).strip()
        ai_msg.status = MessageStatus.COMPLETED
        save_message(ai_msg)
        publish("updated", ai_msg)
    except asyncio.CancelledError:
        return
    except Exception as exc:
        ai_msg.content = f"Kan lokale AI ({OLLAMA_MODEL}) niet bereiken: {exc}"
        ai_msg.status = MessageStatus.ERROR
        save_message(ai_msg)
        publish("updated", ai_msg)


# ============================================================================
# STRAWBERRY QUERIES, MUTATIONS & SUBSCRIPTIONS
# ============================================================================
@strawberry.type
class Query:
    @strawberry.field
    def machines(self) -> list[Machine]:
        return MACHINES

    @strawberry.field
    def messages(self, machine_id: strawberry.ID) -> list[Message]:
        target = str(find_machine(str(machine_id)).id)
        with get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE machine_id = ? ORDER BY created_at",
                (target,),
            ).fetchall()
        return [row_to_message(r) for r in rows]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def send_prompt(
        self,
        content: str,
        machine_id: strawberry.ID,
        user_name: str | None = None,
    ) -> Message:
        # shortcut: valideert Keycloak JWT nog niet server-side in lokale dev-modus; JWKS-check toevoegen bij Keycloak livegang
        now = datetime.now(timezone.utc)
        uid = uuid.uuid4().hex[:12]
        m_id = find_machine(str(machine_id)).id

        user_msg = Message(
            id=strawberry.ID(f"msg-{uid}-user"),
            machine_id=m_id,
            role=Role.USER,
            content=content.strip(),
            status=MessageStatus.COMPLETED,
            created_at=now.isoformat(),
            user_name=user_name,
        )
        ai_msg = Message(
            id=strawberry.ID(f"msg-{uid}-ai"),
            machine_id=m_id,
            role=Role.ASSISTANT,
            content="",
            status=MessageStatus.PENDING,
            created_at=(now + timedelta(milliseconds=1)).isoformat(),
            reply_to_id=user_msg.id,
        )

        save_message(user_msg)
        save_message(ai_msg)
        publish("updated", user_msg)
        publish("updated", ai_msg)

        task = asyncio.create_task(stream_ollama(ai_msg, user_name))
        bucket = active_tasks.setdefault(str(m_id), set())
        bucket.add(task)
        task.add_done_callback(bucket.discard)
        return user_msg

    @strawberry.mutation
    async def push_ai_update(
        self,
        message_id: strawberry.ID,
        content: str,
        machine_id: strawberry.ID | None = None,
        status: MessageStatus = MessageStatus.COMPLETED,
    ) -> Message:
        with get_db() as conn:
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (str(message_id),)).fetchone()

        raw_machine = str(machine_id) if machine_id else (row["machine_id"] if row else DEFAULT_MACHINE_ID)
        m_id = find_machine(raw_machine).id
        created_at = row["created_at"] if row else datetime.now(timezone.utc).isoformat()
        reply_to_id = strawberry.ID(row["reply_to_id"]) if (row and row["reply_to_id"]) else None

        msg = Message(
            id=message_id,
            machine_id=m_id,
            role=Role.ASSISTANT,
            content=content,
            status=status,
            created_at=created_at,
            reply_to_id=reply_to_id,
        )
        save_message(msg)
        publish("updated", msg)
        return msg

    @strawberry.mutation
    async def clear_messages(self, machine_id: strawberry.ID) -> bool:
        target = str(find_machine(str(machine_id)).id)
        for task in list(active_tasks.get(target, set())):
            task.cancel()
        with get_db() as conn:
            conn.execute("DELETE FROM messages WHERE machine_id = ?", (target,))
        publish("cleared", target)
        return True


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def message_updated(self, machine_id: strawberry.ID) -> AsyncGenerator[Message, None]:
        target = str(find_machine(str(machine_id)).id)
        async for payload in subscribe_events("updated"):
            if isinstance(payload, Message) and str(payload.machine_id) == target:
                yield payload

    @strawberry.subscription
    async def messages_cleared(self, machine_id: strawberry.ID) -> AsyncGenerator[strawberry.ID, None]:
        target = str(find_machine(str(machine_id)).id)
        async for payload in subscribe_events("cleared"):
            if isinstance(payload, str) and payload == target:
                yield strawberry.ID(payload)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)

app = FastAPI(title="Vandoren AI Storingsanalyse API")
# shortcut: staat alle WebSocket/CORS origins toe voor lokaal gebruik; beperk tot eigen domein in productie
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(GraphQLRouter(schema, allowed_origins=["*"]), prefix="/graphql")
