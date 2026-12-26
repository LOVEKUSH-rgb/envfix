import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };
const workspaces = [
  { id: 41, name: "First workspace", role: "owner", teams: [] },
  { id: 42, name: "Second workspace", role: "owner", teams: [] },
];

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
}

test("late chat catalog and history responses cannot overwrite a newly selected workspace", async ({ page }) => {
  const requests: string[] = [];
  const lateResponses: string[] = [];
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces });
    if (path === "/auth/me") return json({ user, workspaces: workspaces.map(({ teams: _teams, ...item }) => item) });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces });
    const workspaceMatch = path.match(/^\/api\/workspaces\/(41|42)\/(models\/catalog|chat\/conversations)$/);
    if (workspaceMatch && method === "GET") {
      const workspace = workspaceMatch[1], resource = workspaceMatch[2];
      requests.push(workspace + ":" + resource);
      if (workspace === "41") {
        await new Promise(resolve => setTimeout(resolve, 900));
        lateResponses.push(resource);
      }
      if (resource === "models/catalog") return json({ models: [{
        provider: "openrouter", connection_id: "connection-" + workspace,
        connection_label: workspace === "41" ? "First connection" : "Second connection",
        model_id: workspace === "41" ? "first/model" : "second/model",
        name: workspace === "41" ? "First workspace model" : "Second workspace model",
        availability: "available", pricing_status: "configured", free_tier_status: "not_free",
      }], warnings: [] });
      return json({ items: [{
        id: "conversation-" + workspace,
        title: workspace === "41" ? "First workspace conversation" : "Second workspace conversation",
        model_source: "cloud", model: workspace === "41" ? "first/model" : "second/model",
        connection_id: "connection-" + workspace, local_agent_id: null,
        message_count: 1, last_message: "Workspace-scoped history fixture.",
      }] });
    }
    return json({ detail: "Unexpected chat lifecycle fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await expect.poll(() => requests.filter(value => value.startsWith("41:")).length).toBeGreaterThanOrEqual(2);
  await page.getByLabel("Active workspace").selectOption("42");
  await expect(page.getByLabel("Active workspace")).toHaveValue("42");
  await expect(page.getByLabel("Model")).toContainText("Second workspace model");
  await expect(page.locator(".chat-history-open").filter({ hasText: "Second workspace conversation" })).toBeVisible();

  const firstWorkspaceRequestCount = requests.filter(value => value.startsWith("41:")).length;
  await expect.poll(() => lateResponses.length).toBe(firstWorkspaceRequestCount);
  await expect(page.getByLabel("Model")).toContainText("Second workspace model");
  await expect(page.getByLabel("Model")).not.toContainText("First workspace model");
  await expect(page.locator(".chat-history-open").filter({ hasText: "First workspace conversation" })).toHaveCount(0);
});
