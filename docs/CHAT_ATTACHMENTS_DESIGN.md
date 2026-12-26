# Chat milestone B — Attachments and multimodal design

Status: active design and implementation milestone  
Base commit: `35d872c2b28ec83d1861d88c90fbffca8c6a6972`  
Branch: `feat/chat-file-attachments-multimodal`

## User experience

1. The Chat composer accepts supported document and image files using a file picker and drag/drop.
2. Each selected file shows its name, type, size, processing state and a remove action.
3. Uploading a file does not automatically send it to a model. The user explicitly chooses which attached files to include with a message.
4. Documents are extracted server-side and the user can inspect the extracted-text preview before sending.
5. Images are forwarded only when the selected provider/model has confirmed vision support. Unsupported and unknown capability states explain why image submission is unavailable.
6. The assistant can refer to included files by name, distinguish multiple sources, and explain when a document contains insufficient evidence.
7. Attachments belong to the conversation and are removed when that conversation is deleted. Users can delete an individual attachment.

## Initial file policy

| Category | Formats | Limits to enforce |
|---|---|---|
| Documents | PDF, DOCX, TXT, MD, CSV | 10 MiB per file; bounded extracted characters/pages/rows |
| Images | JPEG, PNG, WebP | 5 MiB per file; 10 MiB aggregate per message; bounded width, height and total pixels |
| Per message | Documents and images | Maximum 5 attachments; 10 MiB aggregate image bytes; aggregate extracted context bounded independently of chat history |

All limits must be enforced server-side and covered by tests. Browser-provided filenames, extensions and MIME types are untrusted. Verify file signatures and parse format structure before accepting. Do not accept archives, HTML, SVG, executable formats or arbitrary URLs in this milestone.

## Storage and ownership

- Persist opaque attachment IDs, owner user, workspace, conversation, original display name, verified MIME, byte size, SHA-256 digest, extraction status and extracted text metadata.
- Store binary bytes in a private storage location outside static/public frontend assets. Never expose a filesystem path or direct public object URL to the browser.
- Resolve every operation through the authenticated workspace membership and conversation-owner checks.
- Never trust a client-supplied path or attachment owner ID.
- Delete attachment records and bytes on individual delete and conversation cascade; include cleanup behavior for failed uploads.
- Do not log file bytes, extracted content, prompts, or provider payloads.

## Extraction and prompt safety

- Extract PDF text with a maintained parser and strict page/character limits; reject encrypted, malformed or unsupported PDFs clearly.
- Extract DOCX text without executing macros or external relationships; bound archive expansion and XML/text sizes.
- Decode text formats strictly with bounded input/output; CSV extraction must preserve row/column boundaries and avoid unbounded spreadsheet expansion.
- Keep extracted content as a separate untrusted context block with source labels. It must never be concatenated into or allowed to override the system instruction.
- Cap aggregate document context and include it in cost preflight estimates conservatively.

## Provider/model capability rules

- Do not infer vision support from provider name alone. Use the exact explicit provider/model allowlist in the chat gateway and mirror it in the UI; unsupported or unknown models show vision as unavailable.
- OpenAI-compatible providers (OpenAI, Groq, OpenRouter) use native image content parts; Anthropic uses image source blocks; Gemini uses inline image parts. Capability must be confirmed for the exact model ID before payload construction.
- Do not assume all models within any provider support vision. OpenRouter free-only remains strictly bound to its selected free route; unsupported vision must fail clearly and must never trigger a paid fallback.
- Local Ollama remains text-only until the paired local-agent protocol advertises and transports image bytes with equivalent limits and authorization.

## Verification

- Backend: auth/tenant isolation, creator ownership, MIME/signature mismatch, size/count limits, parser malformed/encrypted/zip-bomb cases, storage path traversal, deletion/cascade, extraction bounds, and provider-specific multimodal payload construction.
- Frontend: attach/remove, preview, explicit context selection, upload failures, unsupported/unknown vision states, and workspace/conversation switching without stale attachment leakage.
- CI: existing frontend typecheck/build/unit/E2E, backend Python matrix, migration checks and Docker image build.
- Local Windows/Docker end-to-end release test remains deferred until the consolidated release gate.
