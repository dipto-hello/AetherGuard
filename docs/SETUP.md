# Local setup

Install Python 3.12, Node.js 24 with npm, and Git. Run the following from the repository root in PowerShell.

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Set `AETHERGUARD_OPERATOR_TOKEN` in `backend/.env` to a strong, unique local value. Configure Gemini or Ollama if you want live ticket processing. The instructions below explicitly load the environment file through Uvicorn.

```powershell
.\.venv\Scripts\python.exe -c "from dotenv import load_dotenv; from app.sandbox.db import init_db; load_dotenv('.env'); init_db().close()"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

In a separate terminal, start the console from the repository root.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173` and enter the operator token. Vite proxies `/api` to `127.0.0.1:8000`. FastAPI exposes `/api/health` and Swagger UI at `/docs`. Use a separate development database for experiments. The sandbox reset changes synthetic state.

## Configuration

| Setting | Behavior |
| --- | --- |
| `AETHERGUARD_OPERATOR_TOKEN` | Admin password. Required for protected HTTP routes. Requests fail closed if unset. |
| `AETHERGUARD_USER_TOKEN` | Optional user-panel password. It can only request refunds: find one order by its number and order code, read rules, process a ticket for that order, and look up an action. It cannot list orders or create a task scope. Every other route returns 403. |
| `AETHERGUARD_PUBLIC_REFUNDS` | Optional. When exactly `true`, requests with no password get the user role, so shoppers reach the refund form directly and only staff sign in. A wrong password is still refused. Off by default. |
| `AETHERGUARD_LLM_PROVIDER` | Selects `gemini` (default) or `ollama` for both claim review and refund proposals. |
| `GEMINI_API_KEY` | Required when using Gemini for live ticket processing. |
| `OLLAMA_BASE_URL` | Trusted Ollama HTTP endpoint. Defaults to `http://127.0.0.1:11434`. |
| `OLLAMA_MODEL` | Locally installed Ollama model. Defaults to `qwen2.5vl:3b`. Use a vision model for customer claims with photos. |
| `AETHERGUARD_DB_PATH` | Optional SQLite path. Defaults to `backend/data/sandbox.db`. An absolute path outside the clone is suitable for persistent local state. |
| `AETHERGUARD_RATE_LIMIT_PER_MINUTE` | Ticket-processing request limit. Default 20 per process per client key. |
| `AETHERGUARD_TRUSTED_PROXIES` | Comma-separated addresses whose forwarded IP header may be used. Set for the actual proxy topology. |
| `FRONTEND_DIST_PATH` | Optional static frontend directory override. |
| `DEMO_SHOP_PATH` | Optional demo shop directory, served at `/shop/`. Defaults to `demoWeb/`; the container uses `/demoWeb`. |
| `AETHERGUARD_AUTHENTICATED_OPERATOR` | Trusted principal injected by the launcher of a stdio MCP session. It must match the persisted scope owner. |

Use Uvicorn flags to choose the bind address and port. With `npm run build` completed, FastAPI can serve `frontend/dist` at startup. The checked-in Dockerfile builds the frontend and runs FastAPI as a non-root user. Initialize the database and configure persistent storage before using a container beyond a disposable smoke test. The container path is `/data/sandbox.db`.

### Use a local Ollama model

Start Ollama, then download a vision model, for example with `ollama pull qwen2.5vl:3b`. Set the provider in `backend/.env` and restart Uvicorn.

```dotenv
AETHERGUARD_LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5vl:3b
```

The backend sends ticket text and evidence photos to the configured Ollama endpoint and requests structured JSON. Use a trusted endpoint running an installed local model to keep ticket data on your machine. Include a single explicit taka amount in Ollama tickets, such as `৳500` or `৫০০ টাকা`, so the backend can verify the proposal's amount. A text-only model cannot verify a photo. A missing or failed proposal blocks the ticket, while an unavailable or unsure judge requires human approval for an otherwise eligible proposal. Set `AETHERGUARD_LLM_PROVIDER=gemini` and provide a Gemini API key to switch back. [Ollama vision](https://docs.ollama.com/capabilities/vision) · [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

To start a local stdio MCP session, configure a trusted launcher to invoke `python -m app.mcp_entrypoint` from `backend/` with the Python environment, absolute database path, and trusted principal in its process environment. This path initializes the database itself. See [Architecture](ARCHITECTURE.md).

## Verification

From `frontend/`, run `npm test`, `npm run lint`, and `npm run build`. Build before the backend suite because it checks static serving from `frontend/dist`. From `backend/`, run `python -m pytest -q` and `python -m tests.approval_check` with the virtual environment interpreter. From the repository root, run `node --test demoWeb/test/*.test.mjs` for the demo shop. The automated tests exercise local or mocked behavior without a live Gemini key.
