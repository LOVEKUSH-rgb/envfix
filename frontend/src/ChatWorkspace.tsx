import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { AuthClient } from "./app/auth-client";
import { ChatClient, buildConversationPrompt, chatModelOptions, configForConversation, formatChatUsage, modelValue, pollLocalInference, supportsVisionModel, type ChatAttachment, type ChatConversation, type ChatMessage, type ChatModelOption, type ModelCatalogItem } from "./app/chat-client";
interface Props { auth: AuthClient; workspaceId: string }

function inlineContent(value: string, prefix: string): ReactNode[] {
  const pattern = /(\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  for (const match of value.matchAll(pattern)) {
    const index = match.index ?? 0;
    if (index > cursor) nodes.push(value.slice(cursor, index));
    const token = match[0];
    if (token.startsWith("**")) nodes.push(<strong key={prefix + "-b-" + index}>{token.slice(2, -2)}</strong>);
    else {
      const link = token.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
      if (link) nodes.push(<a key={prefix + "-a-" + index} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>);
      else nodes.push(token);
    }
    cursor = index + token.length;
  }
  if (cursor < value.length) nodes.push(value.slice(cursor));
  return nodes;
}

function ChatCodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(code); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }
    catch { setCopied(false); }
  }
  return <div className="chat-code-block">
    <div className="chat-code-toolbar"><span>{language || "Code"}</span><button type="button" onClick={() => void copy()}>{copied ? "Copied" : "Copy code"}</button></div>
    <pre><code>{code}</code></pre>
  </div>;
}

