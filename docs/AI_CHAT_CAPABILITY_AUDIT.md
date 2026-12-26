# EnvFix AI Chat capability audit

Date: 2026-12-26
Audited baseline: main at 394bbc289e7d3f60cd4009d551713c74c49c7cd9
Working branch: feat/ai-chat-agent-workspace

## Product objective

Evolve the existing AI Chat into EnvFix's primary assistant and agent workspace: a familiar, high-quality conversational experience with model choice, persistent context, multimodal inputs where providers support them, research and connected tools, coding/file workflows, and safe delegation to durable agents. This is a capability goal, not a promise that every provider/model supports every feature or that EnvFix has feature parity with any particular commercial subscription.

EnvFix must retain its differentiators: multi-provider and local model access, verified free-only routing with no paid fallback, usage/cost visibility, workspace-scoped skills and tools, project context, durable agents, approvals, and auditable workflows.

## Existing foundation verified in source

- React ChatWorkspace loads the workspace model catalog and the signed-in user's conversations.
- Conversations and messages are persisted through workspace-scoped FastAPI routes; the backend checks membership and conversation ownership.
- Cloud generation uses the existing model gateway and encrypted server-side provider credentials.
- Paired local Ollama inference is queued through the outbound local agent and polled through authenticated APIs.
- Model selection includes connected cloud models and ready local models. Free-only chat is restricted to the OpenRouter free router and has no paid fallback.
- Output token limits, optional cloud cost preflight, token usage, and estimated hosted cost are surfaced.
- Chat lifecycle guards prevent stale requests from a previous workspace overwriting the current workspace.
- Durable Agents, Skills, Projects, Tools & Access, Workspace Memory, and Workflows already exist as separate workspace capabilities and can be integrated deliberately.

## Confirmed gaps in current Chat

1. No streaming UX: the browser waits for a complete generation response. The cloud gateway reads the provider response body before returning; it does not expose a stream to the browser.
2. Flattened conversation protocol: the client converts recent turns into a single text prompt and sends it as one user prompt. Provider-native role-based message history is not used.
3. No user-facing cancellation: there is no Stop control. The current cloud generation request does not receive an AbortSignal; the local polling path has bounded polling but no chat Stop interaction.
4. Plain-text rendering: assistant content is rendered inside a paragraph. Markdown, syntax-highlighted code blocks, tables, math, citations, and safe rich-content rendering are absent.
5. No attachment workflow: the Chat UI/API has no upload or attachment lifecycle, document extraction, image input, or multimodal message contract.
6. Limited conversation management: create/list/open/delete are present; rename, archive, search, pinning, and robust title management are absent.
7. No in-chat tool/agent handoff: the Chat component does not expose an integrated tool approval flow or a direct durable-agent handoff, although the separate Agents workspace already supports durable tasks and approvals.
8. No voice interaction: no chat voice input/output workflow is present.
9. No explicit per-turn capability negotiation: model capability metadata is nullable in the catalog, but Chat does not yet use it to enable/disable features with clear provider/model-specific explanations.
10. No complete capability/quality test matrix: current unit and browser tests protect model selection, persistence contracts, local polling, and workspace lifecycle; they do not exercise streaming, rich content, attachments, multimodal input, tool handoff, or voice.

## Architecture guardrails

- Keep provider credentials on the backend; never expose keys to the browser.
- Use provider-native role-based messages and a normalized internal message/event protocol rather than building one giant concatenated prompt.
- Add streaming through a bounded, authenticated server endpoint. Validate workspace membership, conversation ownership, model connection, role, free-only policy, spend preflight, cancellation, timeouts, response size, and usage accounting before/during the stream.
- Preserve strict free-only enforcement. A stream failure, unsupported capability, rate limit, or provider outage must never silently route to a paid model.
- Treat uploaded files, retrieved documents, model outputs, and skill instructions as untrusted. Use bounded file types/sizes, safe extraction, isolated processing, and explicit context selection.
- Only expose image/audio/video/tool features when the selected provider/model and backend adapter actually support them. Unknown capability is not unsupported, and catalog visibility is not proof of entitlement.
- Keep workspace and conversation ownership enforced server-side. Do not rely on frontend filtering.
- Require explicit user approval for external/destructive tool actions; reuse existing scoped grants, durable agent approval checkpoints, and audit records.
- Preserve the local Ollama security model: cloud cannot connect to laptop localhost; the paired outbound agent remains the only local inference bridge.
- Avoid storing secrets or raw sensitive prompt content in logs/audit metadata.

## Recommended delivery sequence (one milestone at a time)

### Chat milestone A — Reliable conversational core
- Provider-neutral role-based message contract and conversation history.
- Server-to-browser streaming with incremental assistant output.
- Stop/cancel, retry, recoverable error states, and safe partial-response persistence.
- Markdown rendering with safe links, code fences, copy controls, and accessible message actions.
- Correct per-turn model/cost/usage attribution and strict free-only behavior.
- Rename and search conversations, plus reliable conversation selection.
- Regression tests for provider adapters, workspace isolation, cancellation, stream disconnects, and no-paid-fallback.

### Chat milestone B — Files and multimodal inputs
- Secure file upload and attachment metadata/lifecycle.
- Bounded text/PDF/document extraction and file-context selection.
- Image input where the selected model supports vision.
- Clear unsupported-capability states and provider-specific tests.

### Chat milestone C — Assistant tools and agent handoff
- Discoverable built-in tools with capability and permission explanations.
- Explicit approval before side effects; server-enforced scoped grants and audit.
- Convert a conversation into a durable AgentTask with selected model, skill, project context, budget and free-only policy.
- Show task progress and return results into the conversation without duplicating work.

