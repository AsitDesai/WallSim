# MiroFish Incremental Pipeline — Implementation Plan

## Overview

A two-tier wrapper system built on top of MiroFish that:
- **Tier 1** builds a persistent simulation world from foundational documents (runs once / monthly)
- **Tier 2** ingests daily news, simulates the delta, and produces investment signal reports by 8:30 AM

MiroFish core code is **not refactored** — the pipeline calls its services as a library.

---

## Repository Layout (after implementation)

```
MiroFish/
├── backend/                          ← MiroFish (mostly untouched)
│   └── app/
│       └── services/
│           └── graph_builder.py      ← ONE addition: ingest_into_existing_graph()
│
├── pipeline/                         ← NEW: everything lives here
│   ├── README.md
│   ├── requirements.txt
│   ├── config.py                     ← pipeline-level env/config
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── state_manager.py          ← read/write pipeline_state.json
│   │   ├── file_tracker.py           ← hash-based new-file detection
│   │   ├── entity_diff.py            ← Zep entity snapshot + diff
│   │   └── logger.py                 ← pipeline-specific logging
│   │
│   ├── steps/
│   │   ├── __init__.py
│   │   ├── ingest.py                 ← add new docs to existing Zep graph
│   │   ├── profile_updater.py        ← generate/refresh agent profiles
│   │   ├── seed_generator.py         ← extract seed event from daily doc
│   │   ├── state_injector.py         ← inject prior sim history into personas
│   │   ├── sim_runner.py             ← assemble config + run OASIS simulation
│   │   ├── opinion_extractor.py      ← post-sim stance diff + audit log
│   │   └── report_builder.py         ← investment signal report generation
│   │
│   ├── tier1_bootstrap.py            ← one-time master world build (CLI)
│   ├── tier2_daily.py                ← daily pipeline orchestrator (CLI)
│   └── scheduler.py                  ← APScheduler: runs tier2 at 2 AM daily
│
├── data/                             ← NEW: watch folder
│   ├── foundational/                 ← Tier 1 documents (load once)
│   │   ├── principles/
│   │   ├── historical_events/
│   │   └── guidelines/
│   └── daily/                        ← Tier 2 documents (drop daily digest here)
│
├── pipeline_data/                    ← NEW: all pipeline runtime state
│   ├── pipeline_state.json           ← master state file
│   ├── master_profiles.json          ← all agent profiles with current stances
│   ├── opinion_shifts.jsonl          ← audit log of all stance changes
│   ├── profile_snapshots/            ← daily profile backups before each run
│   │   └── 2026-05-08_profiles.json
│   └── simulations/                  ← per-day simulation output
│       └── 2026-05-08/
│           ├── seed_event.json
│           ├── simulation_config.json
│           ├── twitter/
│           │   └── actions.jsonl
│           ├── reddit/
│           │   └── actions.jsonl
│           ├── pre_run_profiles.json  ← profiles before this run (for diff)
│           └── report.md
```

---

## Data Schemas

### `pipeline_state.json`

```json
{
  "version": "1.0",
  "graph_id": "mirofish_abc123",
  "tier1_completed_at": "2026-05-01T03:00:00",
  "tier1_entity_count": 142,
  "last_daily_run": "2026-05-08T02:00:00",
  "last_daily_run_status": "completed",
  "processed_files": {
    "sha256_of_file_a": {
      "filename": "principles.pdf",
      "processed_at": "2026-05-01T02:00:00",
      "tier": 1
    },
    "sha256_of_file_b": {
      "filename": "2026-05-08_news.md",
      "processed_at": "2026-05-08T02:15:00",
      "tier": 2
    }
  },
  "known_entity_uuids": ["uuid-1", "uuid-2", "..."],
  "agent_activity_configs": {
    "uuid-1": { "activity_level": 0.7, "stance": "neutral", "posts_per_hour": 1.2 }
  }
}
```

### `master_profiles.json`

Standard MiroFish OASIS Reddit JSON format, extended with pipeline fields:

