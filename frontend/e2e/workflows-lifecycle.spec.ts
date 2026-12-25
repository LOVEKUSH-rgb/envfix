import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };
const workflow = {
  id: "workflow-1", workspace_id: 41, created_by_user_id: 7, name: "Release research",
  description: "Prepare reviewed release research.", goal: "Prepare release notes and wait for approval before publishing.",
  provider_connection_id: "provider-1", skill_package_id: null, model_override: null,
  free_only: true, budget_limit_usd: 0.05, max_steps: 8, orchestration_enabled: false,
  memory_enabled: false, enabled: true, created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:00:00Z",
};
const graph = {
  version: 1,
  nodes: [
    { id: "trigger", type: "trigger.manual", label: "Manual trigger", config: {} },
    { id: "agent", type: "agent.execute", label: "Run agent", config: { instruction: "Prepare release notes." } },
  ],
  edges: [{ source: "trigger", target: "agent", label: "" }],
};
const metrics = {
  window_days: 30, window_start: "2026-11-25T00:00:00Z", generated_at: "2026-12-25T10:00:00Z",
  total_runs: 1, sampled_runs: 1, truncated: false, status_counts: { queued: 1 },
  terminal_runs: 0, successful_runs: 0, failed_runs: 0, cancelled_runs: 0, success_rate: null,
  average_duration_seconds: null, total_attempts: 1, open_dead_letters: 0, event_counts: { "task.queued": 1 },
};

async function signIn(page: Page, role = "owner") {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Welcome, Test Developer." })).toBeVisible();
  return role;
}