### Chat milestone D — Research and advanced work
- Grounded web research with citations and source provenance.
- Project-aware coding workflows, bounded file context, proposed edits and review.
- Reusable workspace memory/context controls and long-context management.

### Chat milestone E — Voice and advanced modalities
- Voice input/output and real-time interaction only after provider/browser support is selected and tested.
- Additional image/audio/video understanding or generation only through supported model/tool APIs.
- Clear limits, consent, and cost/usage visibility.

## First implementation milestone

Start with **Chat milestone A — Reliable conversational core**. Do not begin file uploads, multimodal support, web research, or voice in the same PR. Complete the core end-to-end, run its relevant tests, fix failures, update the project handoff, and open one substantial draft PR. Do not merge or deploy without explicit owner approval.


## Implementation progress — 2026-12-26

The first implementation pass is on the feature branch and PR #97 is open as a draft.

Implemented in this pass:
- Authenticated normalized SSE stream endpoint for OpenAI, Groq, OpenRouter, Anthropic and Gemini.
- Provider-native user/assistant message history, bounded to 40 turns and 40,000 characters.
- Stream cancellation through browser AbortSignal and server-side upstream async stream lifecycle.
- Partial assistant response persistence on stop or interrupted stream.
- Usage recording only after a completed non-empty response; bounded upstream response size and timeout.
- Existing OpenRouter free-only route validation remains enforced, with no alternate-model fallback.
- Basic safe React rendering for headings, lists, bold text, HTTPS links and fenced code blocks; code-copy action.
- Conversation search and server-authorized rename.
- Local Ollama remains on the existing paired-device queue/poll contract; browser cancellation now reaches queue/poll requests, but local inference itself may continue after a client stops polling.

Verification is in progress. The initial frontend CI run caught a duplicate rename handler; that issue was removed in a later commit. The complete implementation tree passed frontend typecheck/build, browser smoke tests, database migrations, Docker backend image build, and 475 backend tests on each of Python 3.10, 3.11 and 3.12 in CI run 51918586864. Branch history is being consolidated without changing the implementation tree; the consolidated PR head will receive a final CI rerun before merge approval. No merge or deployment has occurred.

Known scope boundaries still deferred: file attachments, vision/audio/video, web research, assistant tool approvals and durable-agent handoff.

Final core refinements:
- The Stop control is shown only while an actual chat generation/poll request is active, not during unrelated conversation loading or refresh work.
- Cloud history is capped to the latest 40 messages and avoids starting the provider context with an orphaned assistant message.
- The system instruction distinguishes user requests from untrusted quoted/embedded content.
- The authenticated streaming request explicitly negotiates text/event-stream.
- A browser regression test covers an upstream stream error followed by retry, confirming the user turn is not duplicated.


The milestone is intentionally limited to the reliable conversational core. File uploads, multimodal inputs, web research, tools/approval, durable-agent handoff and voice remain separate future milestones.

## Milestone A completion — 2026-12-26

PR #97 was merged to main as `35d872c2b28ec83d1861d88c90fbffca8c6a6972`. Post-merge Tests workflow run 51919638265 passed. The reliable conversational core is complete and milestone B is now active.

## Milestone B — Files and multimodal inputs (active)

Implementation branch: `feat/chat-file-attachments-multimodal`, based on the merged milestone-A main commit.

Acceptance boundaries:
- Authenticated, workspace- and conversation-owned attachment upload/list/read/delete.
- Strict allowlist, actual content-signature validation, byte/count/page/pixel/extraction limits, opaque storage keys, no public upload paths, and deletion with the owning conversation.
- Bounded extraction for PDF, DOCX, TXT, Markdown and CSV, with clear rejection for unsupported, encrypted, malformed or oversized content.
- Explicit per-message attachment selection; extracted text is inserted as clearly marked untrusted context, never as system instructions.
- JPEG/PNG/WebP vision input only where a specific provider/model capability is confirmed. Provider capability unknown must not be represented as supported.
- Native provider payload adaptation for OpenAI-compatible, Anthropic and Gemini APIs; no image forwarding through local Ollama until its paired-device contract supports it.
- Preserve the existing chat limits, usage accounting, free-only no-paid-fallback policy, workspace isolation, and provider-secret boundary.
- Regression coverage for security, extraction, lifecycle cleanup, provider payloads, UI flows, migrations and existing chat behavior.

The implementation has passed the consolidated automated CI matrix and is awaiting owner review. Live-provider smoke tests and the consolidated local release test remain outstanding. CSV/DOCX parser regressions, external-relationship rejection and aggregate image-payload limits are now covered. Do not merge or deploy until the owner explicitly approves.


## Milestone B implementation checkpoint — active, not complete

Branch `feat/chat-file-attachments-multimodal` now contains private database-backed conversation attachments, authenticated owner/workspace-scoped upload/list/delete routes, bounded extraction for PDF/DOCX/TXT/Markdown/CSV, and explicit document selection for cloud chat. Extracted text is labelled as untrusted source content and included in cost preflight estimation. Uploads are bounded by file size, extraction limits, per-conversation count and an account storage ceiling.

JPEG/PNG/WebP are accepted only into private storage after image verification and dimension checks. Image context is enabled only for exact provider/model pairs in an explicit allowlist, with native OpenAI-compatible, Anthropic and Gemini payloads. Unknown models and local Ollama are blocked. The browser attachment journey (upload, preview, explicit selection and removal) is covered, and the final consolidated CI head passed frontend, browser, Python 3.10/3.11/3.12, migration and Docker image checks. Additional parser-specific and live-provider smoke coverage remains a follow-up. This is verified implementation, pending owner review and later consolidated local release testing.
