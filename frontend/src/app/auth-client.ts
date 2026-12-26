export interface AuthUser { id: number; email: string; full_name: string; email_verified?: boolean }
export interface WorkspaceMembership { id: number; name: string; role: string }
export interface AuthSession { access_token: string; token_type: "bearer"; expires_in: number; user: AuthUser; workspace?: WorkspaceMembership; workspaces?: WorkspaceMembership[] }
export interface WorkspaceOverview {
  totals?: { teams?: number; events?: number; fixes_successful?: number };
  workspaces?: Array<WorkspaceMembership & { teams?: Array<{ id: number; name: string; events?: number; fixes_successful?: number }> }>;
}
export interface AuthStorage { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }
export type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

export function resolveApiBase(configured: string | null | undefined, hostname: string, origin: string): string {
  const localHosts = ["localhost", "127.0.0.1", "::1"];
  const candidate = configured?.trim() || (localHosts.includes(hostname) ? "http://127.0.0.1:8000" : origin);
  let parsed: URL;
  try { parsed = new URL(candidate, origin); } catch { throw new Error("Invalid EnvFix API base configuration."); }
  const isLoopback = localHosts.includes(parsed.hostname);
  if (parsed.username || parsed.password || parsed.search || parsed.hash || parsed.pathname !== "/")
    throw new Error("Invalid EnvFix API base configuration. Use an origin only, without credentials, path, query or fragment.");
  if (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && isLoopback))
    throw new Error("EnvFix requires HTTPS for remote API connections.");
  return parsed.origin;
}

export class AuthClient {
  private readonly storageKey = "envfix_token";
  constructor(private readonly apiBase: string, private readonly storage: AuthStorage, private readonly fetcher: FetchLike = (input, init) => globalThis.fetch(input, init)) {}
  get token(): string | null { return this.storage.getItem(this.storageKey); }
  private setToken(token: string | null): void {
    if (token) this.storage.setItem(this.storageKey, token);
    else this.storage.removeItem(this.storageKey);
  }
  async streamRequest(path: string, options: RequestInit = {}): Promise<Response> {
    if (!this.apiBase) throw new Error("EnvFix API is not configured. Set the envfix-api-base meta tag for this deployment.");
    const headers = new Headers(options.headers);
    if (!(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    headers.set("Accept", "text/event-stream");
    if (this.token) headers.set("Authorization", "Bearer " + this.token);
    const response = await this.fetcher(this.apiBase + path, { ...options, headers });
    if (!response.ok) {
      const data: unknown = await response.json().catch(() => ({ detail: "Request failed" }));
      if (response.status === 401) this.setToken(null);
      const detail = typeof data === "object" && data !== null && "detail" in data ? String((data as { detail: unknown }).detail) : "Request failed";
      throw new Error(detail);
    }
    if (!response.body) throw new Error("The server did not provide a readable response stream.");
    return response;
  }
  async request<T>(path: string, options: RequestInit = {}, authenticated = true): Promise<T> {
    if (!this.apiBase) throw new Error("EnvFix API is not configured. Set the envfix-api-base meta tag for this deployment.");
    const headers = new Headers(options.headers);
    if (!(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (authenticated && this.token) headers.set("Authorization", "Bearer " + this.token);
    const response = await this.fetcher(this.apiBase + path, { ...options, headers });
    const data: unknown = await response.json().catch(() => ({ detail: "Unexpected server response" }));
    if (!response.ok) {
      if (response.status === 401 && authenticated) this.setToken(null);
      const detail = typeof data === "object" && data !== null && "detail" in data ? String((data as { detail: unknown }).detail) : "Request failed";
      throw new Error(detail);
    }
    return data as T;
  }
  async login(email: string, password: string): Promise<AuthSession | { verification_required: true; message: string }> {
    const result = await this.request<AuthSession | { verification_required: true; message: string }>("/auth/login", { method: "POST", body: JSON.stringify({ email: email.trim(), password }) }, false);
    if ("access_token" in result) this.setToken(result.access_token);
    return result;
  }
  async register(input: { full_name: string; email: string; password: string; workspace_name: string }): Promise<AuthSession | { verification_required: true; message: string }> {
    const result = await this.request<AuthSession | { verification_required: true; message: string }>("/auth/register", { method: "POST", body: JSON.stringify({ ...input, email: input.email.trim() }) }, false);
    if ("access_token" in result) this.setToken(result.access_token);
    return result;
  }
  me(): Promise<{ user: AuthUser; workspaces: WorkspaceMembership[] }> { return this.request("/auth/me"); }
  overview(): Promise<WorkspaceOverview> { return this.request("/auth/overview"); }
  forgotPassword(email: string): Promise<{ message: string }> { return this.request("/auth/password/forgot", { method: "POST", body: JSON.stringify({ email: email.trim() }) }, false); }
  resetPassword(token: string, newPassword: string): Promise<{ message: string }> { return this.request("/auth/password/reset", { method: "POST", body: JSON.stringify({ token, new_password: newPassword }) }, false); }
  verifyEmail(token: string): Promise<{ message: string }> { return this.request("/auth/verify-email?token=" + encodeURIComponent(token), {}, false); }
  acceptInvitation(token: string): Promise<{ message?: string }> { return this.request("/auth/invitations/accept", { method: "POST", body: JSON.stringify({ token }) }); }
  async logout(): Promise<void> { try { if (this.token) await this.request("/auth/logout", { method: "POST" }); } finally { this.setToken(null); } }
  clearSession(): void { this.setToken(null); }
}
