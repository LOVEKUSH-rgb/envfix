import { expect, test, type Page } from "@playwright/test";

const user = {
  id: 7,
  email: "developer@example.test",
  full_name: "Test Developer",
  email_verified: true,
};

function task(id: string, title: string, status: string) {
  return {
    id, title, goal: "Complete a bounded, reviewable task for the workspace.",
    status, workspace_id: 41, provider_connection_id: "provider-1",
    skill_package_id: null, model_override: null, free_only: false,
    context: {}, orchestration_enabled: false, memory_enabled: false, memory_limit: 8,
    memory_query: null, memory_categories: [], budget_limit_usd: null,
    max_steps: 10, max_attempts: 3, attempt_count: status === "failed" ? 3 : 1,
    worker_id: null, lease_expires_at: null, heartbeat_at: null, next_attempt_at: null,
    result: null, error_summary: status === "failed" ? "Worker attempt limit reached." : null,
    created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:05:00Z",
    started_at: "2026-12-25T10:01:00Z", completed_at: null,
    events: [{ id: 1, event_type: "task.queued", message: "Task entered the durable queue.", payload: {}, created_at: "2026-12-25T10:00:00Z" }],
  };
}

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
}

test("Agents supports task creation, evidence review, approvals, cancellation and retry", async ({ page }) => {
  let created = false;
  let taskStatus = "waiting_approval";
  let approvalStatus = "pending";
  let retryCount = 0;
  let cancelCount = 0;
  let createPayload: Record<string, unknown> | null = null;

  const currentTask = () => task("task-1", "Prepare release notes", taskStatus);
  const failedTask = () => task("failed-task", "Recover failed import", retryCount ? "queued" : "failed");

  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({
      status, contentType: "application/json", body: JSON.stringify(body),
    });

    if (path === "/auth/login" && method === "POST") return json({
      access_token: "browser-test-session", token_type: "bearer", expires_in: 3600,
      user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }],
    });
    if (path === "/auth/me") return json({
      user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }],
    });
    if (path === "/auth/overview") return json({
      totals: { teams: 0, events: 0, fixes_successful: 0 },
      workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }],
    });

    if (path === "/api/workspaces/41/providers" && method === "GET") return json([{
      id: "provider-1", provider: "openai", label: "Test OpenAI", default_model: "test-model", is_enabled: true,
    }]);
    if (path === "/api/workspaces/41/skills" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/projects" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/tasks" && method === "GET") {
      return json([...(created ? [currentTask()] : []), failedTask()]);
    }
    if (path === "/api/workspaces/41/tasks" && method === "POST") {
      createPayload = route.request().postDataJSON();
      created = true;
      taskStatus = "waiting_approval";
      return json(currentTask(), 201);
    }
    if (path === "/api/workspaces/41/tasks/failed-task/retry" && method === "POST") {
      retryCount += 1;
      return json({ id: "failed-task", status: "queued", attempt_count: 4 });
    }
    if (path === "/api/workspaces/41/tasks/task-1/approvals/approval-1/decision" && method === "POST") {
      const body = route.request().postDataJSON();
      expect(body).toEqual({ decision: "approve" });
      approvalStatus = "approved";
      taskStatus = "queued";
      return json({ id: "approval-1", status: approvalStatus, task_status: taskStatus });
    }
    if (path === "/api/workspaces/41/tasks/task-1/cancel" && method === "POST") {
      cancelCount += 1;
      taskStatus = "cancelled";
      return json(currentTask());
    }
    if (path === "/api/workspaces/41/tasks/task-1") return json(currentTask());
    if (path === "/api/workspaces/41/tasks/failed-task") return json(failedTask());
    if (path.endsWith("/checkpoints") && method === "GET") {
      return json(path.includes("failed-task") ? [] : [{
        step_key: "draft", step_index: 1, status: "completed",
        output: { summary: "Release notes draft prepared." }, output_digest: "c".repeat(64),
        created_by_attempt: 1, created_at: "2026-12-25T10:02:00Z", updated_at: "2026-12-25T10:02:00Z",
      }]);
    }
    if (path.endsWith("/approvals") && method === "GET") {
      return json(path.includes("task-1") ? [{
        id: "approval-1", step_key: "publish", tool_name: "project.publish",
        arguments: { project_id: "project-1", visibility: "workspace" },
        summary: "Publish the reviewed project update.", status: approvalStatus,
        created_at: "2026-12-25T10:03:00Z", decided_at: approvalStatus === "pending" ? null : "2026-12-25T10:04:00Z",
      }] : []);
    }

    return json({ detail: "Browser fixture: unexpected endpoint " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Agents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Durable AI tasks" })).toBeVisible();

  await page.getByRole("button", { name: /Recover failed import/ }).click();
  await expect(page.getByText("Worker attempt limit reached.", { exact: false })).toBeVisible();
  await expect(page.getByText("Execution timeline (1)", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry failed task" }).click();
  await expect(page.getByRole("status")).toContainText("Failed task requeued.");
  expect(retryCount).toBe(1);

  await page.getByLabel("Task title").fill("Prepare release notes");
  await page.getByLabel("What should the AI accomplish?").fill("Prepare a concise release summary and request approval before publishing.");
  await expect(page.getByLabel("Provider connection")).toHaveValue("provider-1");
  await page.getByRole("button", { name: "Queue AI task" }).click();
  await expect(page.getByRole("status")).toContainText("Task queued.");
  expect(createPayload).toMatchObject({
    title: "Prepare release notes",
    provider_connection_id: "provider-1",
    max_steps: 25,
    free_only: false,
  });

  await page.getByRole("button", { name: /Prepare release notes/ }).click();
  await expect(page.getByText("Human approval requests (1)", { exact: true })).toBeVisible();
  await expect(page.getByText("Publish the reviewed project update.", { exact: true })).toBeVisible();
  await expect(page.getByText("Completed checkpoints (1)", { exact: true })).toBeVisible();
  await expect(page.locator(".agent-checkpoint .agent-output")).toContainText("Release notes draft prepared.");

  await page.getByRole("button", { name: "Approve exact action" }).click();
  await expect(page.getByRole("status")).toContainText("Approval decision recorded.");
  expect(approvalStatus).toBe("approved");
  await expect(page.getByRole("button", { name: "Cancel task" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel task" }).click();
  await expect(page.getByRole("status")).toContainText("Cancellation request submitted.");
  expect(cancelCount).toBe(1);
  expect(taskStatus).toBe("cancelled");
});
