# Backend - PR Code Reviewer

This folder contains the Python FastAPI application for code review via GitHub webhooks.

## Quick Start

```powershell
cd backend
.\run_dev.ps1
```

Or from root:
```powershell
.\run_dev.ps1
```

## Structure

- `main.py` - Application entrypoint
- `pr_reviewer/` - Core package (config, github, llm, pipeline, webhook modules)
- `requirements.txt` - Python dependencies
- `.env` / `.env.example` - Environment configuration
- `mm_agent_py311/` - Virtual environment
- `Dockerfile` / `docker-compose.yml` - Container setup
- `run_dev.ps1` - Local development launcher

See parent README for full project structure.
