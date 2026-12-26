import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };
const owner = { user_id: 7, email: user.email, full_name: user.full_name, role: "owner", joined_at: "2026-12-25T09:00:00Z" };
const member = { user_id: 8, email: "member@example.test", full_name: "Workspace Member", role: "member", joined_at: "2026-12-25T09:00:00Z" };

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
}

test("workspace owner can invite, remove members and create a workspace with a one-time masked team key", async ({ page, context }) => {
  let members = [owner, member];
  let invitationPayload: Record<string, unknown> | null = null;
  let createWorkspacePayload: Record<string, unknown> | null = null;
  let workspaceCreated = false;
  const invitationUrl = "https://app.envfix.test/invitations/invite-1";
  const oneTimeKey = "envfix-team-key-test-only";

  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    const workspaces = [{ id: 41, name: "Test workspace", role: "owner", teams: [] }, ...(workspaceCreated ? [{ id: 52, name: "Research workspace", role: "owner", teams: [] }] : [])];
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces });
    if (path === "/auth/me") return json({ user, workspaces });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces });
    if (path === "/auth/workspaces/41/members" && method === "GET") return json({ current_user_role: "owner", items: members });
    if (path === "/auth/workspaces/41/invitations" && method === "POST") {
      invitationPayload = route.request().postDataJSON();
      return json({ id: "invite-1", email: "new.member@example.test", role: "member", expires_at: "2027-01-01T10:00:00Z", invitation_url: invitationUrl, delivery: "copy_link" }, 201);
    }
    if (path === "/auth/workspaces/41/members/8" && method === "DELETE") {
      members = members.filter(m => m.user_id !== 8);
      return json({ status: "removed", user_id: 8 });
    }
    if (path === "/auth/workspaces" && method === "POST") {
      createWorkspacePayload = route.request().postDataJSON();
      workspaceCreated = true;
      return json({ id: 52, name: "Research workspace", role: "owner", team: { id: 52, name: "Engineering", api_key: oneTimeKey, plan: "free" } }, 201);
    }
    return json({ detail: "Unexpected settings fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Workspace Settings", exact: true }).click();
  await expect(page.locator(".gov-heading h2")).toHaveText("Workspace settings");
  await expect(page.locator(".gov-member")).toHaveCount(2);
  await expect(page.locator(".gov-member").filter({ hasText: "Test Developer" }).getByRole("button", { name: "Remove" })).toHaveCount(0);

  await page.getByLabel("Email address").fill("new.member@example.test");
  await page.getByLabel("Workspace role").selectOption("member");
  await page.getByRole("button", { name: "Create invitation" }).click();
  await expect(page.getByRole("status")).toContainText("Invitation created.");
  expect(invitationPayload).toEqual({ email: "new.member@example.test", role: "member" });
  await expect(page.getByLabel("Invitation link")).toHaveValue(invitationUrl);
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(page.getByRole("status")).toContainText("Invitation link copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(invitationUrl);

  page.once("dialog", dialog => dialog.accept());
  await page.locator(".gov-member").filter({ hasText: member.email }).getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("status")).toContainText("Workspace member removed.");
  await expect(page.locator(".gov-member")).toHaveCount(1);
  expect(members.map(m => m.user_id)).toEqual([7]);

  await page.getByLabel("Workspace name").fill("Research workspace");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("status")).toContainText("Workspace created and your workspace list refreshed.");
  expect(createWorkspacePayload).toEqual({ name: "Research workspace" });
  await expect(page.getByLabel("Active workspace").locator("option").filter({ hasText: "Research workspace" })).toHaveCount(1);
  const keyField = page.getByLabel("One-time CLI team key");
  await expect(keyField).toHaveAttribute("type", "password");
  await expect(keyField).toHaveValue(oneTimeKey);
  await page.getByRole("button", { name: "Hide key" }).click();
  await expect(page.getByLabel("One-time CLI team key")).toHaveCount(0);
});

test("regular members can view membership but cannot invite, remove or create workspaces", async ({ page }) => {
  const adminCalls: string[] = [];
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "member" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/auth/workspaces/41/members" && method === "GET") return json({ current_user_role: "member", items: [member] });
    if (path === "/auth/workspaces/41/invitations" || path === "/auth/workspaces/41/members/8" || path === "/auth/workspaces") adminCalls.push(method + " " + path);
    return json({ detail: "Unexpected member settings fixture request: " + method + " " + path });
  });

  await signIn(page);
  await page.getByRole("link", { name: "Workspace Settings", exact: true }).click();
  await expect(page.locator(".gov-heading h2")).toHaveText("Workspace settings");
  await expect(page.locator(".gov-member")).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Invite a member" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Create another workspace" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Remove" })).toHaveCount(0);
  await expect(page.getByText("Only workspace owners/admins can invite or remove members and create workspaces.", { exact: true })).toBeVisible();
  expect(adminCalls).toEqual([]);
});

test("late invitation responses cannot update the workspace settings view after navigation", async ({ page }) => {
  let invitationFinished = false;
  const invitationUrl = "https://app.envfix.test/invitations/stale-invite";
  await page.route("http://127.0.0.1:8000/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/auth/workspaces/41/members" && method === "GET") return json({ current_user_role: "owner", items: [owner] });
    if (path === "/auth/workspaces/41/invitations" && method === "POST") {
      await new Promise(resolve => setTimeout(resolve, 700));
      invitationFinished = true;
      return json({ id: "stale-invite", email: "late@example.test", role: "member", expires_at: "2027-01-01T10:00:00Z", invitation_url: invitationUrl, delivery: "copy_link" }, 201);
    }
    if (path === "/api/workspaces/41/tools/catalog" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/tools/approvals" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/tools/grants" && method === "GET") return json([]);
    if (path === "/api/workspaces/41/tools/audit" && method === "GET") return json([]);
    return json({ detail: "Unexpected governance lifecycle fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Workspace Settings", exact: true }).click();
  await page.getByLabel("Email address").fill("late@example.test");
  await page.getByRole("button", { name: "Create invitation" }).click();
  await page.getByRole("link", { name: "Tools & Access", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tools & access", exact: true })).toBeVisible();
  await expect.poll(() => invitationFinished).toBe(true);
  await page.getByRole("link", { name: "Workspace Settings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Workspace settings", exact: true })).toBeVisible();
  await expect(page.getByLabel("Invitation link")).toHaveCount(0);
  await expect(page.getByText("Invitation created.", { exact: true })).toHaveCount(0);
});
