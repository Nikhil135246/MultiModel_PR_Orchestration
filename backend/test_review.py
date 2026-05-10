"""
test_review.py - Local smoke test for the LLM orchestration layer.

Runs a fake PR review directly through the orchestration stack,
bypassing GitHub webhooks entirely.  No real PR needed.

Usage:
    cd backend
    .\\mm_agent_py311\\Scripts\\Activate.ps1
    python test_review.py
"""

import asyncio
import sys
import time

# Force UTF-8 output so emoji in reviews don't crash on Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── Demo Data ────────────────────────────────────────────────────

DEMO_REPO   = "demo-org/demo-repo"
DEMO_TITLE  = "Add async user authentication with JWT"
DEMO_DESC   = "Replaces the old session-based auth with JWT tokens. Adds refresh token support."

DEMO_DIFF = """
diff --git a/auth/login.py b/auth/login.py
index a1b2c3d..e4f5g6h 100644
--- a/auth/login.py
+++ b/auth/login.py
@@ -1,20 +1,55 @@
-import hashlib
-from flask import session
+import jwt
+import hashlib
+import datetime
+from flask import request, jsonify
+from functools import wraps

-def login(username, password):
-    user = db.find_user(username)
-    if user and user.password == password:
-        session['user_id'] = user.id
-        return True
-    return False

-def logout():
-    session.clear()
+SECRET_KEY = "hardcoded-secret-key-123"  # TODO: move to env
+ALGORITHM  = "HS256"

+def create_token(user_id: int) -> str:
+    payload = {
+        "user_id": user_id,
+        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=1),
+    }
+    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

+def verify_token(token: str) -> dict:
+    try:
+        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
+    except jwt.ExpiredSignatureError:
+        return None
+    except jwt.InvalidTokenError:
+        return None

+def require_auth(f):
+    @wraps(f)
+    def decorated(*args, **kwargs):
+        token = request.headers.get("Authorization", "").replace("Bearer ", "")
+        payload = verify_token(token)
+        if not payload:
+            return jsonify({"error": "Unauthorized"}), 401
+        return f(*args, **kwargs)
+    return decorated

+def login(username: str, password: str):
+    user = db.find_user(username)
+    hashed = hashlib.sha256(password.encode()).hexdigest()
+    if user and user.password == hashed:
+        token = create_token(user.id)
+        return {"token": token}
+    return None

diff --git a/auth/models.py b/auth/models.py
index 111aaaa..222bbbb 100644
--- a/auth/models.py
+++ b/auth/models.py
@@ -5,6 +5,10 @@ class User(Base):
     __tablename__ = "users"
     id       = Column(Integer, primary_key=True)
     username = Column(String(80), unique=True, nullable=False)
-    password = Column(String(120), nullable=False)
+    password = Column(String(256), nullable=False)
+    is_active = Column(Boolean, default=True)
+    last_login = Column(DateTime, nullable=True)

+    def __repr__(self):
+        return f"<User {self.username}>"
""".strip()

# ── Main ─────────────────────────────────────────────────────────

async def main():
    print()
    print("=" * 60)
    print("  LLM Orchestration Smoke Test")
    print("=" * 60)
    print(f"  Repo  : {DEMO_REPO}")
    print(f"  PR    : {DEMO_TITLE}")
    print(f"  Diff  : {len(DEMO_DIFF)} chars")
    print("=" * 60)
    print()

    # Initialise providers from .env
    from pr_reviewer.llm import setup_from_config, review_with_llm, get_health

    print("[1/3] Setting up providers from .env ...")
    setup_from_config()

    health = get_health()
    providers = health.get("providers", [])
    print(f"      Providers registered: {providers}")
    print()

    if not health.get("ready"):
        print("[ERROR] No providers configured. Check your .env keys.")
        return

    # Run the review
    print("[2/3] Running multi-model PR review ...")
    t0 = time.monotonic()

    review = await review_with_llm(
        diff=DEMO_DIFF,
        pr_title=DEMO_TITLE,
        pr_description=DEMO_DESC,
        repo_name=DEMO_REPO,
    )

    elapsed = time.monotonic() - t0
    print(f"      Done in {elapsed:.1f}s")
    print()

    # Print results
    print("[3/3] Results")
    print("=" * 60)

    if review:
        print(review)
        print()
        print("=" * 60)
        print(f"  Review length : {len(review)} chars")

        # Show metrics
        from pr_reviewer.llm import get_metrics
        metrics = get_metrics()
        print()
        print("  Per-provider metrics:")
        for prov, stats in metrics.get("providers", {}).items():
            print(
                f"    {prov}: "
                f"{stats['success']}/{stats['total_calls']} success, "
                f"{stats['total_tokens']} tokens, "
                f"avg {stats['avg_latency_ms']}ms"
            )
    else:
        print("  [FAIL] No review generated — all providers failed.")
        print("  Check your API keys and model names in .env")

    print()


if __name__ == "__main__":
    asyncio.run(main())