test("workflow owner can create, graph, run, schedule and secure a webhook-triggered workflow", async ({ page }) => {
  let exists = false;
  let graphRevision = 1;
  let schedule: Record<string, unknown> | null = null;
  let webhook: Record<string, unknown> | null = null;
  let runCount = 0;
  let runHistoryReads = 0;
  let runHistoryReadsAtRun = 0;
  let latestRunHistoryPayload: unknown = null;
  let createPayload: Record<string, unknown> | null = null;
  let graphPayload: Record<string, unknown> | null = null;
  let graphLoadPending = false;
  let releaseGraphLoad!: () => void;
  const graphLoadGate = new Promise<void>(resolve => { releaseGraphLoad = resolve; });
  let schedulePayload: Record<string, unknown> | null = null;
  let webhookPayload: Record<string, unknown> | null = null;

  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/api/workspaces/41/providers" && method === "GET") return json([{ id: "provider-1", provider: "openrouter", label: "Free test provider", default_model: "test/free", input_cost_per_million_usd: 0, output_cost_per_million_usd: 0, key_hint: "test…key", is_enabled: true, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z" }]);
    if (path === "/api/workspaces/41/skills" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/tasks/dead-letters" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/workflows" && method === "GET") return json(exists ? [workflow] : []);
    if (path === "/api/workspaces/41/workflows" && method === "POST") {
      createPayload = route.request().postDataJSON(); exists = true; return json(workflow, 201);
    }
    if (path === "/api/workspaces/41/workflows/workflow-1" && method === "PATCH") return json(workflow);
    if (path === "/api/workspaces/41/workflows/workflow-1/graph" && method === "GET") { graphLoadPending = true; await graphLoadGate; return json({ workflow_id: "workflow-1", revision: graphRevision, graph }); }
    if (path === "/api/workspaces/41/workflows/workflow-1/graph" && method === "PUT") {
      graphPayload = route.request().postDataJSON(); graphRevision += 1;
      return json({ workflow_id: "workflow-1", revision: graphRevision, graph: graphPayload.graph });
    }
    if (path === "/api/workspaces/41/workflows/workflow-1/runs" && method === "GET") { runHistoryReads += 1; latestRunHistoryPayload = runCount ? [{
      id: "run-1", workflow_id: "workflow-1", workspace_id: 41, created_by_user_id: 7,
      task_id: "task-1", idempotency_key: "browser-run-key", status: "queued",
      error_summary: null, created_at: "2026-12-25T10:05:00Z", completed_at: null,
      task: { id: "task-1", status: "queued", result: null, error_summary: null, created_at: "2026-12-25T10:05:00Z", completed_at: null, events: [{ id: 1, event_type: "task.queued", message: "Workflow task queued.", payload: {}, created_at: "2026-12-25T10:05:00Z" }] },
    }] : []; return json(latestRunHistoryPayload); }
    if (path === "/api/workspaces/41/workflows/workflow-1/runs" && method === "POST") {
      runCount += 1; runHistoryReadsAtRun = runHistoryReads; return json({ id: "run-1", workflow_id: "workflow-1", workspace_id: 41, created_by_user_id: 7, task_id: "task-1", idempotency_key: route.request().headers()["idempotency-key"], status: "queued", error_summary: null, created_at: "2026-12-25T10:05:00Z", completed_at: null }, 201);
    }
    if (path === "/api/workspaces/41/workflows/workflow-1/schedule" && method === "GET") return json(schedule);
    if (path === "/api/workspaces/41/workflows/workflow-1/schedule" && method === "PUT") {
      schedulePayload = route.request().postDataJSON(); schedule = { id: "schedule-1", workflow_id: "workflow-1", workspace_id: 41, interval_minutes: schedulePayload.interval_minutes, enabled: schedulePayload.enabled, next_run_at: "2026-12-25T11:00:00Z", last_run_at: null, created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:00:00Z" }; return json(schedule);
    }
    if (path === "/api/workspaces/41/workflows/workflow-1/webhooks" && method === "GET") return json(webhook ? [webhook] : []);
    if (path === "/api/workspaces/41/workflows/workflow-1/webhooks" && method === "POST") {
      webhookPayload = route.request().postDataJSON();
      webhook = { id: "hook-1", workflow_id: "workflow-1", workspace_id: 41, name: "GitHub events", event_types: ["push", "release.published"], enabled: true, created_at: "2026-12-25T10:06:00Z", updated_at: "2026-12-25T10:06:00Z" };
      return json({ ...webhook, secret: "one-time-webhook-secret-fixture", delivery_url: "https://app.envfix.test/webhooks/hook-1" }, 201);
    }
    if (path === "/api/workspaces/41/workflows/workflow-1/webhooks/hook-1/deliveries" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/workflows/workflow-1/metrics" && method === "GET") return json(metrics);
    return json({ detail: "Unexpected workflow fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Workflows", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Reusable agent workflows" })).toBeVisible();
  await expect(page.getByText("No saved workflows yet.", { exact: false })).toBeVisible();
  await expect(page.getByLabel("Provider connection")).toHaveValue("provider-1");

  await page.getByLabel("Name").fill("Release research");
  await page.getByLabel("Description").fill("Prepare reviewed release research.");
  await page.getByLabel("Agent goal").fill("Prepare release notes and wait for approval before publishing.");
  await page.getByLabel("Require verified OpenRouter free-only routing").check();
  await page.getByRole("button", { name: "Save workflow" }).click();
  await expect.poll(async () => (await page.locator(".wf-success").count()) + (await page.locator(".wf-error").count())).toBe(1);
  const creationError = (await page.locator(".wf-error").count()) > 0 ? await page.locator(".wf-error").first().textContent() : null;
  expect(creationError, "workflow creation should complete without a UI/API error").toBeNull();
  await expect(page.getByText("Reusable workflow saved.", { exact: true })).toBeVisible();
  expect(createPayload).toMatchObject({ name: "Release research", provider_connection_id: "provider-1", free_only: true, max_steps: 8 });

  await expect(page.getByRole("heading", { name: "Visual workflow graph" })).toBeVisible();
  await expect.poll(() => graphLoadPending).toBe(true);
  await expect(page.getByRole("button", { name: "Save graph definition" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "＋ Approval gate" })).toBeDisabled();
  await expect(page.getByText("Loading workflow graph… Editing is temporarily disabled.", { exact: true })).toBeVisible();
  releaseGraphLoad();
  await expect(page.getByRole("button", { name: "Save graph definition" })).toBeEnabled();
  await page.getByRole("button", { name: "＋ Approval gate" }).click();
  await page.getByRole("button", { name: "Save graph definition" }).click();
  await expect(page.getByText("Graph definition saved.", { exact: true })).toBeVisible();
  expect(graphPayload).toMatchObject({ revision: 1, graph: { nodes: expect.arrayContaining([expect.objectContaining({ type: "approval" })]) } });

  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.getByText("Workflow queued as a durable agent task.", { exact: true })).toBeVisible();
  expect(runCount).toBe(1);
  await expect.poll(() => runHistoryReads).toBeGreaterThan(runHistoryReadsAtRun);
  await page.getByRole("button", { name: "Refresh runs" }).click();
  await expect.poll(() => runHistoryReads).toBeGreaterThan(runHistoryReadsAtRun + 1);
  expect(latestRunHistoryPayload, "the run-history endpoint fixture should return the task event").toMatchObject([{ task: { events: [{ message: "Workflow task queued." }] } }]);
  await page.locator(".wf-run summary").first().click();
  const renderedRunHistory = await page.locator(".wf-run").first().innerText();
  expect(renderedRunHistory, "run-history UI should render the task event returned by its API").toContain("Workflow task queued.");

  await page.getByLabel("Repeat every (minutes)").fill("30");
  await page.getByRole("button", { name: "Enable schedule" }).click();
  await expect(page.getByText("Recurring schedule saved.", { exact: true })).toBeVisible();
  expect(schedulePayload).toEqual({ interval_minutes: 30, enabled: true });
  await expect(page.getByText("Status: Active", { exact: false })).toBeVisible();

  await page.getByLabel("Subscription name").fill("GitHub events");
  await page.getByLabel("Allowed event types (comma-separated)").fill("push, release.published");
  await page.getByRole("button", { name: "Create webhook subscription" }).click();
  await expect.poll(async () => (await page.locator(".wf-success").count()) + (await page.locator(".wf-error").count())).toBe(1);
  const webhookActionError = (await page.locator(".wf-error").count()) > 0 ? await page.locator(".wf-error").first().textContent() : null;
  expect(webhookActionError, "webhook creation and its follow-up refresh should complete without a UI/API error").toBeNull();
  expect(webhookPayload).toEqual({ name: "GitHub events", event_types: ["push", "release.published"], enabled: true });
  await expect(page.getByText("Webhook subscription created. Copy its secret now; it will not be shown again.", { exact: true })).toBeVisible();
  await expect(page.getByText("one-time-webhook-secret-fixture", { exact: true })).toBeVisible();
  await expect(page.getByText("Recent deliveries", { exact: true })).toHaveCount(0);
});

test("regular workspace members can inspect workflows but cannot create, run, schedule or edit graphs", async ({ page }) => {
  const adminMutations: string[] = [];
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "member" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/api/workspaces/41/providers" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/skills" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/workflows" && method === "GET") return json([workflow]);
    if (path === "/api/workspaces/41/workflows/workflow-1/graph" && method === "GET") return json({ workflow_id: "workflow-1", revision: 1, graph });
    if (path === "/api/workspaces/41/workflows/workflow-1/schedule" && method === "GET") return json(null);
    if (path === "/api/workspaces/41/workflows/workflow-1/webhooks" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/workflows/workflow-1/runs" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/workflows/workflow-1/metrics" && method === "GET") return json(metrics);
    if (method !== "GET") adminMutations.push(method + " " + path);
    return json({ detail: "Unexpected member workflow fixture request: " + method + " " + path }, 500);
  });

  await signIn(page, "member");
  await page.getByRole("link", { name: "Workflows", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Reusable agent workflows" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run now" })).toBeDisabled();
  await expect(page.getByRole("heading", { name: "Create a reusable workflow" })).toBeVisible();
  await expect(page.getByText("Only workspace owners and admins can create, disable or run workflows.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "＋ Agent step" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save graph definition" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Enable schedule" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Create webhook subscription" })).toHaveCount(0);
  expect(adminMutations).toEqual([]);
});
