# PR Code Reviewer MVP - Setup & Run Guide

## What You're Building
A webhook-based GitHub PR code reviewer that:
1. Receives GitHub PR webhooks
2. Fetches the PR diff
3. Sends to GPT-4 mini for review
4. Prints the structured review to terminal (MVP only prints, doesn't post yet)

## Prerequisites
- Python 3.9+
- GitHub account with repo access
- OpenAI API key (or GitHub Models API token)
- ngrok (for local testing with real GitHub webhooks)

## Step 1: Get Your Tokens

### GitHub Token
1. Go to https://github.com/settings/tokens
2. Click "Generate new token (classic)"
3. Select scopes: `repo` (full control)
4. Copy the token, save it somewhere safe

### OpenAI API Key
1. Go to https://platform.openai.com/api/keys
2. Create new secret key
3. Copy and save it

### GitHub Webhook Secret
Come up with ANY random string:
```
your_webhook_secret_xyz_12345
```

## Step 2: Clone & Setup

```bash
# Clone this repo
git clone <your-repo>
cd pr-reviewer-mvp

# Create virtual environment
python -m venv mm_agent_py311
# Windows PowerShell:
.\mm_agent_py311\Scripts\Activate.ps1
# macOS/Linux:
# source mm_agent_py311/bin/activate

# Install dependencies
pip install -r requirements.txt

# Create .env file
cp .env.example .env
```

## Step 3: Fill .env

Edit `.env` with your actual tokens:

```env
GITHUB_TOKEN=ghp_your_actual_token_here
GITHUB_WEBHOOK_SECRET=your_webhook_secret_here
OPENAI_API_KEY=sk_your_actual_key_here
```

## Step 4: Run Locally

```bash
python main.py
```

You should see:
```
============================================================
🚀 PR Code Reviewer MVP
============================================================
GITHUB_TOKEN: ✅ Set
OPENAI_API_KEY: ✅ Set
GITHUB_WEBHOOK_SECRET: ✅ Set
============================================================

Starting FastAPI on http://0.0.0.0:8000
Webhook endpoint: POST /webhook
Health check: GET /health
============================================================
```

## Step 5: Expose to GitHub (ngrok)

In a NEW terminal:

```bash
ngrok http 8000
```

You'll see:
```
Session Status                online
Session Expires               1 hour, 59 minutes
Version                       3.3.5
Region                        us-west (...)
Forwarding                    https://xxxx-xx-xxx-xxx.ngrok.io -> http://localhost:8000
```

Copy the `https://xxxx-xx-xxx-xxx.ngrok.io` URL.

## Step 6: Setup GitHub Webhook

1. Go to your GitHub repo
2. Settings → Webhooks → Add webhook
3. Fill in:
   - **Payload URL**: `https://xxxx-xx-xxx-xxx.ngrok.io/webhook`
   - **Content type**: `application/json`
   - **Secret**: `your_webhook_secret_here` (must match .env)
   - **Events**: Select "Pull requests"
   - ✅ Active
4. Click "Add webhook"

## Step 7: Test It!

1. Create a PR in your repo (even a small one)
2. Watch the terminal where `python main.py` is running
3. You should see:

```
============================================================
[PR DETECTED] username/repo#1
[TITLE] Add feature X
============================================================

[METADATA] Files: 3, +45/-12
[FETCHING DIFF] username/repo#1
[SENDING TO GPT]
[REVIEW GENERATED]

# PR Review: Add feature X

## Summary
This PR adds feature X with solid implementation...

## Critical Issues
None.

## Major Issues
- Consider adding error handling for edge case Y

## Minor Issues
- Variable naming could be clearer

## Suggested Fixes
```python
# Instead of:
result = do_thing()

# Better:
validated_result = validate_and_process(input)
```

## Final Verdict
APPROVE

============================================================
```

## Troubleshooting

### "Invalid GitHub signature"
- Make sure `GITHUB_WEBHOOK_SECRET` in .env matches webhook secret in GitHub settings

### "No response from GPT"
- Check `OPENAI_API_KEY` is correct
- Check you have API credits

### "Could not fetch diff"
- Check `GITHUB_TOKEN` is correct
- Token needs `repo` scope

### ngrok disconnects
- ngrok free tier times out after 2 hours
- Just run `ngrok http 8000` again and update webhook URL in GitHub

## Next Steps (Post-MVP)

Once this works:
1. Add GitHub comment posting
2. Add retry logic
3. Add persistent storage (which PRs reviewed)
4. Add filtering (skip test files, etc.)
5. Modularize code into services/

## Architecture (Keep It Simple)

```
main.py
├── Config (tokens, secrets)
├── GitHub signature verification
├── PR diff fetching
├── GPT review generation
└── FastAPI webhook handler
```

That's it. Everything in one file.

## Running in Production

For actual deployment:
1. Use a proper reverse proxy (nginx)
2. Set environment variables properly (don't use .env)
3. Use a process manager (systemd, supervisord)
4. Add monitoring/logging
5. But first: get MVP working locally!

---

Good luck! 🚀
