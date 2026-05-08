# PR Code Reviewer - Multi-Model AI

A webhook-based GitHub PR code reviewer using FastAPI, LiteLLM, and GitHub Models API.

## Project Structure

```
MultiModel_Agent_Orchestration/
├── backend/                      # Python FastAPI application
│   ├── main.py
│   ├── pr_reviewer/             # Core package
│   │   ├── config.py            # Configuration & env vars
│   │   ├── github.py            # GitHub API integration
│   │   ├── llm.py               # LLM calls (review generation)
│   │   ├── pipeline.py          # Review orchestration
│   │   └── webhook.py           # FastAPI endpoints
│   ├── requirements.txt
│   ├── .env / .env.example      # Credentials & config
│   ├── mm_agent_py311/          # Virtual environment
│   ├── Dockerfile / docker-compose.yml
│   ├── SETUP.md
│   ├── QUICKSTART.md
│   └── run_dev.ps1              # (deprecated, use root run_dev.ps1)
│
├── frontend/                     # Web UI (coming soon)
│   └── README.md
│
├── run_dev.ps1                   # Start both backend terminals
├── .gitignore
└── README.md
```

## Quick Start

### 1. Setup Backend

```powershell
cd backend
python -m venv mm_agent_py311
.\mm_agent_py311\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your tokens
```

### 2. Run Development Environment

From project root:
```powershell
.\run_dev.ps1
```

This opens 2 terminals:
- **Terminal 1**: FastAPI app on `http://0.0.0.0:8000`
- **Terminal 2**: ngrok tunnel to expose your local server

### 3. Setup GitHub Webhook

Copy the ngrok URL and add it to GitHub:
- Repo Settings → Webhooks → Add webhook
- Payload URL: `https://xxxx.ngrok.io/webhook`
- Secret: Your `GITHUB_WEBHOOK_SECRET` from `.env`
- Events: Pull requests

### 4. Test

Create a PR. Watch Terminal 1 for the review output.

## Environment Variables

See `backend/.env.example` for all required vars:
- `GITHUB_TOKEN` - GitHub PAT with `repo` scope
- `GITHUB_WEBHOOK_SECRET` - Webhook signature secret
- `GITHUB_MODEL` - LLM model (default: `gpt-4o-mini`)
- `LANGSMITH_TRACING` - Enable LangSmith tracing

## Architecture

**Backend** (Python/FastAPI):
- Receives GitHub webhooks
- Verifies signatures
- Fetches PR diff & metadata
- Sends to LLM for review
- Posts comments to GitHub

**Frontend** (Coming Soon):
- Web UI for review history
- Configuration dashboard
- Analytics & insights

## Docs

- [Backend Setup](backend/SETUP.md)
- [Quick Start](backend/QUICKSTART.md)
- [Frontend Roadmap](frontend/README.md)

## Next Steps

- Post PR comments to GitHub automatically
- Add review caching
- Build web frontend
- Multi-model comparison
