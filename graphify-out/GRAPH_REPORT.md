# Graph Report - /mnt/d/Projects/MultiModel_Agent_Orchestration  (2026-05-09)

## Corpus Check
- 38 files · ~12,838 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 323 nodes · 417 edges · 34 communities (18 shown, 16 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 28 edges (avg confidence: 0.74)
- Token cost: 62,644 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_LLM Providers|LLM Providers]]
- [[_COMMUNITY_LLM Orchestrator|LLM Orchestrator]]
- [[_COMMUNITY_PR Reviewer Core|PR Reviewer Core]]
- [[_COMMUNITY_Concurrency Limiter|Concurrency Limiter]]
- [[_COMMUNITY_LLM Router|LLM Router]]
- [[_COMMUNITY_Retry Policy|Retry Policy]]
- [[_COMMUNITY_Cross-Module Bridge|Cross-Module Bridge]]
- [[_COMMUNITY_Concurrency Safety|Concurrency Safety]]
- [[_COMMUNITY_Response Cache|Response Cache]]
- [[_COMMUNITY_Retry & Provider Init|Retry & Provider Init]]
- [[_COMMUNITY_LLM Aggregator|LLM Aggregator]]
- [[_COMMUNITY_Diff Chunker|Diff Chunker]]
- [[_COMMUNITY_Prompt Templates|Prompt Templates]]
- [[_COMMUNITY_Metrics Tracker|Metrics Tracker]]
- [[_COMMUNITY_Config Parser|Config Parser]]
- [[_COMMUNITY_LLM Legacy|LLM Legacy]]
- [[_COMMUNITY_Main Entry|Main Entry]]
- [[_COMMUNITY_Community 19|Community 19]]
- [[_COMMUNITY_Community 20|Community 20]]
- [[_COMMUNITY_Community 21|Community 21]]
- [[_COMMUNITY_Community 22|Community 22]]
- [[_COMMUNITY_Community 23|Community 23]]
- [[_COMMUNITY_Community 24|Community 24]]
- [[_COMMUNITY_Community 25|Community 25]]
- [[_COMMUNITY_Community 26|Community 26]]
- [[_COMMUNITY_Community 29|Community 29]]
- [[_COMMUNITY_Community 30|Community 30]]
- [[_COMMUNITY_Community 31|Community 31]]
- [[_COMMUNITY_Community 32|Community 32]]
- [[_COMMUNITY_Community 33|Community 33]]

## God Nodes (most connected - your core abstractions)
1. `GitHubProvider` - 13 edges
2. `NvidiaProvider` - 13 edges
3. `run_parallel` - 12 edges
4. `review_with_llm()` - 10 edges
5. `LLMResponse` - 10 edges
6. `CircuitBreaker` - 10 edges
7. `llm/__init__.py` - 10 edges
8. `_call_safe()` - 9 edges
9. `get_health()` - 9 edges
10. `run_parallel()` - 8 edges

## Surprising Connections (you probably didn't know these)
- `run_pr_review()` --calls--> `review_with_llm()`  [INFERRED]
  backend/pr_reviewer/pipeline.py → backend/pr_reviewer/llm/__init__.py
- `main()` --calls--> `review_with_llm()`  [INFERRED]
  backend/test_review.py → backend/pr_reviewer/llm/__init__.py
- `ResponseCache` --uses--> `LLMResponse`  [INFERRED]
  backend/pr_reviewer/llm/cache/response_cache.py → backend/pr_reviewer/llm/providers/base.py
- `_ProviderStats` --uses--> `LLMResponse`  [INFERRED]
  backend/pr_reviewer/llm/metrics/tracker.py → backend/pr_reviewer/llm/providers/base.py
- `MetricsTracker` --uses--> `LLMResponse`  [INFERRED]
  backend/pr_reviewer/llm/metrics/tracker.py → backend/pr_reviewer/llm/providers/base.py