```json
[
  {
    "user_id": 0,
    "username": "zhang_wei_482",
    "name": "Zhang Wei",
    "bio": "...",
    "persona": "...",
    "karma": 2400,
    "age": 34,
    "gender": "male",
    "mbti": "INTJ",
    "country": "China",
    "profession": "Equity Analyst",
    "interested_topics": ["Finance", "Tech", "Policy"],
    "source_entity_uuid": "uuid-1",
    "source_entity_type": "Expert",
    "created_at": "2026-05-01",
    "_pipeline": {
      "current_stance": {
        "tech_regulation": "bearish",
        "us_china_relations": "cautious"
      },
      "last_updated": "2026-05-07",
      "sim_history_summary": "Has consistently posted bearish takes on US chip restrictions. Engaged heavily with government-agency accounts. Shifted neutral→cautious on May 5 after export ban news."
    }
  }
]
```

### `opinion_shifts.jsonl`

One JSON object per line, append-only:

```json
{"date": "2026-05-08", "agent_id": 0, "agent_name": "Zhang Wei", "topic": "tech_regulation", "from_stance": "neutral", "to_stance": "bearish", "trigger_event": "US chip export ban announcement", "confidence": 0.85, "platform": "twitter", "reviewed": false}
```

### `seed_event.json` (per daily run)

```json
{
  "date": "2026-05-08",
  "headline": "US expands chip export restrictions to 12 more Chinese firms",
  "summary": "...",
  "entities_involved": ["NVIDIA", "Huawei", "US Commerce Department"],
  "timeline": "2026-05-07T18:00:00",
  "estimated_impact": "high",
  "impact_horizon": "short_term",
  "initial_posts": [
    {
      "poster_agent_id": 0,
      "content": "Breaking: US expands chip export restrictions...",
      "platform": "twitter"
    }
  ]
}
```

---

## Changes to MiroFish

### 1. `backend/app/services/graph_builder.py`

**Add one public method** — `ingest_into_existing_graph()`:

```python
def ingest_into_existing_graph(
    self,
    graph_id: str,
    text: str,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
    batch_size: int = 3,
    progress_callback=None
) -> List[str]:
    """
    Add new text to an existing graph without recreating it.
    Returns episode UUIDs. Waits for all episodes to be processed.
    """
    chunks = TextProcessor.split_text(text, chunk_size, chunk_overlap)
    episode_uuids = self.add_text_batches(graph_id, chunks, batch_size, progress_callback)
    ep_timeout = max(1800, min(len(episode_uuids) * 20, 86400))
    self._wait_for_episodes(episode_uuids, progress_callback, timeout=ep_timeout, graph_id=graph_id)
    return episode_uuids
```

### 2. `backend/app/services/zep_tools.py`

**Fix: conditional `reranker` param in `search_graph()`**

`reranker="cross_encoder"` is a Zep Cloud-only parameter. When using OpenZep (self-hosted), passing it causes a hard API error. `_call_with_retry` exhausts all 3 retries, the exception is caught by `search_graph`, and it silently falls back to `_local_search` — dumb keyword matching across all edges. This means `insight_forge` never does real semantic search when running against OpenZep.

Fix: only pass `reranker` when not using OpenZep:

```python
search_kwargs = dict(graph_id=graph_id, query=query, limit=limit, scope=scope)
if not Config.ZEP_API_URL:  # cross_encoder reranker is Zep Cloud only
    search_kwargs["reranker"] = "cross_encoder"

search_results = self._call_with_retry(
    func=lambda: self.client.graph.search(**search_kwargs),
    operation_name=t("console.graphSearchOp", graphId=graph_id)
)
```

**Why not install a local cross-encoder:** on CPU, `cross-encoder/ms-marco-MiniLM-L-6-v2` takes ~10–15ms per `(query, candidate)` pair. With `limit=15` per sub-query and 6 calls inside `insight_forge`, that adds ~1–2s of CPU reranking latency per report section. OpenZep's native vector search without reranking is already semantic and accurate enough at these result counts. Revisit if the stack moves to a GPU machine.

