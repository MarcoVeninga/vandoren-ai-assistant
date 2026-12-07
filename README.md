# Vandoren AI Storingsanalyse — TypeScript React + Python FastAPI & Strawberry

- `backend/` — **Python (FastAPI + Strawberry GraphQL + SQLite `chat.db`)**, gekoppeld aan lokale Ollama (`llama3.2:1b`) met WebSocket Subscriptions op `http://localhost:8000/graphql`.
- `frontend/` — **TypeScript + React + Vite + Apollo Client** in VANDOREN-huisstijl op `http://localhost:5173/`.

## Starten

Dubbelklik op `start.bat`, of handmatig in twee terminals:

```powershell
# 1. Python FastAPI + Strawberry Back-end
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

```powershell
# 2. TypeScript React Frontend
cd frontend
npm.cmd run dev
```

## Storing pushen naar de UI (GraphQL Mutation)
Open `http://localhost:8000/graphql` (Strawberry GraphiQL IDE):
```graphql
mutation {
  pushAiUpdate(
    messageId: "storing-1"
    content: "Storing gedetecteerd: noodstop circuit onderbroken."
    status: COMPLETED
  ) {
    id
    status
  }
}
```
