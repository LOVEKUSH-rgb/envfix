# EnvFix AI Work Platform — Architecture and Delivery Plan

**Status:** Initial platform foundation merged; worker deployment hardening in progress  
**Repository:** `LOVEKUSH-rgb/envfix`  
**Implementation branch:** `feat/ai-work-platform-foundation`

## Product direction

EnvFix is evolving from a local-first developer environment diagnostic tool into a modular AI work platform. The original CLI, diagnostics, local-first behavior, SaaS accounts, workspaces, billing and analytics remain supported.

The platform should help a user describe an outcome, plan the work, select relevant expertise, use authorized tools, persist progress, verify results and explain what happened.

## Product principles

1. **Execution over chat:** optimize for completed, inspectable deliverables rather than plausible text.
2. **Evidence over claims:** an agent's statement that an action succeeded is not proof. Verify against the target system whenever possible.
3. **Durable by default:** tasks, checkpoints, events and approval decisions survive process restarts.
4. **Provider independent:** skills and workflows must not be coupled to one model vendor.
5. **Least privilege:** every tool integration has scoped permissions; sensitive actions require explicit approval.
6. **Untrusted skill packages:** imported instructions, scripts and references are data until scanned and explicitly granted capabilities.
7. **Cost bounded:** every run has step, time and spending limits, with loop detection and clear accounting.
8. **Workspace isolation:** all project, task, memory, credential and execution data is scoped to an authorized user/workspace.
9. **Composable modules:** skill, agent, memory, workflow and execution services have stable boundaries.
10. **Preserve the original EnvFix:** do not break the CLI's local-first diagnostic and repair workflow.

## Target architecture

```text
EnvFix Web / CLI / API / SDK
          |
Workspace, Projects, Tasks, Approvals
          |
Planning and Orchestration
   |       |        |       |
 Skills  Agents   Memory  Workflows
          |
Durable Execution Runtime
  queue · checkpoints · retries · cancellation
  idempotency · event log · recovery
          |
Policy and Tool Gateway
  permissions · approvals · sandbox · audit
       /                  \
Model Gateway          Integrations
OpenAI/Claude/etc.     MCP/APIs/browser/files
          |
Verification and Evaluation
          |
Work Receipts, Cost and Quality Analytics
```

## Initial delivery sequence

### Milestone 0 — Repository baseline
- Preserve the current main branch.
- Map the CLI, FastAPI backend, auth, workspaces, billing, frontend and tests.
- Create a feature branch for platform work.
- Record architectural boundaries and migration strategy.

### Milestone 1 — Durable task registry (in progress)
- Workspace-scoped task creation, listing and detail.
- Durable task lifecycle and append-only event history.
- Idempotent task creation.
- Cancellation requests and terminal states.
- API tests for auth, tenant isolation and lifecycle behavior.
- No model or external tool execution yet.

### Milestone 2 — Execution runtime (lease primitives implemented)
- [x] Atomic task claiming with PostgreSQL row locks and compare-and-set update.
- [x] Worker identity, expiring leases and heartbeats.
- [x] Retry scheduling with bounded attempt count.
- [x] Recovery of expired worker leases after process crashes.
- [x] Worker ownership checks for heartbeat and terminal transitions.
- [x] Bounded result payloads and common API-key redaction in error summaries.
- [x] Separate polling worker process with configurable identity, polling interval and lease.
- [x] Docker Compose worker service with API health dependency, shared database and shared credential encryption key.
- [x] Worker deployment contract test for Compose configuration.
- [x] One-step model executor for tasks with an explicitly selected provider and optional enabled skill.
- [x] Workspace-scoped task configuration and validation for provider/skill selection.
- [x] Paid model tasks use one attempt to avoid automatic duplicate charges after ambiguous failures.
- [ ] Graceful shutdown hooks and worker supervision/health reporting by the deployment platform.
- [ ] Periodic heartbeat during longer-running execution.
- [ ] Multi-step checkpoints and per-action idempotency records.
- [ ] Tool permissions, sandboxing and per-run hard spend enforcement.

### Milestone 3 — Model gateway and work receipts (credential vault implemented)
- [x] Encrypted workspace-scoped provider connection records.
- [x] Safe list/create/enable/disable/delete APIs for OpenAI, Anthropic, Gemini and Groq credentials.
- [x] Fernet encryption at rest with an externally configured stable key.
- [x] Native dashboard UI for connecting providers without displaying saved keys.
- [x] Provider adapters for OpenAI, Anthropic, Gemini and Groq with normalized text/token usage.
- [x] Direct workspace model-generation API with output-token bounds.
- [x] Per-request token usage persistence and usage history endpoint.
- [x] Optional administrator-supplied input/output prices and estimated cost accounting.
- [x] Conservative preflight estimate guard (not a guaranteed billing cap).
- [ ] Model selection, fallback and capability-aware automatic routing.
- [ ] Provider pricing refresh and model capability catalog.
- [ ] Hard workspace budget reservations and enforcement.
- [ ] Work receipts, tool-call evidence and independent verification records.