**No change needed in `report_agent.py`:** there is no programmatic fallback from `insight_forge` to `panorama_search` in the report agent. Both are tools offered equally to the LLM. The LLM was legitimately calling both — it's just that both were returning keyword-matched data because `search_graph` was broken. Fixing `search_graph` in `zep_tools.py` is the only required change.

### 3. `backend/app/services/report_agent.py`

**Add an investment signal prompt mode** — a new method or an optional `mode="investment"` parameter that instructs the report agent to structure output around:
- Short-term signals (1–7 days)
- Long-term signals (1–6 months)
- Specific entities and assets
- Confidence levels
- Buying/selling indicators

---

## New Pipeline Files — Detailed Spec

### `pipeline/core/state_manager.py`

Responsibilities:
- Load/save `pipeline_state.json`
- Track processed file hashes
- Track known entity UUIDs
- Record last run status and timestamps
- Expose: `is_file_processed(hash)`, `mark_file_processed(hash, filename, tier)`, `get_graph_id()`, `set_graph_id(id)`, `update_known_entities(uuids)`, `get_new_entity_uuids(current_uuids)`

### `pipeline/core/file_tracker.py`

Responsibilities:
- Scan a folder for files matching allowed extensions
- Compute SHA-256 hash of each file
- Return list of files not yet in `pipeline_state.json`
- Supports: `data/daily/` for Tier 2, `data/foundational/` for Tier 1

### `pipeline/core/entity_diff.py`

Responsibilities:
- Wrap `ZepEntityReader` to return the current set of entity UUIDs from a graph
- Compare two UUID sets: return new UUIDs and a list of UUIDs whose summaries changed
- Used by Tier 2 to detect what Zep added after ingesting the new daily document

### `pipeline/steps/ingest.py`

Responsibilities:
- Accept a file path + existing `graph_id`
- Parse file content via MiroFish's `FileParser`
- Call `GraphBuilderService.ingest_into_existing_graph()`
- Return episode UUIDs
- Update `pipeline_state.json` to mark file as processed

### `pipeline/steps/profile_updater.py`

Responsibilities:
- Accept list of new entity UUIDs + list of enriched entity UUIDs
- For **new entities**: call `OasisProfileGenerator.generate_profile_from_entity()`, assign next available `user_id`, append to `master_profiles.json`
- For **enriched entities**: re-fetch entity context from Zep, update the `persona` and `_pipeline.sim_history_summary` fields in `master_profiles.json`
- Take a dated snapshot of `master_profiles.json` before writing

### `pipeline/steps/seed_generator.py`

Responsibilities:
- Accept today's document text
- LLM call to extract:
  - Headline and 2-sentence summary
  - Named entities involved (matched against known entities in graph where possible)
  - Estimated impact: `low / medium / high`
  - Horizon: `short_term / long_term / both`
  - Suggested `initial_posts` content for seeding the simulation
- Output: `seed_event.json` written to today's simulation folder

### `pipeline/steps/state_injector.py`

Responsibilities:
- Read the most recent simulation's `actions.jsonl` (both Twitter and Reddit)
- For each agent, collect: posts they made, posts they liked/reposted, key interactions
- LLM call per agent (batched): summarize "current stance + what this agent did in the last simulation"
- Append result to each agent's `persona` field as:
  ```
  --- Prior Context (as of {date}) ---
  {sim_history_summary}
  Today's event: {seed_event_headline}
  Stance change condition: Only shift your position if you encounter strong evidence
  from multiple credible sources or if this event directly affects your stated interests.
  ---
  ```
- Write the injected profiles to `pipeline_data/simulations/{date}/pre_run_profiles.json`

### `pipeline/steps/sim_runner.py`

