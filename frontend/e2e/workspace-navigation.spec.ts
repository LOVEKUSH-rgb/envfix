import { expect, test, type Page } from "@playwright/test";

const fixtureUser = {
  id: 7,
  email: "developer@example.test",
  full_name: "Test Developer",
  email_verified: true,
};

async function mockAuthenticatedApi(page: Page, loginStatus = 200, meStatus = 200, multipleWorkspaces = false, freeOnlyModel = false) {
  const workspaces = [
    { id: 41, name: "Test workspace", role: "owner", teams: [] },
    ...(multipleWorkspaces ? [{ id: 42, name: "Second workspace", role: "member", teams: [] }] : []),
  ];
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/auth/login") {
      if (loginStatus !== 200) {
        await route.fulfill({
          status: loginStatus,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Invalid email or password." }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "browser-test-session",
          token_type: "bearer",
          expires_in: 3600,
          user: fixtureUser,
          workspaces,
        }),
      });
      return;
    }
    if (url.pathname === "/auth/me") {
      await route.fulfill({
        status: meStatus,
        contentType: "application/json",
        body: JSON.stringify(meStatus === 200
          ? { user: fixtureUser, workspaces: workspaces.map(({ teams: _teams, ...workspace }) => workspace) }
          : { detail: "Session expired. Please sign in again." }),
      });
      return;
    }
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/models/catalog") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        models: [{ provider: "openrouter", connection_id: "or-1", connection_label: "OpenRouter test", model_id: "provider/model:free", name: "Free test model", availability: "available", pricing_status: "verified_zero_price", free_tier_status: "free" }],
        warnings: [],
      }) });
      return;
    }
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/chat/conversations" && route.request().method() === "GET") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [] }) });
      return;
    }
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/chat/conversations" && route.request().method() === "POST") {
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({
        id: "conversation-1", title: "New conversation", model_source: "cloud", model: "openrouter/free",
        connection_id: "or-1", local_agent_id: null, message_count: 0, last_message: "",
      }) });
      return;
    }
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/chat/conversations/conversation-1/messages") {
      const payload = route.request().postDataJSON();
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({
        id: "message-" + payload.role, sequence: payload.role === "user" ? 1 : 2,
        role: payload.role, content: payload.content, provider: payload.provider || null,
        model: payload.model || "openrouter/free",
      }) });
      return;
    }
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/models/generate") {
      await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Free model temporarily unavailable." }) });
      return;
    }
    if (url.pathname === "/auth/overview") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          totals: { teams: 1, events: 12, fixes_successful: 3 },
          workspaces,
        }),
      });
      return;
    }
    // Feature pages receive deterministic API failures so the test exercises
    // navigation and their real loading/error UI without contacting providers.
    await route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Browser test fixture: backend unavailable." }),
    });
  });
}

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(fixtureUser.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Welcome, Test Developer." })).toBeVisible();
}

test("authenticated users can navigate all ten workspace destinations", async ({ page }) => {
  await mockAuthenticatedApi(page);
  await signIn(page);

  const destinations = [
    { label: "AI Chat", id: "chat" },
    { label: "Models", id: "models" },
    { label: "Skills", id: "skills" },
    { label: "Agents", id: "agents" },
    { label: "Projects", id: "projects" },
    { label: "Tools & Access", id: "tools" },
    { label: "Evaluations", id: "evaluations" },
    { label: "Workspace Settings", id: "settings" },
    { label: "Workflows", id: "workflows" },
    { label: "Overview", id: "overview" },
  ];

  for (const destination of destinations) {
    await page.getByRole("link", { name: destination.label, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`#\\/workspace\\/${destination.id}$`));
    if (destination.id === "overview") {
      await expect(page.getByRole("heading", { name: "Welcome, Test Developer." })).toBeVisible();
    } else {
      await expect(page.getByRole("heading", { name: destination.label, level: 1 })).toBeVisible();
    }
  }

  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await page.getByRole("link", { name: "Models", exact: true }).click();
  await page.goBack();
  await expect(page).toHaveURL(new RegExp("#/workspace/chat$"));
  await expect(page.getByRole("heading", { name: "AI Chat", level: 1 })).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(new RegExp("#/workspace/models$"));
  await expect(page.getByRole("heading", { name: "Models", level: 1 })).toBeVisible();
});

