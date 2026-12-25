import { expect, test, type Page } from "@playwright/test";

const fixtureUser = {
  id: 7,
  email: "developer@example.test",
  full_name: "Test Developer",
  email_verified: true,
};

async function mockAuthenticatedApi(page: Page, loginStatus = 200) {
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
          workspaces: [{ id: 41, name: "Test workspace", role: "owner" }],
        }),
      });
      return;
    }
    if (url.pathname === "/auth/overview") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          totals: { teams: 1, events: 12, fixes_successful: 3 },
          workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }],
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