Responsibilities:
- Accept: profiles path, seed event, agent activity configs from `pipeline_state.json`
- Assemble `simulation_config.json`:
  - `simulation_id`: `sim_{date}`
  - `graph_id`: from state
  - `initial_posts`: from seed event
  - `agent_configs`: from `pipeline_state.agent_activity_configs` (carried forward, updated for new agents)
  - `time_config`: tuned for speed — 20 rounds, 60 min/round (not 72 hours)
  - `platform_config`: standard values
- Spawn `run_parallel_simulation.py --config simulation_config.json` as subprocess
- Monitor `run_state.json` for completion
- Return path to completed simulation folder

**Tier 2 simulation tuning vs Tier 1:**

| Parameter | Tier 1 (Master) | Tier 2 (Daily) |
|---|---|---|
| `total_simulation_hours` | 168 (1 week) | 24 |
| `minutes_per_round` | 60 | 60 |
| Total rounds | ~168 | ~24 |
| Agents active per round | All | Prioritise affected entities |
| Expected wall-clock time | 2–4 hours | 1.5–2.5 hours |

### `pipeline/steps/opinion_extractor.py`

Responsibilities:
- Read `pre_run_profiles.json` (stances before) and post-sim `actions.jsonl` (behaviour after)
- LLM call: for each agent, did their expressed opinions in the simulation differ from their prior stance?
- For agents where a shift is detected:
  - Append to `opinion_shifts.jsonl`
  - Update `master_profiles.json` `_pipeline.current_stance` and `_pipeline.sim_history_summary`
- Flag high-confidence shifts for the report

### `pipeline/steps/report_builder.py`

Responsibilities:
- Read: seed event, opinion shifts, simulation action summary
- Call MiroFish's `ReportAgent` with `mode="investment"` prompt
- Structure output as:
  ```
  TODAY'S SIGNAL REPORT — {date}
  ─────────────────────────────
  Event: {headline}
  
  SHORT-TERM SIGNALS (1–7 days)
    [entity]: [direction] — [confidence] — [driving agents]
  
  LONG-TERM SIGNALS (1–6 months)
    [entity]: [direction] — [confidence] — [driving agents]
  
  OPINION SHIFTS
    [agent]: [from] → [to] on [topic] — [trigger]
    (flagged for review: yes/no)
  
  CARRY-FORWARD
    Unchanged agents: N
    Conflicting signals: [list]
  ```
- Write to `pipeline_data/simulations/{date}/report.md`

---

## Tier 1 Bootstrap — `pipeline/tier1_bootstrap.py`

CLI usage:
```bash
python pipeline/tier1_bootstrap.py --data-dir data/foundational --name "My Project"
```

Steps it runs:
1. Scan `data/foundational/` for all documents
2. Extract and concatenate all text
3. Call MiroFish's `OntologyGenerator` → generate ontology
4. Call `GraphBuilderService.build_graph_async()` → create graph, set ontology, ingest all text
5. Wait for graph completion
6. Call `ZepEntityReader` → read all entities
7. Call `OasisProfileGenerator.generate_profiles_from_entities()` → all profiles → write `master_profiles.json`
8. Generate simulation config (Tier 1 settings: long run, all agents)
9. Run full OASIS simulation
10. Mark all files as processed in `pipeline_state.json`
11. Write `graph_id`, entity UUIDs, agent activity configs to `pipeline_state.json`

This script is essentially MiroFish's existing pipeline scripted end-to-end as a single CLI command.

---

## Tier 2 Daily Pipeline — `pipeline/tier2_daily.py`

CLI usage:
```bash
# Manual trigger
python pipeline/tier2_daily.py --data-dir data/daily

# Or triggered automatically by scheduler at 2 AM
```