## Hyperedges (group relationships)
- **LLM Provider Hierarchy** — init_providers, init_github_provider, init_nvidia_nim_provider, init_base [EXTRACTED 1.00]
- **Circuit Breaker State Machine** — policy_circuit_state, policy_circuit_breaker, policy_circuit_open_error [EXTRACTED 1.00]
- **Retry Integration Pattern** — policy_with_retry, policy_circuit_breaker, policy_circuit_open_error [EXTRACTED 1.00]
- **LLM orchestration core layer** — orchestrator, model_selector, router, aggregator, chunker [EXTRACTED 1.00]
- **Concurrency safety stack** — provider_limiter, rate_limiter, concurrency_limiter, cooldown_tracker, with_watchdog, circuit_breaker [EXTRACTED 1.00]
- **LLM provider plugins** — base_provider, github_provider, nvidia_provider [EXTRACTED 1.00]

## Communities (34 total, 16 thin omitted)

### Community 0 - "LLM Providers"
Cohesion: 0.06
Nodes (22): ABC, BaseProvider, Metrics tracking — token usage, latency, cost., _ProviderStats, Metrics tracker — records per-call and aggregate statistics.  Keeps everything i, BaseProvider, from_error(), LLMRequest (+14 more)

### Community 1 - "LLM Orchestrator"
Cohesion: 0.1
Nodes (27): main(), test_review.py - Local smoke test for the LLM orchestration layer.  Runs a fake, get_timeout(), Per-model timeout registry.  Models are classified into three tiers based on the, Return the watchdog timeout in seconds for *model*.      Lookup order:       1., get_health(), llm/ — Multi-provider LLM orchestration layer.  Public API ----------   review_w, Return full health status for the /health endpoint. (+19 more)

### Community 2 - "PR Reviewer Core"
Cohesion: 0.06
Nodes (26): fetch_pr_diff(), get_pr_metadata(), post_pr_comment(), Verify webhook came from GitHub., Fetch the diff/patch for a PR from GitHub API., Fetch PR title, description, files changed., Post a review comment to the PR conversation (issue comment)., verify_github_signature() (+18 more)

### Community 3 - "Concurrency Limiter"
Cohesion: 0.07
Nodes (13): Concurrency control primitives — rate limiters, semaphores, watchdogs, timeouts., ConcurrencyLimiter, CooldownTracker, ProviderLimiter, RateLimiter, Rate limiting, concurrency control, and per-provider cooldown.  Classes -------, Combined limiter: RPM rate limit + concurrency semaphore.      Usage:         as, Sliding-window rate limiter (requests per *window_seconds*).      Blocks callers (+5 more)

### Community 4 - "LLM Router"
Cohesion: 0.11
Nodes (16): Enum, Async multi-model PR review.      Now complexity-aware:       - Analyses title +, _review_multi_chunk(), review_with_llm(), analyze_pr_complexity(), ExecutionStrategy, get_first_n(), get_strategy() (+8 more)

### Community 5 - "Retry Policy"
Cohesion: 0.15
Nodes (10): Exception, Retry and circuit-breaker primitives., CircuitBreaker, CircuitOpenError, Circuit breaker with DEGRADED state and rolling health window.  States ------ CL, Raised when a request is rejected because the circuit is OPEN., Retry an async callable with exponential backoff.      Backoff: 2s, 4s, 8s … cap, Per-provider circuit breaker with rolling error-rate window.      Parameters (+2 more)

### Community 6 - "Cross-Module Bridge"
Cohesion: 0.11
Nodes (13): analyze_pr_complexity, chunk_diff, Diff chunking for parallel processing, ExecutionStrategy, llm/__init__.py, ModelSelector, Multi-model PR review orchestration, PRComplexity (+5 more)

### Community 7 - "Concurrency Safety"
Cohesion: 0.16
Nodes (19): BaseProvider, CircuitBreaker, Circuit breaker pattern with DEGRADED state, ConcurrencyLimiter, CooldownTracker, FIRST_N execution strategy, get_timeout, GitHubProvider (+11 more)

