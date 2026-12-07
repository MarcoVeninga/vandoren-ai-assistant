# Vandoren AI Storingsanalyse — TypeScript React + Python FastAPI & Strawberry

- `backend/` — **Python (FastAPI + Strawberry GraphQL + SQLite)**.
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

## Storingsmelding (.json-bestand) naar de UI sturen

Een melding-bestand (`melding_id`, `code`, `titel`, `operator_stappen`, `monteur_stappen`, …) wordt in de UI als
kaart getoond: code en titel, status Open/Afgehandeld, "Wat u zelf doet" en apart "Voor de technische dienst".
Stuur je dezelfde `melding_id` opnieuw (bijv. met `"open": false`), dan wordt de bestaande kaart live bijgewerkt.

**Simpelst — het bestand zoals het is naar `/melding`:**

```powershell
Invoke-RestMethod -Method Post -Uri "https://vandoren-ai-api.onrender.com/melding?machine_id=lijn-1-casepacker" -ContentType 'application/json; charset=utf-8' -InFile .\melding.json
```

```bash
curl -X POST "https://vandoren-ai-api.onrender.com/melding?machine_id=lijn-1-casepacker" \
  -H "Content-Type: application/json" --data-binary @melding.json
```

`machine_id` is optioneel (standaard `lijn-1-casepacker`; mag ook als veld `machine_id` in de JSON staan).

**Via GraphQL — de JSON als string in de variabele `melding`:**

`melding` mag een string met de JSON erin zijn (zoals de melding binnenkomt) óf een JSON-object; de server
parseert een string zelf. Declareer de variabele wel als `JSON!` (niet `String!`).

```graphql
mutation ($melding: JSON!, $machineId: ID) {
  pushMelding(melding: $melding, machineId: $machineId) { id }
}
```

Request-body (let op: `melding` is een string):

```json
{
  "query": "mutation($melding:JSON!,$machineId:ID){ pushMelding(melding:$melding, machineId:$machineId){ id } }",
  "variables": {
    "melding": "{\"melding_id\":\"89117bab\",\"code\":\"E01\",\"titel\":\"Temperatuuralarm\",\"open\":true}",
    "machineId": "lijn-1-casepacker"
  }
}
```

C#:

```csharp
using System.Net.Http.Json;

string meldingJson = await File.ReadAllTextAsync("melding.json"); // of de string die je binnenkrijgt

var payload = new
{
    query = "mutation($melding:JSON!,$machineId:ID){ pushMelding(melding:$melding, machineId:$machineId){ id } }",
    variables = new { melding = meldingJson, machineId = "lijn-1-casepacker" }
};

var http = new HttpClient { Timeout = TimeSpan.FromSeconds(90) };
var res = await http.PostAsJsonAsync("https://vandoren-ai-api.onrender.com/graphql", payload);
Console.WriteLine(await res.Content.ReadAsStringAsync()); // bevat "errors" als de JSON ongeldig is
```

Of zonder GraphQL — de string direct als body naar `/melding`:

```csharp
var res = await http.PostAsync(
    "https://vandoren-ai-api.onrender.com/melding?machine_id=lijn-1-casepacker",
    new StringContent(meldingJson, System.Text.Encoding.UTF8, "application/json"));
```

Python:

```python
import requests
melding_json = open("melding.json", encoding="utf-8").read()  # string
requests.post("https://vandoren-ai-api.onrender.com/graphql", json={
    "query": "mutation($m:JSON!){ pushMelding(melding:$m){ id } }",
    "variables": {"m": melding_json},
})
```

`/melding` accepteert de body als JSON-object, als JSON-string (`"{\"melding_id\":...}"`) of als platte tekst;
ongeldige JSON geeft HTTP 400 met de reden.

## Losse tekstmelding naar de UI sturen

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

- `machineId` (optioneel, standaard `lijn-1-casepacker`): `lijn-1-casepacker` (Product voorbereiding), `menger-3`, `koeltunnel-1`.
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