Execution order:
```
1. state_manager.load()
2. file_tracker.find_new_files(data/daily/)
3. ingest.run(new_files, graph_id)              → episodes added to Zep
4. entity_diff.run(graph_id, known_uuids)        → new_uuids, enriched_uuids
5. profile_updater.run(new_uuids, enriched_uuids)→ master_profiles.json updated
6. seed_generator.run(new_file_text)             → seed_event.json written
7. state_injector.run(master_profiles, seed)     → pre_run_profiles.json written
8. sim_runner.run(pre_run_profiles, seed_event)  → simulation completes
9. opinion_extractor.run(pre_run, post_sim)      → opinion_shifts.jsonl updated
10. report_builder.run(seed, shifts, sim_data)   → report.md written
11. state_manager.save()
```

Each step logs its start/end time. If any step fails, the pipeline logs the error, skips remaining steps, and sends an alert (print or optional webhook). The next day's run starts clean.

---

## Scheduler — `pipeline/scheduler.py`

Uses APScheduler:
```python
from apscheduler.schedulers.blocking import BlockingScheduler

scheduler = BlockingScheduler()
scheduler.add_job(run_daily_pipeline, 'cron', hour=2, minute=0)
scheduler.start()
```

Run once manually to start the daemon:
```bash
python pipeline/scheduler.py
```

On Windows, this can also be registered as a Windows Task Scheduler job pointing to `tier2_daily.py` directly if a persistent Python process is undesirable.

---

## Implementation Phases

### Phase 1 — Foundation
- [ ] `pipeline/core/state_manager.py`
- [ ] `pipeline/core/file_tracker.py`
- [ ] `pipeline/core/entity_diff.py`
- [ ] `pipeline/config.py`
- [ ] `graph_builder.py` — add `ingest_into_existing_graph()`

### Phase 2 — Tier 1 Bootstrap
- [ ] `pipeline/steps/ingest.py`
- [ ] `pipeline/steps/profile_updater.py`
- [ ] `pipeline/tier1_bootstrap.py`
- [ ] Test: run Tier 1 end-to-end on sample foundational docs

### Phase 3 — Daily Pipeline Core
- [ ] `pipeline/steps/seed_generator.py`
- [ ] `pipeline/steps/state_injector.py`
- [ ] `pipeline/steps/sim_runner.py`
- [ ] `pipeline/tier2_daily.py`
- [ ] Test: run Tier 2 manually with a sample daily doc

### Phase 4 — Post-Sim Intelligence
- [ ] `pipeline/steps/opinion_extractor.py`
- [ ] `pipeline/steps/report_builder.py`
- [ ] `report_agent.py` — add investment signal prompt mode
- [ ] Test: verify report format and opinion shift logging

### Phase 5 — Scheduler + Hardening
- [ ] `pipeline/scheduler.py`
- [ ] Error handling + retry logic in `tier2_daily.py`
- [ ] End-to-end test: full 2 AM → 8:30 AM run on real data
- [ ] Tune simulation round count to fit time budget

---

## Environment Variables (additions to `.env`)

```env
# Pipeline config
PIPELINE_DATA_DIR=./pipeline_data
PIPELINE_DAILY_DATA_DIR=./data/daily
PIPELINE_FOUNDATIONAL_DATA_DIR=./data/foundational

# Simulation tuning
TIER2_SIMULATION_HOURS=24
TIER2_ROUNDS_PER_RUN=24
TIER2_PARALLEL_PROFILE_COUNT=5

# Opinion shift config
OPINION_SHIFT_CONFIDENCE_THRESHOLD=0.7

# Report
REPORT_MODE=investment
```

---

## Key Decisions & Constraints

| Decision | Rationale |
|---|---|
| Wrapper calls MiroFish as library, no fork | Keeps MiroFish upgradeable without merge conflicts |
| Tier 2 runs 24 simulation rounds not 168 | Time budget: must finish by 8:30 AM |
| Opinion history injected via persona text | OASIS has no native agent memory persistence |
| `opinion_shifts.jsonl` is append-only | Audit trail — never overwrite, only append |
| Profiles snapshot before each run | Enables before/after diff and rollback |
| Tier 1 re-run monthly | Foundational context drifts; monthly refresh keeps agents grounded |
| Single daily digest document | Keeps Zep ingestion fast; avoids multi-hour episode processing |
