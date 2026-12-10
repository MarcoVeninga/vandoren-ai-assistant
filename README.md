# Vandoren AI Storingsanalyse — TypeScript React + Python FastAPI & Strawberry

- `backend/` — **Python (FastAPI + Strawberry GraphQL + SQLite)**.
- `frontend/` — **TypeScript + React + Vite + Apollo Client** in VANDOREN-huisstijl.

## Live

- **Frontend (GitHub Pages):** https://marcoveninga.github.io/vandoren-ai-assistant/
- **GraphQL API (Render):** https://vandoren-ai-api.onrender.com/graphql

## Push naar UI:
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
