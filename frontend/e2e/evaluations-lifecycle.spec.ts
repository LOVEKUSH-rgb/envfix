import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
}

function providers() {
  return [
    { id: "conn-openai", workspace_id: 41, provider: "openai", label: "OpenAI QA", default_model: "gpt-4o-mini", input_cost_per_million_usd: 0.15, output_cost_per_million_usd: 0.6, key_hint: "…1234", is_enabled: true, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z" },
    { id: "conn-anthropic", workspace_id: 41, provider: "anthropic", label: "Anthropic QA", default_model: "claude-3-5-haiku", input_cost_per_million_usd: 0.8, output_cost_per_million_usd: 4, key_hint: "…5678", is_enabled: true, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z" },
    { id: "conn-groq", workspace_id: 41, provider: "groq", label: "Disabled Groq", default_model: "llama-test", input_cost_per_million_usd: 0, output_cost_per_million_usd: 0, key_hint: "…9012", is_enabled: false, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z" },
    { id: "conn-gemini", workspace_id: 41, provider: "gemini", label: "Gemini QA", default_model: "gemini-flash", input_cost_per_million_usd: null, output_cost_per_million_usd: null, key_hint: "…3456", is_enabled: true, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z" },
  ];
}

test("admins can run a bounded evaluation and inspect deterministic partial results without real provider calls", async ({ page }) => {
  let evaluationPosts = 0;
  let submitted: Record<string, unknown> | null = null;
  let history: any[] = [];
  const providerCalls: string[] = [];
  page.on("request", request => {
    if (/api\.openai\.com|api\.anthropic\.com|api\.groq\.com|generativelanguage\.googleapis\.com/.test(request.url())) providerCalls.push(request.url());
  });

  const run = {
    id: "evaluation-1", workspace_id: 41, status: "completed_with_errors",
    connection_ids: ["conn-openai", "conn-anthropic"],
    suite: [{ id: "case-1", prompt: "Return a short JSON status.", expected_contains: ["evaluation successful"], require_json: true }],
    results: [
      { connection_id: "conn-openai", provider: "openai", model: "gpt-4o-mini", case_id: "case-1", status: "succeeded", output: '{"message":"evaluation successful"}', prompt_tokens: 20, completion_tokens: 10, estimated_cost_usd: 0.0002, score: 1, checks: { expected_contains: [{ text: "evaluation successful", passed: true }], json_valid: true }, manual_review_required: true },
      { connection_id: "conn-anthropic", provider: "anthropic", model: "claude-3-5-haiku", case_id: "case-1", status: "failed", error: "Provider rate limit.", estimated_cost_usd: null, score: null },
    ],
    max_cost_usd: 0.02, estimated_cost_usd: 0.004, actual_estimated_cost_usd: null,
    cost_estimates_complete: false, created_at: "2026-12-25T10:00:00Z",
    completed_at: "2026-12-25T10:00:05Z",
    scoring_note: "Only deterministic text/JSON checks are scored; manual semantic review is required.",
  };

  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/api/workspaces/41/providers" && method === "GET") return json(providers());
    if (path === "/api/workspaces/41/model-evaluations" && method === "GET") return json(history);
    if (path === "/api/workspaces/41/model-evaluations" && method === "POST") {
      evaluationPosts += 1;
      submitted = route.request().postDataJSON();
      expect(submitted).toMatchObject({
        connection_ids: ["conn-openai", "conn-anthropic"],
        cases: [{ id: "case-1", prompt: "Return a short JSON status.", expected_contains: ["evaluation successful"], require_json: true }],
        max_cost_usd: 0.02,
        max_output_tokens: 256,
      });
      history = [run];
      return json(run, 201);
    }
    return json({ detail: "Unexpected evaluation fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Evaluations", exact: true }).click();
  await expect(page.locator(".gov-heading h2")).toHaveText("Evaluations");
  await expect(page.getByText("Evaluations call selected providers and may incur real charges.", { exact: false })).toBeVisible();
  await expect(page.locator(".gov-connections")).toContainText("Pricing unknown");
  await expect(page.locator(".gov-connections input[type='checkbox']")).toHaveCount(3);

  await page.locator(".gov-connections input[type='checkbox']").nth(0).check();
  await page.locator(".gov-connections input[type='checkbox']").nth(1).check();
  await page.getByLabel("Test prompt").fill("Return a short JSON status.");
  await page.getByLabel("Expected text (one phrase per line)").fill("evaluation successful");
  await page.getByLabel("Require valid JSON output").check();
  await page.getByLabel("Maximum estimated spend (USD)").fill("0.02");
  await page.getByLabel("Max output tokens per call").fill("256");
  await page.getByRole("button", { name: "Run budget-capped evaluation" }).click();

  await expect(page.getByRole("status")).toContainText("Evaluation completed.");
  expect(evaluationPosts).toBe(1);
  expect(submitted).not.toBeNull();
  await expect(page.locator(".gov-run-detail")).toBeVisible();
  await expect(page.locator(".gov-run-toggle")).toContainText("1/2 calls");
  await expect(page.locator(".gov-run-toggle")).toContainText("Unknown");
  await expect(page.locator(".gov-run-detail")).toContainText("evaluation successful");
  await expect(page.locator(".gov-run-detail")).toContainText("Valid JSON");
  await expect(page.locator(".gov-run-detail")).toContainText("Provider rate limit.");
  await expect(page.locator(".gov-run-detail")).toContainText("manual semantic review required");
  expect(providerCalls).toEqual([]);
});

test("regular members can inspect evaluation history but cannot submit model evaluations", async ({ page }) => {
  let evaluationPosts = 0;
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "member" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/api/workspaces/41/providers") return json(providers());
    if (path === "/api/workspaces/41/model-evaluations" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/model-evaluations" && method === "POST") { evaluationPosts += 1; return json({ detail: "Admin only." }); }
    return json({ detail: "Unexpected member evaluation fixture request: " + method + " " + path });
  });

  await signIn(page);
  await page.getByRole("link", { name: "Evaluations", exact: true }).click();
  await expect(page.locator(".gov-heading h2")).toHaveText("Evaluations");
  await expect(page.getByText("Model evaluation runs require a workspace owner or admin.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run budget-capped evaluation" })).toHaveCount(0);
  expect(evaluationPosts).toBe(0);
});
