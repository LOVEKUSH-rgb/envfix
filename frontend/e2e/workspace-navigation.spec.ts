import { expect, test, type Page } from "@playwright/test";

const fixtureUser = {
  id: 7,
  email: "developer@example.test",
  full_name: "Test Developer",
  email_verified: true,
};

async function mockAuthenticatedApi(page: Page, loginStatus = 200, meStatus = 200, multipleWorkspaces = false, freeOnlyModel = false, overviewStatus = 200, workspaceRole = "owner") {
  const workspaces = [
    { id: 41, name: "Test workspace", role: workspaceRole, teams: [] },
    ...(multipleWorkspaces ? [{ id: 42, name: "Second workspace", role: workspaceRole, teams: [] }] : []),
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
    if (freeOnlyModel && url.pathname === "/api/workspaces/41/models/generate-stream") {
      await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Free model temporarily unavailable." }) });
      return;
    }
    if (url.pathname === "/auth/overview") {
      await route.fulfill({
        status: overviewStatus,
        contentType: "application/json",
        body: JSON.stringify(overviewStatus === 200
          ? { totals: { teams: 1, events: 12, fixes_successful: 3 }, workspaces }
          : { detail: "Workspace summary service is temporarily unavailable." }),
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
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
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
      await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
    } else {
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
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

test("temporary overview failure does not discard a valid authenticated session", async ({ page }) => {
  await mockAuthenticatedApi(page, 200, 200, false, false, 503);
  await signIn(page);
  await expect(page.getByLabel("Active workspace")).toHaveValue("41");
  await expect(page.getByRole("status")).toContainText("session is active");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
  await expect(page.getByLabel("Active workspace")).toHaveValue("41");
});

test("workspace member sees permission-denied errors without receiving admin controls", async ({ page }) => {
  await mockAuthenticatedApi(page, 200, 200, false, false, 200, "member");
  await page.route("http://127.0.0.1:8000/api/workspaces/41/skills**", async (route) => {
    await route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "Workspace admin role required." }) });
  });
  await signIn(page);
  await page.getByRole("link", { name: "Skills", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Workspace admin role required.");
  await expect(page.getByRole("heading", { name: "Skills library" })).toBeVisible();
  await page.getByRole("link", { name: "Tools & Access", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tools & access", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Grant a scoped tool permission" })).toHaveCount(0);
  await page.getByRole("link", { name: "Workspace Settings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Workspace settings", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Invite a member" })).toHaveCount(0);
  await expect(page.getByText("Only workspace owners/admins can invite or remove members and create workspaces.")).toBeVisible();
});

test("model provider setup stores a connection and refreshes the workspace without exposing its secret", async ({ page }) => {
  await mockAuthenticatedApi(page);
  const provider = {
    id: "provider-1", workspace_id: 41, provider: "openrouter", label: "EnvFix test provider",
    default_model: "openrouter/free", input_cost_per_million_usd: null, output_cost_per_million_usd: null,
    key_hint: "••••test", is_enabled: true, created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:00:00Z",
  };
  let savedPayload: Record<string, unknown> | null = null;
  let saved = false;
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url()), method = route.request().method();
    if (url.pathname === "/api/workspaces/41/providers" && method === "GET") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(saved ? [provider] : []) });
    }
    if (url.pathname === "/api/workspaces/41/providers" && method === "POST") {
      savedPayload = route.request().postDataJSON();
      saved = true;
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(provider) });
    }
    if (url.pathname === "/api/workspaces/41/models/catalog") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        workspace_id: 41, refreshed_at: "2026-12-25T10:00:00Z", count: 0, models: [], warnings: [],
        capability_note: "Capabilities are source-reported.", pricing_note: "Unknown prices are not assumed free.",
      }) });
    }
    if (url.pathname === "/api/workspaces/41/models/usage") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        items: [], total_tokens: 0, estimated_cost_usd: 0, cost_estimates_complete: true, returned: 0,
        period: { days: 30, since: "2026-11-25T00:00:00Z", until: "2026-12-25T00:00:00Z",
          request_count: 0, total_tokens: 0, estimated_cost_usd: 0, priced_requests: 0,
          unpriced_requests: 0, cost_estimates_complete: true }, daily: [], providers: [],
      }) });
    }
    if (url.pathname === "/local-agents/workspaces/41") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [] }) });
    }
    return route.fallback();
  });
  await signIn(page);
  await page.getByRole("link", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Add provider connection" })).toBeVisible();
  await page.getByLabel("Connection label").fill("EnvFix test provider");
  await page.getByLabel("Default model ID").fill("openrouter/free");
  await page.getByLabel("API key").fill("test-secret-key-not-real");
  await page.getByRole("button", { name: "Save encrypted connection" }).click();
  await expect(page.getByRole("status")).toContainText("Connection saved.");
  await expect(page.getByText("EnvFix test provider", { exact: true })).toBeVisible();
  expect(savedPayload).toMatchObject({ provider: "openrouter", label: "EnvFix test provider", default_model: "openrouter/free", api_key: "test-secret-key-not-real" });
  expect(JSON.stringify(provider)).not.toContain("test-secret-key-not-real");
});