function RichMessage({ content }: { content: string }) {
  const nodes: ReactNode[] = [];
  const marker = String.fromCharCode(96).repeat(3);
  const fence = new RegExp(marker + "([a-zA-Z0-9_+.-]*)\\n([\\s\\S]*?)" + marker, "g");
  let cursor = 0;
  let index = 0;
  const addText = (text: string) => {
    for (const paragraph of text.split(/\n{2,}/)) {
      const value = paragraph.trim();
      if (!value) continue;
      const heading = value.match(/^(#{1,3})\s+(.+)$/);
      if (heading) nodes.push(<h4 key={"h-" + index++}>{inlineContent(heading[2], "h-" + index)}</h4>);
      else if (/^\s*[-*]\s+/m.test(value)) {
        const items = value.split("\n").filter(line => /^\s*[-*]\s+/.test(line));
        nodes.push(<ul key={"ul-" + index++}>{items.map((line, item) => <li key={item}>{inlineContent(line.replace(/^\s*[-*]\s+/, ""), "li-" + index + "-" + item)}</li>)}</ul>);
      } else nodes.push(<p key={"p-" + index++}>{value.split("\n").map((line, lineIndex) => <span key={lineIndex}>{lineIndex > 0 && <br />}{inlineContent(line, "p-" + index + "-" + lineIndex)}</span>)}</p>);
    }
  };
  for (const match of content.matchAll(fence)) {
    const start = match.index ?? 0;
    if (start > cursor) addText(content.slice(cursor, start));
    nodes.push(<ChatCodeBlock key={"code-" + index++} language={match[1]} code={match[2].replace(/\n$/, "")} />);
    cursor = start + match[0].length;
  }
  if (cursor < content.length) addText(content.slice(cursor));
  return <div className="chat-rich-content">{nodes}</div>;
}

export default function ChatWorkspace({ auth, workspaceId }: Props) {
  const api = useMemo(() => new ChatClient(auth), [auth]);
  const [models, setModels] = useState<ModelCatalogItem[]>([]);
  const [options, setOptions] = useState<ChatModelOption[]>([]);
  const [freeOnly, setFreeOnly] = useState(false);
  const [selectedModel, setSelectedModel] = useState("");
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [activeConversation, setActiveConversation] = useState<ChatConversation | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [maxTokens, setMaxTokens] = useState(1024);
  const [costLimit, setCostLimit] = useState("");
  const [status, setStatus] = useState("Loading your models and conversations…");
  const [busy, setBusy] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [streamingContent, setStreamingContent] = useState("");
  const [failedMessage, setFailedMessage] = useState<ChatMessage | null>(null);
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [selectedAttachmentIds, setSelectedAttachmentIds] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const alive = useRef(true);
  const controller = useRef<AbortController | null>(null);
  const workspaceEpoch = useRef(0);
  const workspaceRef = useRef(workspaceId);
  const activeConversationRef = useRef<string | null>(null);
  workspaceRef.current = workspaceId;
  activeConversationRef.current = activeConversation?.id || null;
  const isCurrent = (scope: string, epoch: number) => alive.current && workspaceRef.current === scope && workspaceEpoch.current === epoch;
  const selectedConfig = options.find((option) => option.value === selectedModel)?.config || null;

  useEffect(() => {
    const scope = workspaceId, epoch = ++workspaceEpoch.current;
    const abort = new AbortController(); alive.current = true;
    setModels([]); setOptions([]); setSelectedModel(""); setFreeOnly(false);
    setConversations([]); setActiveConversation(null); setMessages([]); setDraft(""); setFailedMessage(null); setStreamingContent(""); setAttachments([]); setSelectedAttachmentIds([]);
    setWarnings([]); setBusy(false); setStatus("Loading your models and conversations…");
    void (async () => {
      try {
        if (!scope) { setStatus("Choose a workspace to start chatting."); return; }
        const [catalog, history] = await Promise.all([api.listModels(scope), api.listConversations(scope)]);
        if (!isCurrent(scope, epoch) || abort.signal.aborted) return;
        setModels(catalog.models || []);
        setWarnings((catalog.warnings || []).map((w) => w.provider + ": " + w.message));
        setConversations(history.items || []);
        const next = chatModelOptions(catalog.models || [], false);
        setOptions(next); setSelectedModel(next[0]?.value || "");
        setStatus(next.length ? "Ready. Choose a model and start a conversation." : "No ready models yet. Connect a provider or enable a paired Ollama device in Models.");
      } catch (error) {
        if (isCurrent(scope, epoch) && !abort.signal.aborted) setStatus(error instanceof Error ? error.message : "Could not load chat workspace.");
      }
    })();
    return () => { alive.current = false; workspaceEpoch.current += 1; abort.abort(); controller.current?.abort(); controller.current = null; };
  }, [api, workspaceId]);

  function updateModelOptions(nextFreeOnly: boolean) {
    const next = chatModelOptions(models, nextFreeOnly);
    setOptions(next); setSelectedModel(next[0]?.value || ""); setFreeOnly(nextFreeOnly);
    setStatus(!next.length
      ? "No OpenRouter connection is available for free-only chat. Connect OpenRouter in Models."
      : nextFreeOnly
        ? "Free-only mode is active: OpenRouter free router, with no paid fallback. Availability and rate limits are not guaranteed."
        : "Model selection updated. Pricing labels distinguish verified, configured and unknown costs.");
  }

  async function refresh() {
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true);
    try {
      const [catalog, history] = await Promise.all([api.listModels(scope), api.listConversations(scope)]);
      if (!isCurrent(scope, epoch)) return;
      setModels(catalog.models || []); setWarnings((catalog.warnings || []).map((w) => w.provider + ": " + w.message));
      setConversations(history.items || []);
      const next = chatModelOptions(catalog.models || [], freeOnly); setOptions(next);
      if (!next.some((o) => o.value === selectedModel)) setSelectedModel(next[0]?.value || "");
      setStatus("Model catalog and conversation history refreshed.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Refresh failed."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function openConversation(id: string) {
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true);
    try {
      const row = await api.getConversation(scope, id);
      if (!isCurrent(scope, epoch)) return;
      setActiveConversation(row); setMessages(row.messages || []); setFailedMessage(null); setAttachments([]); setSelectedAttachmentIds([]);
      const attached = await api.listAttachments(scope, row.id);
      if (!isCurrent(scope, epoch)) return;
      setAttachments(attached.items || []); setSelectedAttachmentIds([]);
      const config = configForConversation(row), next = chatModelOptions(models, config.free_only);
      const match = next.find((o) => o.value === modelValue(config));
      if (match) {
        setOptions(next); setFreeOnly(config.free_only); setSelectedModel(match.value);
        setStatus("Conversation loaded. Messages are saved to your workspace.");
      } else {
        setStatus("The original model connection is unavailable. You can read this history; start another conversation to choose a new model.");
      }
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not open conversation."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function newConversation() {
    if (!selectedConfig) { setStatus("Choose a ready model first."); return; }
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true);
    try {
      const row = await api.createConversation(scope, selectedConfig);
      if (!isCurrent(scope, epoch)) return;
      setActiveConversation(row); setMessages(row.messages || []); setFailedMessage(null); setAttachments([]); setSelectedAttachmentIds([]);
      setConversations((current) => [row, ...current.filter((item) => item.id !== row.id)]);
      setStatus("New conversation created. Your messages will be saved automatically.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not create conversation."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function renameConversation(row: ChatConversation) {
    const title = window.prompt("Rename conversation", row.title);
    if (title === null || !title.trim()) return;
    const scope = workspaceId, epoch = workspaceEpoch.current;
    try {
      const updated = await api.renameConversation(scope, row.id, title.trim());
      if (!isCurrent(scope, epoch)) return;
      setConversations((current) => current.map((item) => item.id === row.id ? { ...item, title: updated.title } : item));
      setActiveConversation((current) => current?.id === row.id ? { ...current, title: updated.title } : current);
      setStatus("Conversation renamed.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not rename conversation."); }
  }

  async function removeConversation(row: ChatConversation) {
    if (!window.confirm("Delete this conversation and all its messages?")) return;
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true);
    try {
      await api.deleteConversation(scope, row.id);
      if (!isCurrent(scope, epoch)) return;
      setConversations((current) => current.filter((item) => item.id !== row.id));
      if (activeConversation?.id === row.id) { setActiveConversation(null); setMessages([]); setFailedMessage(null); setAttachments([]); setSelectedAttachmentIds([]); }
      setStatus("Conversation deleted.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not delete conversation."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function handleAttachmentFiles(files: FileList | null) {
    if (!files?.length || !activeConversation || !selectedConfig || selectedConfig.source !== "cloud" || busy || uploading) return;
    const targetWorkspace = workspaceId;
    const targetConversation = activeConversation.id;
    setUploading(true);
    try {
      const uploaded: ChatAttachment[] = [];
      for (const file of Array.from(files)) {
        const item = await api.uploadAttachment(targetWorkspace, targetConversation, file);
        uploaded.push(item);
        if (workspaceRef.current === targetWorkspace && activeConversationRef.current === targetConversation) {
          setAttachments((current) => [...current, item]);
        }
      }
      if (workspaceRef.current === targetWorkspace && activeConversationRef.current === targetConversation) {
        setStatus(uploaded.length + " attachment(s) uploaded. Select which documents to include with your next message.");
      }
    } catch (error) {
      const detail = error instanceof Error ? error.message : "Attachment upload failed.";
      if (workspaceRef.current === targetWorkspace && activeConversationRef.current === targetConversation) {
        setStatus(detail);
      }
    } finally { setUploading(false); }
  }

  async function removeAttachment(item: ChatAttachment) {
    if (!activeConversation || busy) return;
    try {
      await api.deleteAttachment(workspaceId, activeConversation.id, item.id);
      setAttachments((current) => current.filter((file) => file.id !== item.id));
      setSelectedAttachmentIds((current) => current.filter((id) => id !== item.id));
      setStatus("Attachment deleted.");
    } catch (error) { setStatus(error instanceof Error ? error.message : "Could not delete attachment."); }
  }

  async function sendMessage(event?: FormEvent<HTMLFormElement>, retryMessage?: ChatMessage) {
    event?.preventDefault();
    const content = retryMessage?.content || draft.trim();
    if (!content || !selectedConfig || busy) return;
    if (activeConversation && (activeConversation.model !== selectedConfig.model
      || (activeConversation.model_source === "cloud" && activeConversation.connection_id !== selectedConfig.connection_id)
      || (activeConversation.model_source === "local" && activeConversation.local_agent_id !== selectedConfig.agent_id))) {
      setStatus("This conversation is pinned to a different model. Start another conversation to switch models."); return;
    }
    const projectedHistory = retryMessage ? messages.filter((item) => item.sequence <= retryMessage.sequence) : [...messages, { role: "user" as const, content }];
    const cloudHistory = projectedHistory.slice(-40);
    if (cloudHistory[0]?.role === "assistant") cloudHistory.shift();
    if (selectedConfig.source === "cloud" && cloudHistory.reduce((total, item) => total + item.content.length, 0) > 40000) {
      setStatus("Recent conversation context exceeds the 40,000 character limit. Start a new conversation or shorten earlier messages."); return;
    }
    const localPrompt = buildConversationPrompt(projectedHistory);
    if (selectedConfig.source === "local" && localPrompt.length > 16000) {
      setStatus("This conversation is too long for the local model context limit. Start another conversation or shorten earlier messages."); return;
    }
    const limit = costLimit.trim() ? Number(costLimit) : undefined;
    if (selectedConfig.source === "cloud" && limit !== undefined && (!Number.isFinite(limit) || limit <= 0 || limit > 100)) {
      setStatus("Enter a positive preflight limit up to $100."); return;
    }
    const scope = workspaceId, epoch = workspaceEpoch.current;
    const requestController = new AbortController();
    controller.current = requestController;
    const signal = requestController.signal;
    let conversationForRequest: ChatConversation | null = activeConversation;
    let userMessageForRequest: ChatMessage | null = retryMessage || null;
    let partialContent = "";
    setBusy(true); setStreamingContent("");
    try {
      const row = activeConversation || await api.createConversation(scope, selectedConfig);
      conversationForRequest = row;
      if (!isCurrent(scope, epoch) || signal.aborted) return;
      if (!activeConversation) { setActiveConversation(row); setConversations((current) => [row, ...current.filter((item) => item.id !== row.id)]); }
      if (!retryMessage) {
        const userMessage = await api.appendMessage(scope, row.id, { role: "user", content, model: selectedConfig.model });
        userMessageForRequest = userMessage;
        if (!isCurrent(scope, epoch) || signal.aborted) return;
        setMessages((current) => [...current, userMessage]);
        setConversations((current) => current.map((item) => item.id === row.id ? { ...item, title: item.title === "New conversation" ? content.slice(0, 117) + (content.length > 120 ? "..." : "") : item.title, last_message: content.slice(0, 180), message_count: item.message_count + 1 } : item));
      }
      setDraft("");
      setFailedMessage(null);
      setActiveConversation((current) => current?.id === row.id ? { ...current, title: row.title === "New conversation" ? content.slice(0, 117) + (content.length > 120 ? "..." : "") : current.title } : current);
      setStatus(selectedConfig.source === "cloud" ? "Connecting to model…" : "Waiting for your local Ollama device…");
      let result: { content: string; provider: string; model: string; usage: ChatMessage["usage"] };
      if (selectedConfig.source === "cloud") {
        const included = selectedAttachmentIds.filter((id) => {
          const item = attachments.find((candidate) => candidate.id === id);
          return Boolean(item && (item.extraction_status === "ready"
            || (item.mime_type.startsWith("image/") && supportsVisionModel(selectedConfig))));
        });
        const streamed = await api.streamCloud(scope, selectedConfig, cloudHistory, Math.min(Math.max(1, maxTokens), 8192), limit, signal, (delta) => {
          partialContent += delta; setStreamingContent(partialContent); setStatus("Generating response…");
        }, row.id, included);
        result = { content: partialContent, provider: streamed.provider, model: streamed.model, usage: streamed.usage };
      } else {
        const queued = await api.queueLocal(scope, selectedConfig, localPrompt, Math.min(Math.max(1, maxTokens), 4096), signal);
        const completed = await pollLocalInference({ getStatus: () => api.getLocalStatus(scope, queued.request_id, signal), signal });
        result = { content: completed.content || "", provider: completed.provider || "ollama", model: completed.model, usage: completed.usage };
      }
      if (!isCurrent(scope, epoch) || signal.aborted) return;
      const assistant = await api.appendMessage(scope, row.id, { role: "assistant", content: result.content, provider: result.provider, model: result.model, usage: result.usage });
      if (!isCurrent(scope, epoch)) return;
      setMessages((current) => [...current, assistant]);
      setFailedMessage(null);
      setSelectedAttachmentIds([]);
      setConversations((current) => current.map((item) => item.id === row.id
        ? { ...item, last_message: result.content.slice(0, 180), message_count: item.message_count + 1 }
        : item));
      setStatus(result.provider + " · " + result.model + " · " + formatChatUsage(result.usage, result.provider));
    } catch (error) {
      if (isCurrent(scope, epoch)) {
        if (partialContent && conversationForRequest) {
          try {
            const partial = await api.appendMessage(scope, conversationForRequest.id, { role: "assistant", content: partialContent, provider: selectedConfig.provider, model: selectedConfig.model });
            if (isCurrent(scope, epoch)) {
              setMessages((current) => [...current, partial]);
              setConversations((current) => current.map((item) => item.id === conversationForRequest?.id
                ? { ...item, last_message: partialContent.slice(0, 180), message_count: item.message_count + 1 } : item));
            }
          } catch { /* The saved user turn remains available if partial persistence fails. */ }
        }
        if (signal.aborted) setStatus(partialContent ? "Response stopped. The partial answer was saved." : "Response stopped. Your message remains in conversation history.");
        else {
          if (userMessageForRequest) setFailedMessage(userMessageForRequest);
          setStatus((partialContent ? "Connection interrupted; partial answer saved. " : "") + (error instanceof Error ? error.message : "Message could not be sent."));
        }
      }
    } finally {
      if (controller.current === requestController) controller.current = null;
      if (isCurrent(scope, epoch)) { setBusy(false); setStreamingContent(""); }
    }
  }

  if (!workspaceId) return <div className="chat-empty"><h2>Select a workspace</h2><p>Choose a workspace before opening private conversations.</p></div>;
  return <div className="chat-workspace">
    <div className="chat-heading"><div><h2>AI Chat</h2><p>Persistent conversations across connected cloud models and paired local Ollama devices.</p></div><button type="button" className="chat-secondary" onClick={() => void refresh()} disabled={busy}>Refresh</button></div>
    <div className="chat-controls">
      <label className="chat-field"><span>Model</span><select value={selectedModel} onChange={(e) => setSelectedModel(e.target.value)} disabled={busy || Boolean(activeConversation)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select></label>
      <label className="chat-toggle"><input type="checkbox" checked={freeOnly} onChange={(e) => updateModelOptions(e.target.checked)} disabled={busy || Boolean(activeConversation)} /> Free-only mode — OpenRouter only, no paid fallback</label>
      <button type="button" className="chat-secondary" onClick={() => void newConversation()} disabled={busy || !selectedConfig}>New conversation</button>
    </div>
    {activeConversation && <div className="chat-pinned"><span>Conversation model: {activeConversation.model}</span><button type="button" onClick={() => { setActiveConversation(null); setMessages([]); setFailedMessage(null); setAttachments([]); setSelectedAttachmentIds([]); setStatus("Choose a model and start another conversation."); }} disabled={busy}>Start another</button></div>}
    {warnings.length > 0 && <div className="chat-warning"><strong>Some provider catalogs could not be refreshed.</strong>{warnings.map((w) => <p key={w}>{w}</p>)}</div>}
    <p className="chat-status" role="status" aria-live="polite">{status}</p>
    <div className="chat-layout">
      <aside className="chat-history"><h3>Conversations</h3><input className="chat-search" aria-label="Search conversations" placeholder="Search conversations…" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} />{!conversations.length && <p className="chat-muted">No conversations yet.</p>}
        {conversations.filter((row) => (row.title + " " + row.last_message + " " + row.model).toLowerCase().includes(searchQuery.toLowerCase())).map((row) => <article className={activeConversation?.id === row.id ? "chat-history-item selected" : "chat-history-item"} key={row.id}>
          <button type="button" className="chat-history-open" onClick={() => void openConversation(row.id)} disabled={busy}><strong>{row.title}</strong><span>{row.model} · {row.message_count} messages</span><small>{row.last_message}</small></button>
          <div className="chat-history-actions"><button type="button" className="chat-rename" aria-label={"Rename " + row.title} onClick={() => void renameConversation(row)} disabled={busy}>Rename</button><div className="chat-history-actions"><button type="button" className="chat-rename" aria-label={"Rename " + row.title} onClick={() => void renameConversation(row)} disabled={busy}>Rename</button><button type="button" className="chat-delete" aria-label={"Delete " + row.title} onClick={() => void removeConversation(row)} disabled={busy}>Delete</button></div></div>
        </article>)}
      </aside>
      <section className="chat-thread" aria-label="Conversation">
        {!activeConversation && <div className="chat-empty-thread"><div className="placeholder-icon">✳</div><h3>Start a conversation</h3><p>Choose a model, then create a conversation or send your first message.</p></div>}
        {activeConversation && <div className="chat-thread-title"><strong>{activeConversation.title}</strong><span>{activeConversation.model_source === "local" ? "Local Ollama" : "Cloud model"}</span></div>}
        <div className="chat-messages" aria-live="polite">{messages.map((m) => <article className={"chat-message " + m.role} key={m.id}>
          <div className="chat-message-heading">{m.role === "user" ? "You" : "EnvFix · " + (m.provider || "assistant")}</div>{m.role === "assistant" ? <RichMessage content={m.content} /> : <p>{m.content}</p>}
          {m.role === "assistant" && m.usage && <small>{formatChatUsage(m.usage, m.provider || undefined)}</small>}
        </article>)}{busy && selectedConfig?.source === "cloud" && <article className="chat-message assistant streaming"><div className="chat-message-heading">EnvFix · {selectedConfig.provider}</div>{streamingContent ? <RichMessage content={streamingContent} /> : <p className="chat-thinking">Thinking…</p>}</article>}</div>
        <form className="chat-compose" onSubmit={sendMessage}>
          {activeConversation && <div className="chat-attachments" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void handleAttachmentFiles(e.dataTransfer.files); }}>
            <label>Attach files or drop them here (PDF, DOCX, TXT, MD, CSV, JPEG, PNG, WebP)
              <input type="file" multiple accept=".pdf,.docx,.txt,.md,.csv,.jpg,.jpeg,.png,.webp" onChange={(e) => { void handleAttachmentFiles(e.target.files); e.currentTarget.value = ""; }} disabled={busy || uploading || selectedConfig?.source !== "cloud"} />
            </label>
            {uploading && <p className="chat-muted">Uploading and extracting files…</p>}
            {attachments.map((item) => <article className="chat-attachment" key={item.id}>
              <label><input type="checkbox" checked={selectedAttachmentIds.includes(item.id)} disabled={busy || (item.extraction_status !== "ready" && !(item.mime_type.startsWith("image/") && supportsVisionModel(selectedConfig)))} onChange={(e) => setSelectedAttachmentIds((current) => {
                if (!e.target.checked) return current.filter((id) => id !== item.id);
                if (current.length >= 5) { setStatus("A message can include at most five attachments."); return current; }
                return [...current, item.id];
              })} /> <strong>{item.name}</strong> · {Math.ceil(item.size / 1024)} KB</label>
              <span>{item.mime_type} · {item.extraction_status === "ready" ? "Document ready" : item.mime_type.startsWith("image/") ? (supportsVisionModel(selectedConfig) ? "Image ready for this vision model" : "Image saved · this model's vision support is not confirmed") : item.extraction_status}</span>
              {item.preview && <details><summary>Preview extracted text</summary><pre>{item.preview}</pre></details>}
              <button type="button" className="chat-rename" onClick={() => void removeAttachment(item)} disabled={busy}>Remove</button>
            </article>)}
            {selectedConfig?.source === "local" && <p className="chat-muted">Attachments are currently available for cloud chat only. Local Ollama remains text-only.</p>}
          </div>}
          <label htmlFor="chat-draft">Message</label><textarea id="chat-draft" rows={4} maxLength={16000} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Ask a question, work through an idea, or continue a project…" disabled={busy || !selectedConfig} />
          <div className="chat-compose-options">
            {failedMessage && !busy && <button type="button" className="chat-secondary" onClick={() => void sendMessage(undefined, failedMessage)}>Retry last message</button>}
            <label>Maximum output tokens<input type="number" min={1} max={selectedConfig?.source === "local" ? 4096 : 8192} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} disabled={busy} /></label>
            {selectedConfig?.source === "cloud" && <label>Preflight cost limit (USD)<input type="number" min="0.000001" max="100" step="0.000001" value={costLimit} onChange={(e) => setCostLimit(e.target.value)} placeholder="Optional" disabled={busy} /></label>}
            {busy && controller.current ? <button type="button" className="chat-stop" onClick={() => { controller.current?.abort(); setStatus("Stopping response…"); }}>Stop</button> : <button type="submit" className="chat-send" disabled={busy || !draft.trim() || !selectedConfig}>Send message</button>}
          </div>
          <p className="chat-muted">Cloud generation requires a workspace owner/admin. Free-only mode uses OpenRouter's free router and never falls back to paid models. Provider availability and rate limits can change.</p>
        </form>
      </section>
    </div>
  </div>;
}
