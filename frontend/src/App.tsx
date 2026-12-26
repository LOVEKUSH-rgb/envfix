import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { acceptPendingInvitation, withoutQueryParameter } from "./app/auth-flow";
import { AuthClient, resolveApiBase, type AuthUser, type WorkspaceOverview } from "./app/auth-client";
import ChatWorkspace from "./ChatWorkspace";
import AgentsWorkspace from "./AgentsWorkspace";
import SkillsWorkspace from "./SkillsWorkspace";
import ProjectsWorkspace from "./ProjectsWorkspace";
import ModelsWorkspace from "./ModelsWorkspace";
import GovernanceWorkspace from "./GovernanceWorkspace";
import WorkflowsWorkspace from "./WorkflowsWorkspace";
import { hashForRoute, routeFromHash, workspaceRoutes, type WorkspaceRouteId } from "./app/routes";
type AuthMode = "login" | "register" | "forgot" | "reset";
type AuthStatus = "loading" | "signed-out" | "signed-in";
function createClient(): AuthClient {
  const metaValue = document.querySelector<HTMLMetaElement>('meta[name="envfix-api-base"]')?.content;
  // Vite replaces this HTML placeholder when VITE_ENVFIX_API_BASE is set.
  // An unset preview build must still render the sign-in screen instead of
  // treating the literal placeholder as a malformed API origin.
  const configured = metaValue?.startsWith("%VITE_") ? "" : metaValue;
  return new AuthClient(resolveApiBase(configured, window.location.hostname, window.location.origin), window.sessionStorage);
}
function query(name: string): string | null { return new URLSearchParams(window.location.search).get(name); }

const routeGlyphs: Record<WorkspaceRouteId, string> = {
  overview: "⌂", chat: "◌", models: "◇", skills: "✳", agents: "↗",
  projects: "▤", tools: "⌘", evaluations: "◎", settings: "⚙", workflows: "⌁",
};