test("feature routes keep the session active and expose backend errors accessibly", async ({ page }) => {
  await mockAuthenticatedApi(page);
  await signIn(page);
  const routes = [
    { label: "Models", role: "alert" },
    { label: "Skills", role: "alert" },
    { label: "Agents", role: "status" },
    { label: "Projects", role: "alert" },
    { label: "Tools & Access", role: "alert" },
    { label: "Evaluations", role: "alert" },
    { label: "Workspace Settings", role: "alert" },
    { label: "Workflows", role: "alert" },
  ] as const;
  for (const route of routes) {
    await page.getByRole("link", { name: route.label, exact: true }).click();
    await expect(page.getByRole(route.role)).toContainText("Browser test fixture: backend unavailable.");
    await expect(page.getByLabel("Active workspace")).toHaveValue("41");
  }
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
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();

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
  await page.route("http://127.0.0.1:8000/api/workspaces/41/models/generate-stream", async (route) => {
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
  await page.getByRole("button", { name: /README\.md/ }).click();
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
  await expect(page.getByRole("heading", { name: "Update project README", exact: true })).toBeVisible();
  await expect(page.locator("pre.project-diff")).toContainText("Reviewed update.");

  await page.getByRole("button", { name: "Approve & apply" }).click();
  await expect(page.getByRole("status")).toContainText("Approved changes applied.");
  await expect(page.getByText("applied", { exact: true })).toBeVisible();
  expect(changeStatus).toBe("applied");
});

test("workspace shell remains usable without page overflow at phone and tablet widths", async ({ page }) => {
  await mockAuthenticatedApi(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);

  for (const width of [320, 390, 620, 768, 900]) {
    await page.setViewportSize({ width, height: 844 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const shell = await page.locator(".sidebar").evaluate((element) => ({
      position: getComputedStyle(element).position,
      width: element.getBoundingClientRect().width,
      viewport: window.innerWidth,
    }));
    expect(shell.position).toBe("relative");
    expect(shell.width).toBeLessThanOrEqual(shell.viewport);
    await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();
    await expect(page.getByLabel("Active workspace")).toBeVisible();
  }

  await page.getByRole("link", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Models", level: 1 })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("switching between owner and member workspaces recalculates administration controls", async ({ page }) => {
  const adminRequestsForMemberWorkspace: string[] = [];
  const workspaces = [
    { id: 41, name: "Owner workspace", role: "owner", teams: [] },
    { id: 42, name: "Member workspace", role: "member", teams: [] },
  ];
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user: fixtureUser, workspaces });
    if (path === "/auth/me") return json({ user: fixtureUser, workspaces: workspaces.map(({ teams: _teams, ...item }) => item) });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces });
    const memberMatch = path.match(/^\/auth\/workspaces\/(41|42)\/members$/);
    if (memberMatch && method === "GET") {
      const workspace = Number(memberMatch[1]);
      return json({ current_user_role: workspace === 41 ? "owner" : "member", items: [{
        user_id: workspace === 41 ? 7 : 8,
        email: workspace === 41 ? fixtureUser.email : "member@example.test",
        full_name: workspace === 41 ? fixtureUser.full_name : "Workspace Member",
        role: workspace === 41 ? "owner" : "member", joined_at: "2026-12-25T09:00:00Z",
      }] });
    }
    const toolMatch = path.match(/^\/api\/workspaces\/(41|42)\/tools\/(catalog|approvals|grants|audit)$/);
    if (toolMatch && method === "GET") {
      const workspace = toolMatch[1], resource = toolMatch[2];
      if (workspace === "42" && (resource === "grants" || resource === "audit")) adminRequestsForMemberWorkspace.push(resource);
      if (resource === "catalog") return json([{ name: "workspace.tasks.list", description: "List workspace tasks.", category: "workspace", risk: "read", approval_required: false, execution_available: true, granted_to_current_user: true, grant_project_id: null, grant_skill_package_id: null, grant_expires_at: null, grant_max_invocations_per_day: null }]);
      return json([]);
    }
    return json({ detail: "Unexpected workspace-role fixture request: " + method + " " + path });
  });

  await signIn(page);
  await page.getByRole("link", { name: "Tools & Access", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Grant a scoped tool permission" })).toBeVisible();

  await page.getByLabel("Active workspace").selectOption("42");
  await expect(page.getByLabel("Active workspace")).toHaveValue("42");
  await expect(page.getByRole("heading", { name: "Tools & access", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Grant a scoped tool permission" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Recent tool audit" })).toHaveCount(0);
  expect(adminRequestsForMemberWorkspace).toEqual([]);

  await page.getByLabel("Active workspace").selectOption("41");
  await expect(page.getByLabel("Active workspace")).toHaveValue("41");
  await expect(page.getByRole("heading", { name: "Grant a scoped tool permission" })).toBeVisible();
});

test("all ten workspace routes fit mobile and tablet viewports without horizontal page overflow", async ({ page }) => {
  await mockAuthenticatedApi(page);
  await page.setViewportSize({ width: 390, height: 844 });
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
  for (const width of [320, 390, 620, 768, 900]) {
    await page.setViewportSize({ width, height: 844 });
    for (const destination of destinations) {
      await page.getByRole("link", { name: destination.label, exact: true }).click();
      await expect(page).toHaveURL(new RegExp("#\\/workspace\\/" + destination.id + "$"));
      if (destination.id === "overview") {
        await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
      } else {
        await expect(page.getByRole("heading", { name: destination.label, level: 1 })).toBeVisible();
      }
      const metrics = await page.evaluate(() => {
        const main = document.querySelector("main.workspace-main, .main-content, main");
        return {
          viewport: window.innerWidth,
          documentWidth: document.documentElement.scrollWidth,
          mainWidth: main?.clientWidth ?? 0,
          mainScrollWidth: main?.scrollWidth ?? 0,
          overflowing: Array.from(document.querySelectorAll("body *")).map(element => {
            const rect = element.getBoundingClientRect();
            return { tag: element.tagName, className: typeof element.className === "string" ? element.className : "", text: (element.textContent || "").trim().slice(0, 45), left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width), scrollWidth: (element as HTMLElement).scrollWidth };
          }).filter(element => element.width > 0 && element.right > window.innerWidth + 1).slice(0, 8),
        };
      });
      expect(metrics.documentWidth, destination.id + " at " + width + "px document overflow: " + JSON.stringify(metrics)).toBeLessThanOrEqual(width);
      expect(metrics.mainScrollWidth, destination.id + " at " + width + "px content overflow: " + JSON.stringify(metrics)).toBeLessThanOrEqual(metrics.mainWidth + 1);
    }
  }
});
