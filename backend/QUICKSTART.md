# QUICK START (Copy & Paste)

## 1. Get Tokens

GitHub Token:
https://github.com/settings/tokens → Generate new token (classic) → `repo` scope

OpenAI API Key:
https://platform.openai.com/api/keys → Create new secret key

ngrok:
https://dashboard.ngrok.com/signup → create a free account
https://dashboard.ngrok.com/get-started/your-authtoken → copy your authtoken

Webhook Secret: (any random string)
```
my_webhook_secret_123
```

## 2. Clone & Setup

```bash
python -m venv mm_agent_py311
# Windows PowerShell:
.\mm_agent_py311\Scripts\Activate.ps1
# macOS/Linux:
# source mm_agent_py311/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## 3. Edit .env

```
GITHUB_TOKEN=ghp_xxxxx
GITHUB_WEBHOOK_SECRET=my_webhook_secret_123
OPENAI_API_KEY=sk-xxxxx
```

## 4. Run

Terminal 1:
```bash
python main.py
```

Terminal 2:
```bash
ngrok http 8000
```

If this says auth failed, run:
```bash
ngrok config add-authtoken YOUR_AUTHTOKEN_HERE
```

If `ngrok` is not in PATH yet, use the installed binary:
```powershell
& "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe" http 8000
```

Copy ngrok URL (https://xxxx-xxxx-xxxx.ngrok.io)

## 5. GitHub Setup

Repo Settings → Webhooks → Add webhook
- Payload URL: https://xxxx-xxxx-xxxx.ngrok.io/webhook
- Secret: my_webhook_secret_123
- Events: Pull requests
- Active: ✅

## 6. Test

Create a PR. Watch terminal 1. Done! 🎉

---

## Docker (Alternative)

```bash
docker-compose up
# In another terminal:
ngrok http 8000
```

---

## What Happens When You Create a PR

```
1. GitHub sends webhook to your ngrok URL
2. main.py receives it
3. Verifies signature (security)
4. Fetches PR diff from GitHub API
5. Sends to OpenAI GPT
6. Prints review to terminal
```

The review output looks like:

```
# PR Review: Your PR Title

## Summary
Your changes do...

## Critical Issues
None.

## Major Issues
- Issue A

## Minor Issues
- Issue B

## Suggested Fixes
...

## Final Verdict
APPROVE
```

---

## Common Issues

| Problem | Fix |
|---------|-----|
| "Invalid signature" | Check GITHUB_WEBHOOK_SECRET matches GitHub settings |
| "No GPT response" | Check OPENAI_API_KEY is valid, has credits |
| "Fetch diff fails" | Check GITHUB_TOKEN has `repo` scope |
| ngrok URL changes | Update webhook URL in GitHub settings |

---

## Next: Post Comments to GitHub

Once terminal output works, edit main.py near the bottom:

```python
# Replace the print section with:
post_comment_to_github(repo_full_name, pr_number, review)
```

We'll add that function when you ask! 🚀