### Community 8 - "Response Cache"
Cohesion: 0.2
Nodes (5): Response caching layer., _make_key(), In-memory response cache with TTL.  Caches exact prompt+model combinations to av, Thread-safe in-memory LRU-ish cache with TTL expiration.      Keys are hashed fr, ResponseCache

### Community 9 - "Retry & Provider Init"
Cohesion: 0.23
Nodes (12): BaseProvider LLMRequest LLMResponse, GitHubProvider, NvidiaProvider, BaseProvider LLMRequest LLMResponse, GitHubProvider, NvidiaProvider, Providers Package, Retry Package (+4 more)

### Community 10 - "LLM Aggregator"
Cohesion: 0.24
Nodes (10): aggregate_responses(), _attributed_merge(), _consensus_merge(), Response aggregator — merges, ranks, and fuses multi-model responses.  Strategie, Extract verdict consensus and merge unique issues.      If ≥50% of models agree, Reduce a list of LLMResponses into a single output string.      Only successful,, Concatenate responses with clear model/provider attribution., Heuristic quality scoring.      Factors (all normalised 0-1, higher is better): (+2 more)

### Community 11 - "Diff Chunker"
Cohesion: 0.27
Nodes (9): chunk_diff(), _hard_split(), _pack_sections(), Diff chunker — intelligently splits large diffs for parallel processing.  Splitt, Character-level split with overlap — last resort., Split a unified diff into chunks, each ≤ max_chars.      Returns a list of 1+ ch, Split text on a regex pattern, preserving the matched prefix in each section., Greedily pack adjacent sections into chunks ≤ max_chars. (+1 more)

### Community 12 - "Prompt Templates"
Cohesion: 0.2
Nodes (4): Prompt templates — structured prompt builders for different task types., PromptBuilder, Prompt templates for different task types.  Each builder returns a list[dict] in, Factory for structured message lists.

### Community 13 - "Metrics Tracker"
Cohesion: 0.25
Nodes (4): MetricsTracker, Thread-safe in-memory metrics collector., Record a single LLM response., Return a serialisable summary of all provider stats.

## Knowledge Gaps
- **104 isolated node(s):** `Application entrypoint: start the FastAPI app from pr_reviewer.webhook.  This fi`, `Verify webhook came from GitHub.`, `Fetch the diff/patch for a PR from GitHub API.`, `Fetch PR title, description, files changed.`, `Post a review comment to the PR conversation (issue comment).` (+99 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **16 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `review_with_llm()` connect `LLM Router` to `LLM Aggregator`, `LLM Orchestrator`, `PR Reviewer Core`, `Diff Chunker`?**
  _High betweenness centrality (0.138) - this node is a cross-community bridge._
- **Why does `run_pr_review()` connect `PR Reviewer Core` to `LLM Router`?**
  _High betweenness centrality (0.121) - this node is a cross-community bridge._
- **Why does `initialize()` connect `LLM Orchestrator` to `LLM Providers`, `Concurrency Limiter`, `Retry Policy`?**
  _High betweenness centrality (0.057) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `GitHubProvider` (e.g. with `LLMRequest` and `LLMResponse`) actually correct?**
  _`GitHubProvider` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Are the 3 inferred relationships involving `NvidiaProvider` (e.g. with `LLMRequest` and `LLMResponse`) actually correct?**
  _`NvidiaProvider` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Are the 2 inferred relationships involving `run_parallel` (e.g. with `Per-model watchdog timeout` and `FIRST_N execution strategy`) actually correct?**
  _`run_parallel` has 2 INFERRED edges - model-reasoned connections that need verification._
- **Are the 2 inferred relationships involving `review_with_llm()` (e.g. with `run_pr_review()` and `main()`) actually correct?**
  _`review_with_llm()` has 2 INFERRED edges - model-reasoned connections that need verification._