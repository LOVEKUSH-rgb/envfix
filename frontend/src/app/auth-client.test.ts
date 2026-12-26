import { describe, expect, it, vi } from "vitest";
import { AuthClient, resolveApiBase, type AuthStorage, type FetchLike } from "./auth-client";
function storage(): AuthStorage {
  const values = new Map<string, string>();
  return { getItem: (key) => values.get(key) ?? null, setItem: (key, value) => { values.set(key, value); }, removeItem: (key) => { values.delete(key); } };
}
function response(body: unknown, status = 200): Response { return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }); }

describe("API origin validation", () => {
  it("uses loopback defaults only on local hosts", () => {
    expect(resolveApiBase("", "localhost", "http://localhost:5173")).toBe("http://127.0.0.1:8000");
    expect(resolveApiBase("", "app.example.com", "https://app.example.com")).toBe("https://app.example.com");
  });
  it("accepts HTTPS origins and rejects unsafe remote origins", () => {
    expect(resolveApiBase("https://api.example.com/", "app.example.com", "https://app.example.com")).toBe("https://api.example.com");
    for (const value of ["https://user:pass@example.com", "https://api.example.com/path", "https://api.example.com/?x=1", "http://api.example.com"])
      expect(() => resolveApiBase(value, "app.example.com", "https://app.example.com")).toThrow();
  });
});
describe("AuthClient", () => {
  it("stores a successful login token and sends it as a bearer token", async () => {
    const saved = storage();
    const fetcher = vi.fn<FetchLike>()
      .mockResolvedValueOnce(response({ access_token: "opaque-session", token_type: "bearer", expires_in: 86400, user: { id: 7, email: "dev@example.com", full_name: "Dev" }, workspaces: [] }))
      .mockResolvedValueOnce(response({ user: { id: 7 }, workspaces: [] }));
    const client = new AuthClient("https://api.example.com", saved, fetcher);
    await client.login(" dev@example.com ", "password");
    await client.me();
    expect(saved.getItem("envfix_token")).toBe("opaque-session");
    expect(new Headers(fetcher.mock.calls[1][1]?.headers).get("Authorization")).toBe("Bearer opaque-session");
  });
  it("does not store a token when registration requires email verification", async () => {
    const saved = storage();
    const client = new AuthClient("https://api.example.com", saved, vi.fn<FetchLike>().mockResolvedValue(response({ verification_required: true, message: "Check your email." })));
    const result = await client.register({ full_name: "Dev User", email: "dev@example.com", password: "long-password", workspace_name: "Dev" });
    expect(result).toHaveProperty("verification_required", true);
    expect(saved.getItem("envfix_token")).toBeNull();
  });
  it("clears revoked sessions after 401", async () => {
    const saved = storage(); saved.setItem("envfix_token", "revoked");
    const client = new AuthClient("https://api.example.com", saved, vi.fn<FetchLike>().mockResolvedValue(response({ detail: "Session revoked" }, 401)));
    await expect(client.me()).rejects.toThrow("Session revoked");
    expect(saved.getItem("envfix_token")).toBeNull();
  });
  it("clears local session even when server logout fails", async () => {
    const saved = storage(); saved.setItem("envfix_token", "session");
    const client = new AuthClient("https://api.example.com", saved, vi.fn<FetchLike>().mockRejectedValue(new Error("offline")));
    await expect(client.logout()).rejects.toThrow("offline");
    expect(saved.getItem("envfix_token")).toBeNull();
  });
  it("sends invitation tokens in the authenticated request body", async () => {
    const saved = storage(); saved.setItem("envfix_token", "private");
    const fetcher = vi.fn<FetchLike>().mockResolvedValue(response({ status: "accepted" }));
    const client = new AuthClient("https://api.example.com", saved, fetcher);
    await client.acceptInvitation("invite-token");
    expect(fetcher.mock.calls[0][0]).toBe("https://api.example.com/auth/invitations/accept");
    expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({ token: "invite-token" });
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer private");
  });
  it("encodes verification tokens and omits bearer auth on public actions", async () => {
    const saved = storage(); saved.setItem("envfix_token", "private");
    const fetcher = vi.fn<FetchLike>().mockResolvedValue(response({ message: "verified" }));
    const client = new AuthClient("https://api.example.com", saved, fetcher);
    await client.verifyEmail("token with/slash");
    expect(fetcher.mock.calls[0][0]).toBe("https://api.example.com/auth/verify-email?token=token%20with%2Fslash");
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).has("Authorization")).toBe(false);
  });
});


describe("authenticated streaming requests", () => {
  it("sends the session bearer token and preserves an AbortSignal", async () => {
    const saved = storage(); saved.setItem("envfix_token", "stream-session");
    const fetcher = vi.fn<FetchLike>().mockResolvedValue(new Response("data: ok\n\n", {
      status: 200, headers: { "Content-Type": "text/event-stream" },
    }));
    const client = new AuthClient("https://api.example.com", saved, fetcher);
    const controller = new AbortController();
    const response = await client.streamRequest("/stream", { method: "POST", signal: controller.signal, body: "{}" });
    expect(response.ok).toBe(true);
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer stream-session");
    expect(fetcher.mock.calls[0][1]?.signal).toBe(controller.signal);
  });
});
