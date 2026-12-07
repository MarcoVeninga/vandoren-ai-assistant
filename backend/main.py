import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from enum import Enum
import os
from pathlib import Path
import sqlite3
import json
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import strawberry
from strawberry.fastapi import GraphQLRouter
from strawberry.scalars import JSON

DB_PATH = Path(os.getenv("DB_PATH", Path(__file__).with_name("chat.db")))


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
    # Volledige storingsmelding (JSON) als het bericht via pushMelding binnenkwam
    payload: JSON | None = None


MACHINES: list[Machine] = [
    Machine(
        id=strawberry.ID("lijn-1-casepacker"),
        name="Product voorbereiding",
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
            user_name TEXT,
            payload TEXT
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
    if "payload" not in _cols:
        _conn.execute("ALTER TABLE messages ADD COLUMN payload TEXT")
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
        payload=json.loads(row["payload"]) if row["payload"] else None,
    )


def save_message(msg: Message) -> None:
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, machine_id, role, content, status, created_at, reply_to_id, user_name, payload)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET content = excluded.content, status = excluded.status,
                payload = excluded.payload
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
                json.dumps(msg.payload, ensure_ascii=False) if msg.payload is not None else None,
            ),
        )


# ============================================================================
# IN-MEMORY PUBSUB (live updates naar de UI via WebSocket)
# ============================================================================
subscribers: set[asyncio.Queue[tuple[str, object]]] = set()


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


def parse_melding(raw: Any) -> dict[str, Any]:
    """Accepteert de melding als object óf als string met JSON erin (ook dubbel ge-encodeerd)."""
    for _ in range(3):
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8-sig")
        if not isinstance(raw, str):
            break
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"melding is geen geldige JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("melding moet een JSON-object zijn (bijv. {\"melding_id\": ...})")
    return raw


def store_melding(melding: Any, machine_id: str | None = None) -> Message:
    """Slaat een storingsmelding (JSON) op en pusht hem live naar de UI.

    Dezelfde melding_id opnieuw sturen werkt de bestaande kaart bij (bijv. open: false).
    """
    melding = parse_melding(melding)
    melding_id = str(melding.get("melding_id") or uuid.uuid4().hex[:12])
    msg_id = f"melding-{melding_id}"
    raw_machine = machine_id or melding.get("machine_id") or DEFAULT_MACHINE_ID

    with get_db() as conn:
        row = conn.execute("SELECT created_at FROM messages WHERE id = ?", (msg_id,)).fetchone()

    titel = melding.get("titel") or "Storingsmelding"
    code = melding.get("code")
    msg = Message(
        id=strawberry.ID(msg_id),
        machine_id=find_machine(str(raw_machine)).id,
        role=Role.ASSISTANT,
        content=str(melding.get("tekst") or (f"{code}: {titel}" if code else titel)),
        status=MessageStatus.COMPLETED,
        created_at=row["created_at"] if row else datetime.now(timezone.utc).isoformat(),
        payload=melding,
    )
    save_message(msg)
    publish("updated", msg)
    return msg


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
        save_message(user_msg)
        publish("updated", user_msg)
        return user_msg

    @strawberry.mutation
    async def push_ai_update(
        self,
        content: str,
        machine_id: strawberry.ID | None = None,
        message_id: strawberry.ID | None = None,
        status: MessageStatus = MessageStatus.COMPLETED,
    ) -> Message:
        message_id = message_id or strawberry.ID(f"msg-{uuid.uuid4().hex[:12]}-ai")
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
    async def push_melding(self, melding: JSON, machine_id: strawberry.ID | None = None) -> Message:
        return store_melding(melding, str(machine_id) if machine_id else None)

    @strawberry.mutation
    async def clear_messages(self, machine_id: strawberry.ID) -> bool:
        target = str(find_machine(str(machine_id)).id)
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


@app.get("/")
def health() -> dict[str, str]:
    return {"status": "ok", "graphql": "/graphql"}


@app.post("/melding")
async def post_melding(request: Request, machine_id: str | None = None) -> dict[str, str]:
    """Simpelste route: POST de melding als body (object of JSON-string, elk content-type)."""
    try:
        msg = store_melding(await request.body(), machine_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": str(msg.id), "machineId": str(msg.machine_id)}