export default function App() {
  const client = useMemo(createClient, []);
  const mountedRef = useRef(true);
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [overview, setOverview] = useState<WorkspaceOverview | null>(null);
  const [activeWorkspace, setActiveWorkspace] = useState("");
  const [activeRoute, setActiveRoute] = useState<WorkspaceRouteId>(() => routeFromHash(window.location.hash));
  const [mode, setMode] = useState<AuthMode>("login");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const workspaces = overview?.workspaces ?? [];
  const currentRoute = workspaceRoutes.find((route) => route.id === activeRoute) ?? workspaceRoutes[0];

  async function loadWorkspace(isCurrent: () => boolean = () => mountedRef.current) {
    // Authentication and the optional dashboard summary are separate failure
    // domains. A transient overview outage must not invalidate a good session.
    const me = await client.me();
    if (!isCurrent()) return;
    setUser(me.user);
    setOverview({ workspaces: me.workspaces ?? [] });
    setActiveWorkspace((current) => isCurrent() ? current || String(me.workspaces?.[0]?.id ?? "") : current);
    setStatus("signed-in");
    try {
      const data = await client.overview();
      if (!isCurrent()) return;
      setOverview(data);
      setActiveWorkspace((current) => isCurrent()
        ? current || String(data.workspaces?.[0]?.id ?? me.workspaces?.[0]?.id ?? "")
        : current);
    } catch (error) {
      if (isCurrent()) setNotice("Your session is active, but the workspace summary could not be loaded. "
        + (error instanceof Error ? error.message : "Please refresh to try again."));
    }
  }

  useEffect(() => {
    mountedRef.current = true;
    let alive = true;
    const isCurrent = () => alive && mountedRef.current;
    const restore = async () => {
      const verifyToken = query("verify"), resetToken = query("reset");
      if (verifyToken) {
        try {
          const result = await client.verifyEmail(verifyToken);
          if (isCurrent()) setNotice(result.message);
        } catch (error) {
          if (isCurrent()) setNotice(error instanceof Error ? error.message : "Email verification failed.");
        }
        if (isCurrent()) {
          window.history.replaceState({}, document.title, withoutQueryParameter(window.location.href, "verify"));
          setMode("login");
        }
      } else if (resetToken && isCurrent()) setMode("reset");
      if (client.token) {
        try {
          await loadWorkspace(isCurrent);
        } catch {
          if (!isCurrent()) return;
          client.clearSession();
          setUser(null); setOverview(null); setActiveWorkspace(""); setStatus("signed-out");
          return;
        }
        if (!isCurrent()) return;
        try {
          await acceptInviteIfPresent(isCurrent);
        } catch (error) {
          if (!isCurrent()) return;
          setNotice(error instanceof Error ? error.message : "Invitation could not be accepted.");
          if (!client.token) { setUser(null); setOverview(null); setActiveWorkspace(""); setStatus("signed-out"); }
        }
      } else if (isCurrent()) setStatus("signed-out");
    };
    void restore();
    const syncRoute = () => { if (isCurrent()) setActiveRoute(routeFromHash(window.location.hash)); };
    window.addEventListener("hashchange", syncRoute);
    return () => { alive = false; mountedRef.current = false; window.removeEventListener("hashchange", syncRoute); };
  }, [client]);

  async function acceptInviteIfPresent(isCurrent: () => boolean = () => mountedRef.current) {
    const accepted = await acceptPendingInvitation({
      search: window.location.search,
      accept: (token) => client.acceptInvitation(token),
      onAccepted: () => {
        if (!isCurrent()) return;
        window.history.replaceState({}, document.title, withoutQueryParameter(window.location.href, "invite"));
        setNotice("Invitation accepted. You joined the workspace.");
      },
    });
    if (accepted && isCurrent()) {
      try { await loadWorkspace(isCurrent); }
      catch {
        if (!isCurrent()) return accepted;
        if (!client.token) { setUser(null); setOverview(null); setActiveWorkspace(""); setStatus("signed-out"); }
        else setNotice("Invitation accepted, but workspace data could not be refreshed. Refresh the page to reload your workspace.");
      }
    }
    return accepted;
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      if (mode === "forgot") {
        const result = await client.forgotPassword(email);
        if (mountedRef.current) setNotice(result.message);
      } else if (mode === "reset") {
        const token = query("reset");
        if (!token) throw new Error("This password reset link is missing its token.");
        const result = await client.resetPassword(token, password);
        if (!mountedRef.current) return;
        window.history.replaceState({}, document.title, withoutQueryParameter(window.location.href, "reset"));
        setMode("login"); setPassword(""); setNotice(result.message);
      } else {
        const result = mode === "register"
          ? await client.register({ full_name: fullName.trim(), email, password, workspace_name: workspaceName.trim() })
          : await client.login(email, password);
        if (!mountedRef.current) return;
        if ("verification_required" in result) { setNotice(result.message); return; }
        await loadWorkspace();
        await acceptInviteIfPresent();
      }
    } catch (error) {
      if (mountedRef.current) {
        setNotice(error instanceof Error ? error.message : "Authentication failed. Please try again.");
        if (!client.token) setStatus("signed-out");
      }
    } finally { if (mountedRef.current) setBusy(false); }
  }
  async function signOut() {
    setBusy(true);
    try { await client.logout(); }
    catch (error) { if (mountedRef.current) setNotice(error instanceof Error ? error.message : "Server sign-out could not be confirmed."); }
    finally { if (mountedRef.current) { setUser(null); setOverview(null); setActiveWorkspace(""); setStatus("signed-out"); setBusy(false); } }
  }

  if (status === "loading") return <main className="auth-screen"><section className="auth-card" aria-live="polite"><span className="brand-mark">E</span><h1>Opening your workspace</h1><p>Checking your secure session and loading workspace data…</p></section></main>;
  if (status === "signed-out") {
    const isRegister = mode === "register", isReset = mode === "reset";
    return <main className="auth-screen"><section className="auth-card">
      <a className="brand auth-brand" href={hashForRoute("overview")}><span className="brand-mark">E</span><span>envfix</span></a>
      <p className="eyebrow">YOUR AI WORKSPACE</p>
      <h1>{isRegister ? "Create your EnvFix account" : isReset ? "Choose a new password" : mode === "forgot" ? "Reset your password" : "Welcome back"}</h1>
      <p className="auth-description">{isRegister ? "Create an account and your first workspace." : "Sign in to continue to your workspace."}</p>
      <form onSubmit={submitAuth}>
        {isRegister && <label>Full name<input required minLength={2} maxLength={120} autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} /></label>}
        {!isReset && <label>Email<input required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>}
        {mode !== "forgot" && <label>{isReset ? "New password" : "Password"}<input required type="password" minLength={isRegister || isReset ? 12 : 1} maxLength={128} autoComplete={isRegister || isReset ? "new-password" : "current-password"} value={password} onChange={(event) => setPassword(event.target.value)} /></label>}
        {isRegister && <label>Workspace name<input required minLength={2} maxLength={120} value={workspaceName} onChange={(event) => setWorkspaceName(event.target.value)} /></label>}
        {notice && <p className="auth-notice" role="alert">{notice}</p>}
        <button className="primary-button" disabled={busy}>{busy ? "Please wait…" : isRegister ? "Create account" : isReset ? "Update password" : mode === "forgot" ? "Send reset instructions" : "Sign in"}</button>
      </form>
      <div className="auth-links">
        {mode === "login" && <button onClick={() => { setMode("forgot"); setNotice(""); }}>Forgot password?</button>}
        {mode !== "reset" && <button onClick={() => { setMode(isRegister ? "login" : "register"); setNotice(""); }}>{isRegister ? "Already have an account? Sign in" : mode === "forgot" ? "Back to sign in" : "Create an account"}</button>}
        {mode === "reset" && <button onClick={() => { setMode("login"); setNotice(""); }}>Back to sign in</button>}
      </div>
    </section></main>;
  }

  return <div className="workspace">
    <aside className="sidebar">
      <a className="brand" href={hashForRoute("overview")}><span className="brand-mark">E</span><span>envfix</span></a>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="navigation" aria-label="Workspace navigation">
        {workspaceRoutes.map((route) => <a key={route.id} href={hashForRoute(route.id)} className={activeRoute === route.id ? "nav-link active" : "nav-link"} aria-current={activeRoute === route.id ? "page" : undefined}><span className="nav-icon" aria-hidden="true">{routeGlyphs[route.id]}</span><span>{route.label}</span></a>)}
      </nav>
      <div className="sidebar-footer"><span className="status-dot" />Connected to EnvFix</div>
    </aside>
    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumb">Workspace <span>/</span> {currentRoute.label}</div>
        <div className="account-controls">
          <label className="workspace-picker"><span className="sr-only">Active workspace</span><select aria-label="Active workspace" value={activeWorkspace} onChange={(event) => setActiveWorkspace(event.target.value)}>{workspaces.map((workspace) => <option key={workspace.id} value={workspace.id}>{workspace.name} · {workspace.role}</option>)}</select></label>
          <span className="account-email">{user?.email}</span>
          <button className="signout-button" onClick={() => void signOut()} disabled={busy}>Sign out</button>
        </div>
      </header>
      <section className="page" aria-live="polite">
        <div className="eyebrow">{activeRoute === "overview" ? "YOUR WORKSPACE" : "WORKSPACE / " + currentRoute.label.toUpperCase()}</div>
        <h1>{activeRoute === "overview" ? "Good to have you back, " + (user?.full_name?.split(" ")[0] || "there") + "." : currentRoute.label}</h1>
        <p className="lead">{activeRoute === "overview" ? "Bring your AI tools, projects and repeatable work together in one clear place." : currentRoute.description}</p>
        {notice && <p className="auth-notice" role="status">{notice}</p>}
        {activeRoute === "overview" ? <div className="section">
          <div className="welcome-panel">
            <div className="welcome-copy"><span className="welcome-kicker">A GOOD PLACE TO START</span><h2>What would you like to work on?</h2><p>Connect an AI model, ask a question, or give an agent a task. EnvFix keeps the work and its context together.</p></div>
            <div className="welcome-orbit" aria-hidden="true"><span className="orbit-core">E</span><i /><b /><em /></div>
          </div>
          <div className="quick-start-grid">
            <a className="quick-start-card" href={hashForRoute("models")}><span className="quick-start-icon">◇</span><span className="quick-start-step">01 · CONNECT</span><strong>Connect an AI model</strong><small>Bring a provider or local model into your workspace.</small><span className="quick-start-link">Set up models →</span></a>
            <a className="quick-start-card" href={hashForRoute("chat")}><span className="quick-start-icon">◌</span><span className="quick-start-step">02 · EXPLORE</span><strong>Start a conversation</strong><small>Choose a connected model and work through an idea.</small><span className="quick-start-link">Open AI chat →</span></a>
            <a className="quick-start-card" href={hashForRoute("agents")}><span className="quick-start-icon">↗</span><span className="quick-start-step">03 · BUILD</span><strong>Delegate a task</strong><small>Let an agent plan, work and show you its progress.</small><span className="quick-start-link">Explore agents →</span></a>
          </div>
          <div className="section-heading overview-summary-heading"><div><h2>Workspace at a glance</h2><p>A live summary of activity recorded by EnvFix.</p></div></div>
          <div className="stats-grid">
            <article className="stat-card"><span>Teams</span><strong>{overview?.totals?.teams ?? "—"}</strong><small>Teams in your workspace</small></article>
            <article className="stat-card"><span>Activity events</span><strong>{overview?.totals?.events ?? "—"}</strong><small>Actions recorded in this workspace</small></article>
            <article className="stat-card"><span>Successful fixes</span><strong>{overview?.totals?.fixes_successful ?? "—"}</strong><small>Fixes marked successful</small></article>
          </div>
          <div className="workspace-list">{workspaces.map((workspace) => <article className="feature-card" key={workspace.id}><h3>{workspace.name}</h3><p>Role: {workspace.role} · {workspace.teams?.length ?? 0} team(s)</p></article>)}</div>
          {!workspaces.length && <p className="muted">No workspaces are currently associated with this account.</p>}
        </div> : activeRoute === "chat" ? <ChatWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} /> : activeRoute === "agents" ? <AgentsWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} /> : activeRoute === "skills" ? <SkillsWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} /> : activeRoute === "projects" ? <ProjectsWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} /> : activeRoute === "models" ? <ModelsWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} role={workspaces.find(w => String(w.id) === activeWorkspace)?.role ?? "member"} /> : activeRoute === "tools" ? <GovernanceWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} section="tools" role={workspaces.find(w => String(w.id) === activeWorkspace)?.role ?? "member"} onWorkspaceCreated={() => loadWorkspace()} /> : activeRoute === "evaluations" ? <GovernanceWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} section="evaluations" role={workspaces.find(w => String(w.id) === activeWorkspace)?.role ?? "member"} onWorkspaceCreated={() => loadWorkspace()} /> : activeRoute === "settings" ? <GovernanceWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} section="settings" role={workspaces.find(w => String(w.id) === activeWorkspace)?.role ?? "member"} onWorkspaceCreated={() => loadWorkspace()} /> : activeRoute === "workflows" ? <WorkflowsWorkspace key={activeWorkspace} auth={client} workspaceId={activeWorkspace} role={workspaces.find(w => String(w.id) === activeWorkspace)?.role ?? "member"} /> : <div className="feature-placeholder"><div className="placeholder-icon">✳</div><h2>{currentRoute.label} is ready for its feature migration</h2><p>{currentRoute.purpose}</p><p className="muted">The existing production feature remains available in the current EnvFix application.</p><a className="back-link" href={hashForRoute("overview")}>← Back to overview</a></div>}
      </section>
    </main>
  </div>;
}
