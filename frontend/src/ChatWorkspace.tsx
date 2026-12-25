import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { AuthClient } from "./app/auth-client";
import { ChatClient, buildConversationPrompt, chatModelOptions, configForConversation, formatChatUsage, modelValue, pollLocalInference, type ChatConversation, type ChatMessage, type ChatModelOption, type ModelCatalogItem } from "./app/chat-client";
interface Props { auth: AuthClient; workspaceId: string }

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
  const alive = useRef(true);
  const controller = useRef<AbortController | null>(null);
  const workspaceEpoch = useRef(0);
  const workspaceRef = useRef(workspaceId);
  workspaceRef.current = workspaceId;
  const isCurrent = (scope: string, epoch: number) => alive.current && workspaceRef.current === scope && workspaceEpoch.current === epoch;
  const selectedConfig = options.find((option) => option.value === selectedModel)?.config || null;

  useEffect(() => {
    const scope = workspaceId, epoch = ++workspaceEpoch.current;
    const abort = new AbortController(); controller.current = abort; alive.current = true;
    setModels([]); setOptions([]); setSelectedModel(""); setFreeOnly(false);
    setConversations([]); setActiveConversation(null); setMessages([]); setDraft("");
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
    return () => { alive.current = false; workspaceEpoch.current += 1; abort.abort(); };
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
      setActiveConversation(row); setMessages(row.messages || []);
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
      setActiveConversation(row); setMessages(row.messages || []);
      setConversations((current) => [row, ...current.filter((item) => item.id !== row.id)]);
      setStatus("New conversation created. Your messages will be saved automatically.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not create conversation."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function removeConversation(row: ChatConversation) {
    if (!window.confirm("Delete this conversation and all its messages?")) return;
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true);
    try {
      await api.deleteConversation(scope, row.id);
      if (!isCurrent(scope, epoch)) return;
      setConversations((current) => current.filter((item) => item.id !== row.id));
      if (activeConversation?.id === row.id) { setActiveConversation(null); setMessages([]); }
      setStatus("Conversation deleted.");
    } catch (error) { if (isCurrent(scope, epoch)) setStatus(error instanceof Error ? error.message : "Could not delete conversation."); }
    finally { if (isCurrent(scope, epoch)) setBusy(false); }
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || !selectedConfig || busy) return;
    if (activeConversation && (activeConversation.model !== selectedConfig.model
      || (activeConversation.model_source === "cloud" && activeConversation.connection_id !== selectedConfig.connection_id)
      || (activeConversation.model_source === "local" && activeConversation.local_agent_id !== selectedConfig.agent_id))) {
      setStatus("This conversation is pinned to a different model. Start another conversation to switch models."); return;
    }
    const projectedHistory = [...messages, { role: "user" as const, content }];
    const prompt = buildConversationPrompt(projectedHistory);
    if (prompt.length > (selectedConfig.source === "local" ? 16000 : 40000)) {
      setStatus(selectedConfig.source === "local"
        ? "This conversation is too long for the local model context limit. Start another conversation or shorten earlier messages."
        : "This conversation exceeds the cloud prompt limit. Start another conversation or shorten earlier messages.");
      return;
    }
    const limit = costLimit.trim() ? Number(costLimit) : undefined;
    if (selectedConfig.source === "cloud" && limit !== undefined && (!Number.isFinite(limit) || limit <= 0 || limit > 100)) {
      setStatus("Enter a positive preflight limit up to $100."); return;
    }
    const scope = workspaceId, epoch = workspaceEpoch.current;
    setBusy(true); const signal = controller.current?.signal;
    try {
      const row = activeConversation || await api.createConversation(scope, selectedConfig);
      if (!isCurrent(scope, epoch) || signal?.aborted) return;
      if (!activeConversation) { setActiveConversation(row); setConversations((current) => [row, ...current.filter((item) => item.id !== row.id)]); }
      const userMessage = await api.appendMessage(scope, row.id, { role: "user", content, model: selectedConfig.model });
      if (!isCurrent(scope, epoch) || signal?.aborted) return;
      const history = [...messages, userMessage]; setMessages(history); setDraft("");
      setConversations((current) => current.map((item) => item.id === row.id ? {
        ...item, title: item.title === "New conversation" ? content.slice(0, 117) + (content.length > 120 ? "..." : "") : item.title,
        last_message: content.slice(0, 180), message_count: item.message_count + 1,
      } : item));
      setStatus("Sending your message…");
      let result: { content: string; provider: string; model: string; usage: ChatMessage["usage"] };
      if (selectedConfig.source === "cloud") {
        result = await api.generateCloud(scope, selectedConfig, prompt, Math.min(Math.max(1, maxTokens), 8192), limit);
      } else {
        const queued = await api.queueLocal(scope, selectedConfig, prompt, Math.min(Math.max(1, maxTokens), 4096));
        setStatus("Waiting for your local Ollama device…");
        const completed = await pollLocalInference({ getStatus: () => api.getLocalStatus(scope, queued.request_id, signal), signal });
        result = { content: completed.content || "", provider: completed.provider || "ollama", model: completed.model, usage: completed.usage };
      }
      if (!isCurrent(scope, epoch) || signal?.aborted) return;
      const assistant = await api.appendMessage(workspaceId, row.id, { role: "assistant", content: result.content, provider: result.provider, model: result.model, usage: result.usage });
      if (!isCurrent(scope, epoch) || signal?.aborted) return;
      setMessages((current) => [...current, assistant]);
      setConversations((current) => current.map((item) => item.id === row.id
        ? { ...item, title: item.title === "New conversation" ? content.slice(0, 117) + (content.length > 120 ? "..." : "") : item.title, last_message: result.content.slice(0, 180), message_count: item.message_count + 1 }
        : item));
      setStatus(result.provider + " · " + result.model + " · " + formatChatUsage(result.usage, result.provider));
    } catch (error) { if (isCurrent(scope, epoch) && !signal?.aborted) setStatus(error instanceof Error ? error.message : "Message could not be sent."); }
    finally { if (isCurrent(scope, epoch) && !signal?.aborted) setBusy(false); }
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
    {activeConversation && <div className="chat-pinned"><span>Conversation model: {activeConversation.model}</span><button type="button" onClick={() => { setActiveConversation(null); setMessages([]); setStatus("Choose a model and start another conversation."); }} disabled={busy}>Start another</button></div>}
    {warnings.length > 0 && <div className="chat-warning"><strong>Some provider catalogs could not be refreshed.</strong>{warnings.map((w) => <p key={w}>{w}</p>)}</div>}
    <p className="chat-status" role="status" aria-live="polite">{status}</p>
    <div className="chat-layout">
      <aside className="chat-history"><h3>Conversations</h3>{!conversations.length && <p className="chat-muted">No conversations yet.</p>}
        {conversations.map((row) => <article className={activeConversation?.id === row.id ? "chat-history-item selected" : "chat-history-item"} key={row.id}>
          <button type="button" className="chat-history-open" onClick={() => void openConversation(row.id)} disabled={busy}><strong>{row.title}</strong><span>{row.model} · {row.message_count} messages</span><small>{row.last_message}</small></button>
          <button type="button" className="chat-delete" aria-label={"Delete " + row.title} onClick={() => void removeConversation(row)} disabled={busy}>Delete</button>
        </article>)}
      </aside>
      <section className="chat-thread" aria-label="Conversation">
        {!activeConversation && <div className="chat-empty-thread"><div className="placeholder-icon">✳</div><h3>Start a conversation</h3><p>Choose a model, then create a conversation or send your first message.</p></div>}
        {activeConversation && <div className="chat-thread-title"><strong>{activeConversation.title}</strong><span>{activeConversation.model_source === "local" ? "Local Ollama" : "Cloud model"}</span></div>}
        <div className="chat-messages" aria-live="polite">{messages.map((m) => <article className={"chat-message " + m.role} key={m.id}>
          <div className="chat-message-heading">{m.role === "user" ? "You" : "EnvFix · " + (m.provider || "assistant")}</div><p>{m.content}</p>
          {m.role === "assistant" && m.usage && <small>{formatChatUsage(m.usage, m.provider || undefined)}</small>}
        </article>)}</div>
        <form className="chat-compose" onSubmit={sendMessage}>
          <label htmlFor="chat-draft">Message</label><textarea id="chat-draft" rows={4} maxLength={16000} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Ask a question, work through an idea, or continue a project…" disabled={busy || !selectedConfig} />
          <div className="chat-compose-options">
            <label>Maximum output tokens<input type="number" min={1} max={selectedConfig?.source === "local" ? 4096 : 8192} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} disabled={busy} /></label>
            {selectedConfig?.source === "cloud" && <label>Preflight cost limit (USD)<input type="number" min="0.000001" max="100" step="0.000001" value={costLimit} onChange={(e) => setCostLimit(e.target.value)} placeholder="Optional" disabled={busy} /></label>}
            <button type="submit" className="chat-send" disabled={busy || !draft.trim() || !selectedConfig}>{busy ? "Working…" : "Send message"}</button>
          </div>
          <p className="chat-muted">Cloud generation requires a workspace owner/admin. Free-only mode uses OpenRouter's free router and never falls back to paid models. Provider availability and rate limits can change.</p>
        </form>
      </section>
    </div>
  </div>;
}