test("authentication errors stay visible and do not open the workspace", async ({ page }) => {
  await mockAuthenticatedApi(page, 401);
  await page.goto("/");
  await page.getByLabel("Email").fill(fixtureUser.email);
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("Invalid email or password.");
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});


test("session restores after reload and expired sessions return to sign-in", async ({ page }) => {
  await mockAuthenticatedApi(page);
  await signIn(page);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Welcome, Test Developer." })).toBeVisible();

  await page.route("http://127.0.0.1:8000/auth/me", async (route) => {
    await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "Session expired." }) });
  });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("switching workspaces reloads feature data under the selected workspace", async ({ page }) => {
  await mockAuthenticatedApi(page, 200, 200, true);
  const scopedRequests: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/workspaces/42/")) scopedRequests.push(url.pathname);
  });
  await signIn(page);
  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI Chat", level: 1 })).toBeVisible();
  await page.getByLabel("Active workspace").selectOption("42");
  await expect.poll(() => scopedRequests).toContain("/api/workspaces/42/models/catalog");
  await expect.poll(() => scopedRequests).toContain("/api/workspaces/42/chat/conversations");
  await expect(page.getByLabel("Active workspace")).toHaveValue("42");
});


test("free-only chat sends the free router request and never retries with a paid model", async ({ page }) => {
  await mockAuthenticatedApi(page, 200, 200, false, true);
  const generationPayloads: Array<Record<string, unknown>> = [];
  await page.route("http://127.0.0.1:8000/api/workspaces/41/models/generate", async (route) => {
    generationPayloads.push(route.request().postDataJSON());
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Free model temporarily unavailable." }) });
  });
  await signIn(page);
  await page.getByRole("link", { name: "AI Chat", exact: true }).click();
  await expect(page.getByLabel("Model")).toContainText("Free test model");
  await page.getByLabel(/Free-only mode/).check();
  await expect(page.getByLabel("Model")).toContainText("automatic free-only router");
  await page.getByLabel("Message").fill("Explain semantic routing.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status")).toContainText("Free model temporarily unavailable.");
  expect(generationPayloads).toHaveLength(1);
  expect(generationPayloads[0]).toMatchObject({ model: "openrouter/free", free_only: true, connection_id: "or-1" });
});


