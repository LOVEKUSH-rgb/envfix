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


test("chat attachments can be previewed, explicitly included, and removed", async ({ page }) => {
  let messageSequence = 0;
  let uploadSequence = 0;
  const conversationId = "attachment-conversation";
  const attachments: Array<{
    id: string; name: string; mime_type: string; size: number; sha256: string;
    extraction_status: string; preview: string; vision_status: string;
  }> = [];
  const streamPayloads: Array<Record<string, unknown>> = [];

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
      connection_label: "OpenAI test", model_id: "gpt-4o", name: "GPT-4o",
      availability: "available", pricing_status: "configured", free_tier_status: "not_free",
    }], warnings: [] });
    if (path === "/api/workspaces/41/chat/conversations" && method === "GET") return json({ items: [] });
    if (path === "/api/workspaces/41/chat/conversations" && method === "POST") return json({
      id: conversationId, title: "New conversation", model_source: "cloud", model: "gpt-4o",
      connection_id: "11111111-1111-4111-8111-111111111111", local_agent_id: null,
      message_count: 0, last_message: "", messages: [],
    }, 201);
    const attachmentPath = "/api/workspaces/41/chat/conversations/" + conversationId + "/attachments";
    if (path === attachmentPath && method === "GET") return json({ items: attachments });
    if (path === attachmentPath && method === "POST") {
      uploadSequence += 1;
      const isImage = uploadSequence === 3;
      const item = {
        id: "attachment-" + uploadSequence,
        name: uploadSequence === 1 ? "brief.txt" : uploadSequence === 2 ? "remove-me.txt" : "diagram.png",
        mime_type: isImage ? "image/png" : "text/plain", size: 24, sha256: "a".repeat(64),
        extraction_status: isImage ? "vision_unavailable" : "ready",
        preview: uploadSequence === 1 ? "Project goals and constraints" : uploadSequence === 2 ? "Temporary file" : "",
        vision_status: isImage ? "unknown" : "not_applicable",
      };
      attachments.push(item);
      return json(item, 201);
    }
    if (path.startsWith(attachmentPath + "/") && method === "DELETE") {
      const id = path.slice((attachmentPath + "/").length);
      const index = attachments.findIndex(item => item.id === id);
      if (index >= 0) attachments.splice(index, 1);
      return route.fulfill({ status: 204 });
    }
    if (path === attachmentPath.replace("/attachments", "/messages") && method === "POST") {
      const payload = route.request().postDataJSON();
      messageSequence += 1;
      return json({
        id: "message-" + messageSequence, sequence: messageSequence, role: payload.role,
        content: payload.content, provider: payload.provider || null, model: payload.model || "gpt-4o",
        usage: payload.usage || {},
      }, 201);
    }
    if (path === "/api/workspaces/41/models/generate-stream" && method === "POST") {
      streamPayloads.push(route.request().postDataJSON());
      return route.fulfill({
        status: 200, contentType: "text/event-stream",
        body: 'data: {"type":"delta","content":"Summary ready"}\n\n' +
          'data: {"type":"done","provider":"openai","model":"gpt-4o","usage":{"prompt_tokens":12,"completion_tokens":5,"total_tokens":17,"estimated_cost_usd":0.0002}}\n\n',
      });
    }
    return json({ detail: "Unexpected attachment fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await expect(page.getByLabel("Model")).toContainText("GPT-4o");
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByLabel("Message")).toBeVisible();
  const fileInput = page.locator(".chat-attachments input[type=file]");
  await fileInput.setInputFiles({ name: "brief.txt", mimeType: "text/plain", buffer: Buffer.from("Project goals and constraints") });
  const first = page.locator(".chat-attachment").filter({ hasText: "brief.txt" });
  await expect(first).toContainText("Project goals and constraints");
  await first.getByRole("checkbox").check();
  await page.getByLabel("Message").fill("Summarize the attached brief.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".chat-message.assistant")).toContainText("Summary ready");
  expect(streamPayloads).toHaveLength(1);
  expect(streamPayloads[0]).toMatchObject({
    conversation_id: conversationId, attachment_ids: ["attachment-1"],
  });

  await fileInput.setInputFiles({ name: "remove-me.txt", mimeType: "text/plain", buffer: Buffer.from("Temporary file") });
  const second = page.locator(".chat-attachment").filter({ hasText: "remove-me.txt" });
  await expect(second).toBeVisible();
  await second.getByRole("button", { name: "Remove" }).click();
  await expect(second).toHaveCount(0);
  expect(attachments.map(item => item.id)).toEqual(["attachment-1"]);

  await fileInput.setInputFiles({ name: "diagram.png", mimeType: "image/png", buffer: Buffer.from("mock-png") });
  const image = page.locator(".chat-attachment").filter({ hasText: "diagram.png" });
  await expect(image).toContainText("Image ready for this vision model");
  await image.getByRole("checkbox").check();
  await page.getByLabel("Message").fill("Describe this image.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".chat-message.assistant:not(.streaming)").last()).toContainText("Summary ready");
  expect(streamPayloads).toHaveLength(2);
  expect(streamPayloads[1]).toMatchObject({
    conversation_id: conversationId, attachment_ids: ["attachment-3"],
  });
});
