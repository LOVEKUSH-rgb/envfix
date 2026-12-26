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


test("cloud chat streams responses and retries without duplicating the user turn", async ({ page }) => {
  let messageSequence = 0;
  let userMessagePosts = 0;
  let streamAttempts = 0;
  const conversationId = "streaming-conversation";

  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({
      status, contentType: "application/json", body: JSON.stringify(body),
    });
    if (path === "/auth/login" && method === "POST") return json({
      access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces,
    });
    if (path === "/auth/me") return json({ user, workspaces: workspaces.map(({ teams: _teams, ...item }) => item) });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces });
    if (path === "/api/workspaces/41/models/catalog") return json({ models: [{
      provider: "openai", connection_id: "11111111-1111-4111-8111-111111111111",
      connection_label: "OpenAI test", model_id: "gpt-test", name: "GPT test",
      availability: "available", pricing_status: "configured", free_tier_status: "not_free",
    }], warnings: [] });
    if (path === "/api/workspaces/41/chat/conversations" && method === "GET") return json({ items: [] });
    if (path === "/api/workspaces/41/chat/conversations" && method === "POST") return json({
      id: conversationId, title: "New conversation", model_source: "cloud", model: "gpt-test",
      connection_id: "11111111-1111-4111-8111-111111111111", local_agent_id: null,
      message_count: 0, last_message: "", messages: [],
    }, 201);
    if (path === "/api/workspaces/41/chat/conversations/" + conversationId + "/messages" && method === "POST") {
      const payload = route.request().postDataJSON();
      messageSequence += 1;
      if (payload.role === "user") userMessagePosts += 1;
      return json({
        id: "message-" + messageSequence, sequence: messageSequence, role: payload.role,
        content: payload.content, provider: payload.provider || null, model: payload.model || "gpt-test",
        usage: payload.usage || {},
      }, 201);
    }
    if (path === "/api/workspaces/41/models/generate-stream" && method === "POST") {
      streamAttempts += 1;
      if (streamAttempts === 1) {
        return route.fulfill({
          status: 200, contentType: "text/event-stream",
          body: 'data: {"type":"error","message":"Temporary upstream failure"}\n\n',
        });
      }
      return route.fulfill({
        status: 200, contentType: "text/event-stream",
        body: 'data: {"type":"delta","content":"Hello from EnvFix"}\n\n' +
          'data: {"type":"done","provider":"openai","model":"gpt-test","usage":{"prompt_tokens":5,"completion_tokens":4,"total_tokens":9,"estimated_cost_usd":0.0001}}\n\n',
      });
    }
    return json({ detail: "Unexpected chat streaming fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await expect(page.getByLabel("Model")).toContainText("GPT test");
  await page.getByLabel("Message").fill("Say hello.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status")).toContainText("Temporary upstream failure");
  await page.getByRole("button", { name: "Retry last message" }).click();
  await expect(page.locator(".chat-message.assistant")).toContainText("Hello from EnvFix");
  await expect(page.locator(".chat-message.user")).toHaveCount(1);
  expect(userMessagePosts).toBe(1);
  expect(streamAttempts).toBe(2);
});
