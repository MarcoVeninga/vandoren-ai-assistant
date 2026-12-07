# Vandoren AI Storingsanalyse — TypeScript React + Python FastAPI & Strawberry

- `backend/` — **Python (FastAPI + Strawberry GraphQL + SQLite)**. Geen Ollama/AI meer: berichten komen binnen via een simpele GraphQL-mutation en worden live (WebSocket-subscription) naar de UI gepusht.
- `frontend/` — **TypeScript + React + Vite + Apollo Client** in VANDOREN-huisstijl.

## Live

- **Frontend (GitHub Pages):** https://marcoveninga.github.io/vandoren-ai-assistant/
- **GraphQL API (Render):** https://vandoren-ai-api.onrender.com/graphql — draait in de cloud, je laptop hoeft niet aan.
- Andere API kiezen: voeg `?api=https://jouw-server/graphql` toe aan de frontend-URL.

## Backend online zetten (eenmalig, gratis)

1. Log in op https://render.com met je GitHub-account.
2. **New → Blueprint** → kies deze repo. Render leest `render.yaml` en maakt de service `vandoren-ai-api`.
3. De vaste URL wordt `https://vandoren-ai-api.onrender.com/graphql`. Krijg je een andere naam, zet die dan één keer
   onder GitHub → Settings → Secrets and variables → Actions → Variables als `VITE_GRAPHQL_URL` en draai de Pages-workflow opnieuw.

Let op (gratis plan): de server slaapt na ~15 min zonder verkeer; de eerste request daarna duurt ±50 s.
De SQLite-database wordt gewist bij een herstart/redeploy — prima voor meldingen, niet voor permanente opslag.

## Melding vanaf afstand naar de UI sturen

Eén HTTP POST is genoeg. Iedereen met de URL kan dit doen (curl, Postman, Node-RED, PLC-gateway, Python…).
Het bericht verschijnt direct in de UI bij de gekozen machine.

```bash
curl -X POST https://vandoren-ai-api.onrender.com/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"mutation($c:String!,$m:ID){ pushAiUpdate(content:$c, machineId:$m){ id } }","variables":{"c":"Storing gedetecteerd: noodstop circuit onderbroken.","m":"lijn-1-casepacker"}}'
```

PowerShell:

```powershell
$body = @{ query = 'mutation($c:String!,$m:ID){ pushAiUpdate(content:$c, machineId:$m){ id } }'; variables = @{ c = 'Storing: noodstop onderbroken.'; m = 'lijn-1-casepacker' } } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri https://vandoren-ai-api.onrender.com/graphql -ContentType 'application/json' -Body $body
```

Python:

```python
import requests
requests.post("https://vandoren-ai-api.onrender.com/graphql", json={
    "query": "mutation($c:String!,$m:ID){ pushAiUpdate(content:$c, machineId:$m){ id } }",
    "variables": {"c": "Storing gedetecteerd", "m": "lijn-1-casepacker"},
})
```

C# (.NET 6+, geen extra packages):

```csharp
using System.Net.Http.Json;

var http = new HttpClient { Timeout = TimeSpan.FromSeconds(90) }; // eerste call na slaapstand kan ~50 s duren

var payload = new
{
    query = "mutation($c:String!,$m:ID){ pushAiUpdate(content:$c, machineId:$m){ id } }",
    variables = new { c = "Storing gedetecteerd: noodstop circuit onderbroken.", m = "lijn-1-casepacker" }
};

var res = await http.PostAsJsonAsync("https://vandoren-ai-api.onrender.com/graphql", payload);
Console.WriteLine(await res.Content.ReadAsStringAsync()); // bevat "errors" als er iets misging
```

Of in de browser via GraphiQL op `https://vandoren-ai-api.onrender.com/graphql`:

```graphql
mutation {
  pushAiUpdate(content: "Storing gedetecteerd: noodstop circuit onderbroken.", machineId: "lijn-1-casepacker") {
    id
  }
}
```

- `machineId` (optioneel, standaard `lijn-1-casepacker`): `lijn-1-casepacker`, `lijn-2-palletiser`, `menger-3`, `koeltunnel-1`.
- `messageId` (optioneel): geef hetzelfde id opnieuw mee om een bestaand bericht bij te werken in plaats van een nieuw te maken.
- `status` (optioneel): `COMPLETED` (standaard), `PENDING`, `STREAMING`, `ERROR`.

## Lokaal starten

Dubbelklik op `start.bat`, of handmatig:

```powershell
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

```powershell
cd frontend
npm.cmd run dev
```