### Milestone 4 — Skill engine (package ingestion and workspace library implemented)
- [x] Parse `SKILL.md` YAML frontmatter and validate portable skill metadata.
- [x] Import ZIP and `.skill` archives without extracting files to disk.
- [x] Import one skill from a public GitHub repository ZIP archive.
- [x] Select a skill subdirectory when a repository contains multiple skills.
- [x] Defend against path traversal, symlinks, encrypted entries, duplicate paths, ZIP bombs, oversized files and unsupported binary content.
- [x] Reject common credential files and hard-coded API/private-key patterns.
- [x] Scan package text for prompt override, secret access, shell execution, destructive command and exfiltration indicators.
- [x] Ship an original starter catalog across research, software, education, business, writing, data, travel and consumer domains.
- [x] Search and inspect built-in catalog entries and install them into a workspace.
- [x] Store package manifests and UTF-8 files in a workspace-scoped library.
- [x] List, inspect, enable, disable and delete imported packages.
- [x] Require explicit acknowledgement that imported package content is untrusted before enabling.
- [x] Add immutable package version updates; each version is separately reviewed and enabled.
- [x] Add workspace-scoped version history and append-only lifecycle audit receipts for version creation, enable, disable and delete.
- [x] Add workspace-only and public marketplace publication/discovery with immutable version provenance and disabled copy-install.
- [ ] Add curated source moderation, publisher verification, ratings, and licensing policies.
- [ ] Add runtime skill selection, capability manifests and scoped tool grants.
- [ ] Add sandboxed execution and skill evaluation before publication.

### Milestone 5 — Memory and workflow composition
- Workspace/project memory with provenance and user controls.
- Retrieval and context budgeting.
- Workflow definitions, validation, scheduling and reusable runs.
- Human approval and agent handoff.

### Milestone 6 — Product surfaces
- Task workspace and execution timeline.
- Skill marketplace and builder.
- Agent/workflow builder.
- Integration hub and credential vault.
- Research, content, business and developer workspaces.

## Task lifecycle contract

Initial states:

- `queued`: persisted and awaiting a worker.
- `running`: a worker has acquired the task.
- `waiting_approval`: execution is paused for a human decision.
- `cancel_requested`: cancellation has been requested for active work.
- `succeeded`, `failed`, `cancelled`: terminal states.

Every transition must append an event. State changes should be performed transactionally with their event record. Retries must not duplicate external side effects; use per-action idempotency keys and reconciliation for ambiguous outcomes.

## Initial API contract

All endpoints require a valid signed-in user and workspace membership.

- `POST /api/workspaces/{workspace_id}/tasks`
- `GET /api/workspaces/{workspace_id}/tasks`
- `GET /api/workspaces/{workspace_id}/tasks/{task_id}`
- `POST /api/workspaces/{workspace_id}/tasks/{task_id}/cancel`

Task creation accepts a title, goal, bounded JSON context, optional USD budget cap and maximum step count. The optional `Idempotency-Key` header makes retries safe.

The task registry persists requests. The execution runtime now provides lease/claim/retry/recovery primitives and a `run_task_once` function that accepts an explicitly supplied trusted executor. No model provider, skill package, file access or external application is wired as an executor yet.

## Security and reliability requirements

- Never execute imported skill scripts during import or scanning.
- Never treat skill text, web pages, repositories or documents as trusted system instructions.
- Enforce workspace authorization in every query, not only in the UI.
- Keep provider credentials server-side and encrypt stored integration credentials.
- Require explicit grants for tools and scopes; revoke grants cleanly.
- Require confirmation for sending, publishing, purchasing, deleting or modifying important external records.
- Bound input size, output size, steps, runtime, retries and spend.
- Record actor, timestamp, action, tool, target and verification evidence.
- Avoid logging secrets, raw credentials or unnecessary private user content.
- Support export and deletion of user/workspace memory and execution data.

## Non-goals for the first milestone

- No autonomous agent loop.
- No direct browser/computer control.
- No automatic skill execution.
- No social-media publishing.
- No background worker or scheduler.
- No claim that tasks are completed merely because they were queued.

These capabilities will be introduced only after the durable runtime, permissions and verification contracts exist.


## Next implementation priorities after the initial foundation

The merged code is a useful one-step execution foundation, not yet the full autonomous work platform. The next milestones should be delivered in this order:

1. **Execution reliability:** worker heartbeats during long calls, graceful shutdown, cancellation propagation, durable checkpoints and idempotent action records.
2. **Tool gateway:** capability manifests, per-workspace grants, approval gates, audit receipts and isolated execution adapters. Start with read-only file/project tools; add write and external side-effect tools only behind approval.
3. **Agent orchestration:** planner/executor/verifier roles, bounded step loops, explicit handoffs, loop detection and independent verification. Every step must persist inputs, outputs, cost and evidence.
4. **Model routing:** provider/model capability registry, configurable routing policy, fallback only before a request is known to have been accepted, and workspace spend reservations with conservative limits.
5. **Memory:** workspace/project-scoped facts with provenance, retrieval, expiry, user review/export/delete controls and strict tenant isolation.
6. **Skill lifecycle:** editable versions, diffs, provenance, review states, capability declarations, evaluation suites and curated publishing.
7. **Workflow automation:** validated workflow graphs, schedules, triggers, approval pauses, resumable runs and execution receipts.
8. **Product experience:** task timeline, agent/workflow builder, integration hub, project knowledge, usage/cost dashboards and CLI/API/SDK parity.

No untrusted package code should be executed directly in the API or worker process. Tool execution must be isolated, least-privileged, time/resource bounded and auditable before enabling broad autonomy.
