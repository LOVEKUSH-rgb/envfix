import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };
const provider = {
  id: "provider-1", workspace_id: 41, provider: "openrouter", label: "Free test provider",
  default_model: "openrouter/free", input_cost_per_million_usd: null, output_cost_per_million_usd: null,
  key_hint: "••••test", is_enabled: true, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z",
};
const device = {
  id: "device-1", name: "Developer laptop", platform: "windows", status: "online", online: true,
  last_seen_at: "2026-12-25T10:00:00Z", ollama_reachable: true, models: ["llama3.2:latest"],
  agent_version: "1.0.0", created_at: "2026-12-25T09:00:00Z", ollama_inference_enabled: false,
};

async function setup(page: Page, role: "owner" | "member", onRequest?: (method: string, path: string) => void) {
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    onRequest?.(method, path);
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({
      access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user,
      workspaces: [{ id: 41, name: "Test workspace", role, teams: [] }],
    });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role, teams: [] }] });
    if (path === "/api/workspaces/41/providers" && method === "GET") return json([provider]);
    if (path === "/api/workspaces/41/models/catalog") return json({
      workspace_id: 41, refreshed_at: "2026-12-25T10:00:00Z", count: 1, models: [{
        provider: "openrouter", connection_id: "provider-1", connection_label: provider.label,
        model_id: "openrouter/free", name: "OpenRouter Free", availability: "available",
        pricing_status: "verified_zero_price", input_cost_per_million_usd: 0, output_cost_per_million_usd: 0,
        free_tier_status: "free", automatic_free_routing: true,
        capabilities: { text: true, vision: null, tools: null, structured_output: null, context_length: null },
        source: "live_catalog",
      }], warnings: [], capability_note: "Unknown capabilities stay unknown.", pricing_note: "Only verified zero-price models are free.",
    });
    if (path === "/api/workspaces/41/models/usage") return json({
      items: [], total_tokens: 0, estimated_cost_usd: 0, cost_estimates_complete: true, returned: 0,
      period: { days: 30, since: "2026-11-25T00:00:00Z", until: "2026-12-25T00:00:00Z", request_count: 0, total_tokens: 0, estimated_cost_usd: 0, priced_requests: 0, unpriced_requests: 0, cost_estimates_complete: true },
      daily: [], providers: [],
    });
    if (path === "/local-agents/workspaces/41" && method === "GET") return json({ items: [device] });
    if (path === "/api/workspaces/41/providers/provider-1/test" && method === "POST") return json({
      connection_id: "provider-1", provider: "openrouter", status: "healthy", credential_valid: true,
      default_model: "openrouter/free", default_model_available: true, model_count: 42, latency_ms: 125,
      checked_at: "2026-12-25T10:00:00Z", uses_model_tokens: false,
      message: "Credentials accepted. No generation tokens were used.",
    });
    if (path === "/local-agents/workspaces/41/pairing-codes" && method === "POST") return json({
      pairing_code: "PAIR-ONLY-FOR-THIS-TEST", expires_at: "2026-12-25T10:10:00Z",
      workspace_id: 41, instructions: "Run envfix-agent pair on your computer.",
    }, 201);
    return json({ detail: "Unexpected Models fixture request: " + method + " " + path }, 500);
  });
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
  await page.getByRole("link", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Model hub" })).toBeVisible();
}

test("Models owner can test credentials without generation and create a one-time local pairing code", async ({ page }) => {
  const requests: string[] = [];
  await setup(page, "owner", (method, path) => requests.push(method + " " + path));
  await expect(page.getByText("Free test provider", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Credentials accepted. No generation tokens were used." })).toBeVisible();
  await expect(page.getByText("42 models · 125 ms · no generation tokens", { exact: true })).toBeVisible();
  expect(requests).toContain("POST /api/workspaces/41/providers/provider-1/test");
  expect(requests.some(item => item.includes("/models/generate"))).toBe(false);

  await page.getByRole("button", { name: "Local devices" }).click();
  await expect(page.getByRole("heading", { name: "Pair a computer" })).toBeVisible();
  await page.getByLabel("Device label").fill("Test laptop");
  await page.getByRole("button", { name: "Generate one-time pairing code" }).click();
  await expect(page.getByText("PAIR-ONLY-FOR-THIS-TEST", { exact: true })).toBeVisible();
  expect(requests).toContain("POST /local-agents/workspaces/41/pairing-codes");
});

test("Models member can inspect catalog and devices but receives no provider or device administration controls", async ({ page }) => {
  const requests: string[] = [];
  await setup(page, "member", (method, path) => requests.push(method + " " + path));
  await expect(page.getByText("Only workspace owners/admins can test, enable, disable, delete or add provider connections.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Test connection" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Add provider connection" })).toHaveCount(0);
  await page.getByRole("button", { name: "Local devices" }).click();
  await expect(page.getByText("Developer laptop", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pair a computer" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Enable inference" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Revoke device" })).toHaveCount(0);
  const adminMutation = /^(POST|PATCH|DELETE) \/(api\/workspaces\/41\/providers|local-agents\/workspaces\/41)(\/|$)/;
  expect(requests.some(item => adminMutation.test(item))).toBe(false);
});