test("project changes remain proposals until reviewed and approved", async ({ page }) => {
  await mockAuthenticatedApi(page);
  const project = {
    id: "project-1", name: "EnvFix demo", description: "Browser test project",
    created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:00:00Z", file_count: 1,
  };
  const projectFile = {
    id: "file-1", path: "README.md", version: 1, sha256: "a".repeat(64),
    size_bytes: 18, updated_at: "2026-12-25T10:00:00Z",
  };
  const originalContent = "# EnvFix\\nOriginal text.\\n";
  const proposedContent = "# EnvFix\\nReviewed update.\\n";
  let changeStatus: "pending" | "applied" = "pending";
  let proposalCreated = false;

  await page.route("http://127.0.0.1:8000/api/workspaces/41/projects**", async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({
      status, contentType: "application/json", body: JSON.stringify(body),
    });

    if (pathname === "/api/workspaces/41/projects" && method === "GET") return json([project]);
    if (pathname === "/api/workspaces/41/projects/project-1" && method === "GET") return json(project);
    if (pathname === "/api/workspaces/41/projects/project-1/files" && method === "GET") return json([projectFile]);
    if (pathname === "/api/workspaces/41/projects/project-1/files/README.md" && method === "GET") {
      return json({ ...projectFile, content: changeStatus === "applied" ? proposedContent : originalContent,
        version: changeStatus === "applied" ? 2 : 1 });
    }
    if (pathname === "/api/workspaces/41/projects/project-1/files/revisions" && method === "GET") return json([]);
    if (pathname === "/api/workspaces/41/projects/project-1/change-requests" && method === "GET") {
      return json(proposalCreated ? [{
        id: "change-1", project_id: "project-1", workspace_id: 41, requested_by_user_id: 7,
        reviewed_by_user_id: changeStatus === "applied" ? 8 : null,
        title: "Update project README", reason: "Clarify the project overview for users.",
        status: changeStatus, changes: [{ path: "README.md", expected_version: 1, new_sha256: "b".repeat(64), content_bytes: proposedContent.length }],
        created_at: "2026-12-25T10:05:00Z", reviewed_at: changeStatus === "applied" ? "2026-12-25T10:10:00Z" : null,
      }] : []);
    }
    if (pathname === "/api/workspaces/41/projects/project-1/files/search" && method === "GET") {
      return json({ query: url.searchParams.get("q") || "", results: [] });
    }
    if (pathname === "/api/workspaces/41/projects/project-1/change-requests" && method === "POST") {
      const payload = route.request().postDataJSON();
      expect(payload).toMatchObject({
        title: "Update project README",
        reason: "Clarify the project overview for users.",
        changes: [{ path: "README.md", expected_version: 1, content: proposedContent }],
      });
      proposalCreated = true;
      return json({
        id: "change-1", project_id: "project-1", workspace_id: 41, requested_by_user_id: 7,
        reviewed_by_user_id: null, title: payload.title, reason: payload.reason, status: "pending",
        changes: [{ path: "README.md", expected_version: 1, new_sha256: "b".repeat(64), content_bytes: proposedContent.length }],
        created_at: "2026-12-25T10:05:00Z", reviewed_at: null,
      }, 201);
    }
    if (pathname === "/api/workspaces/41/projects/project-1/change-requests/change-1" && method === "GET") {
      return json({
        request: {
          id: "change-1", project_id: "project-1", workspace_id: 41, requested_by_user_id: 7,
          reviewed_by_user_id: null, title: "Update project README",
          reason: "Clarify the project overview for users.", status: changeStatus,
          changes: [{ path: "README.md", expected_version: 1, new_sha256: "b".repeat(64), content_bytes: proposedContent.length }],
          created_at: "2026-12-25T10:05:00Z", reviewed_at: null,
        },
        files: [{ path: "README.md", expected_version: 1, current_version: 1,
          before: originalContent, after: proposedContent, diff: "-Original text.\\n+Reviewed update.\\n",
          new_sha256: "b".repeat(64) }],
      });
    }
    if (pathname === "/api/workspaces/41/projects/project-1/change-requests/change-1/approve" && method === "POST") {
      changeStatus = "applied";
      return json({ id: "change-1", project_id: "project-1", workspace_id: 41,
        requested_by_user_id: 7, reviewed_by_user_id: 8, title: "Update project README",
        reason: "Clarify the project overview for users.", status: "applied",
        changes: [{ path: "README.md", expected_version: 1, new_sha256: "b".repeat(64), content_bytes: proposedContent.length }],
        created_at: "2026-12-25T10:05:00Z", reviewed_at: "2026-12-25T10:10:00Z" });
    }
    return json({ detail: "Unexpected project test request: " + method + " " + pathname }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Projects", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Project workspace" })).toBeVisible();
  await page.getByRole("button", { name: /README\\.md/ }).click();
  await expect(page.locator("pre.project-code").first()).toContainText("Original text.");

  await page.getByText("Propose an edit", { exact: true }).click();
  await page.getByLabel("Proposal title").fill("Update project README");
  await page.getByLabel("Reason").fill("Clarify the project overview for users.");
  await page.getByLabel("Complete proposed file content").fill(proposedContent);
  await page.getByRole("button", { name: "Stage change for review" }).click();
  await expect(page.getByRole("status")).toContainText("Proposal staged.");
  await expect(page.getByRole("status")).toContainText("file remains unchanged");

  await page.getByRole("button", { name: /Change proposals/ }).click();
  await expect(page.getByText("pending", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Inspect before/after" }).click();
  await expect(page.getByText("Update project README", { exact: true })).toBeVisible();
  await expect(page.locator("pre.project-diff")).toContainText("Reviewed update.");

  await page.getByRole("button", { name: "Approve & apply" }).click();
  await expect(page.getByRole("status")).toContainText("Approved changes applied.");
  await expect(page.getByText("applied", { exact: true })).toBeVisible();
  expect(changeStatus).toBe("applied");
});
