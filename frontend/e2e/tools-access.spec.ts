import { expect, test, type Page } from "@playwright/test";

const user = { id: 7, email: "developer@example.test", full_name: "Test Developer", email_verified: true };
const member = { user_id: 8, email: "member@example.test", full_name: "Workspace Member", role: "member", joined_at: "2026-12-25T09:00:00Z" };

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
}

test("workspace admins can grant scoped tools, disable grants and review approval requests", async ({ page }) => {
  let grants: any[] = [];
  const approvals = [
    { id: "approval-1", workspace_id: 41, requested_by_user_id: 8, reviewed_by_user_id: null, tool_name: "workspace.project.write", arguments: { project_id: "project-42", path: "README.md" }, reason: "Update the approved project documentation.", status: "pending", expires_at: "2026-12-26T10:00:00Z", reviewed_at: null, created_at: "2026-12-25T10:00:00Z" },
    { id: "approval-2", workspace_id: 41, requested_by_user_id: 8, reviewed_by_user_id: null, tool_name: "workspace.external.publish", arguments: { destination: "public" }, reason: "Publish a reviewed release announcement.", status: "pending", expires_at: "2026-12-26T10:00:00Z", reviewed_at: null, created_at: "2026-12-25T10:01:00Z" },
  ];
  const audit = [
    { id: 1, actor_user_id: 7, approval_id: "approval-1", tool_name: "workspace.project.write", event_type: "approval.requested", summary: "Member requested project write access.", metadata: {}, created_at: "2026-12-25T10:00:00Z" },
  ];
  const catalog = [
    { name: "workspace.tasks.list", description: "List workspace tasks.", category: "workspace", risk: "read", approval_required: false, execution_available: true, granted_to_current_user: true, grant_project_id: null, grant_skill_package_id: null, grant_expires_at: null, grant_max_invocations_per_day: null },
    { name: "workspace.project.write", description: "Stage a project file change.", category: "project", risk: "write", approval_required: true, execution_available: true, granted_to_current_user: false, grant_project_id: null, grant_skill_package_id: null, grant_expires_at: null, grant_max_invocations_per_day: null },
  ];
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }] });
    if (path === "/api/workspaces/41/tools/catalog" && method === "GET") return json(catalog);
    if (path === "/api/workspaces/41/tools/approvals" && method === "GET") return json(approvals);
    if (path === "/api/workspaces/41/tools/grants" && method === "GET") return json(grants);
    if (path === "/api/workspaces/41/tools/audit" && method === "GET") return json(audit);
    if (path === "/auth/workspaces/41/members" && method === "GET") return json({ current_user_role: "owner", items: [ { user_id: 7, email: user.email, full_name: user.full_name, role: "owner", joined_at: "2026-12-25T09:00:00Z" }, member ] });
    if (path === "/api/workspaces/41/tools/grants" && method === "POST") {
      const payload = route.request().postDataJSON();
      if (payload.enabled) grants = [{ id: "grant-1", user_id: payload.user_id, tool_name: payload.tool_name, is_enabled: true, granted_by_user_id: 7, project_id: payload.project_id, skill_package_id: payload.skill_package_id, expires_at: "2026-12-26T10:00:00Z", max_invocations_per_day: payload.max_invocations_per_day, created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:00:00Z" }];
      else grants = grants.map(g => ({ ...g, is_enabled: false }));
      return json(grants[0] ?? { id: "grant-1", ...payload, is_enabled: false, granted_by_user_id: 7, created_at: "2026-12-25T10:00:00Z", updated_at: "2026-12-25T10:05:00Z" });
    }
    if (path === "/api/workspaces/41/tools/approvals/approval-1/approve" && method === "POST") {
      approvals[0].status = "approved"; approvals[0].reviewed_by_user_id = 7; approvals[0].reviewed_at = "2026-12-25T10:05:00Z"; return json(approvals[0]);
    }
    if (path === "/api/workspaces/41/tools/approvals/approval-2/deny" && method === "POST") {
      approvals[1].status = "denied"; approvals[1].reviewed_by_user_id = 7; approvals[1].reviewed_at = "2026-12-25T10:06:00Z"; return json(approvals[1]);
    }
    return json({ detail: "Unexpected tool governance fixture request: " + method + " " + path }, 500);
  });

  await signIn(page);
  await page.getByRole("link", { name: "Tools & Access", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tools & access", exact: true })).toBeVisible();
  await expect(page.locator(".gov-tool-card").filter({ hasText: "workspace.project.write" }).getByText("workspace.project.write", { exact: true })).toBeVisible();
  await expect(page.getByText("2 pending", { exact: true })).toBeVisible();

  await page.getByLabel("Workspace member").selectOption("8");
  await page.getByLabel("Registered tool").selectOption("workspace.project.write");
  await page.getByLabel("Expiry in hours").fill("24");
  await page.getByLabel("Max calls per day").fill("10");
  await page.getByLabel("Project ID scope (project tools only)").fill("project-42");
  await page.getByLabel("Skill package ID scope (skill tools only)").fill("skill-1");
  await page.getByRole("button", { name: "Save grant" }).click();
  await expect(page.getByRole("status")).toContainText("Tool grant saved.");
  expect(grants).toHaveLength(1);
  expect(grants[0]).toMatchObject({ user_id: 8, tool_name: "workspace.project.write", project_id: "project-42", skill_package_id: "skill-1", max_invocations_per_day: 10 });

  await page.getByRole("button", { name: "Disable" }).click();
  await expect(page.getByRole("status")).toContainText("Grant disabled.");
  expect(grants[0].is_enabled).toBe(false);

  await page.locator(".gov-approval").filter({ hasText: "Update the approved project documentation." }).getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Approval recorded.");
  expect(approvals[0].status).toBe("approved");
  await page.locator(".gov-approval").filter({ hasText: "Publish a reviewed release announcement." }).getByRole("button", { name: "Deny", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Request denied.");
  expect(approvals[1].status).toBe("denied");
});

test("regular workspace members cannot see or load admin-only grants and audit controls", async ({ page }) => {
  const adminEndpointCalls: string[] = [];
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url()), path = url.pathname, method = route.request().method();
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/auth/login" && method === "POST") return json({ access_token: "browser-test-session", token_type: "bearer", expires_in: 3600, user, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/auth/me") return json({ user, workspaces: [{ id: 41, name: "Test workspace", role: "member" }] });
    if (path === "/auth/overview") return json({ totals: { teams: 0, events: 0, fixes_successful: 0 }, workspaces: [{ id: 41, name: "Test workspace", role: "member", teams: [] }] });
    if (path === "/api/workspaces/41/tools/catalog") return json([{ name: "workspace.tasks.list", description: "List tasks.", category: "workspace", risk: "read", approval_required: false, execution_available: true, granted_to_current_user: false, grant_project_id: null, grant_skill_package_id: null, grant_expires_at: null, grant_max_invocations_per_day: null }]);
    if (path === "/api/workspaces/41/tools/approvals") return json([]);
    if (path === "/auth/workspaces/41/members") return json({ current_user_role: "member", items: [{ user_id: 8, email: member.email, full_name: member.full_name, role: "member", joined_at: member.joined_at }] });
    if (path.includes("/tools/grants") || path.includes("/tools/audit")) adminEndpointCalls.push(path);
    return json({ detail: "Unexpected member fixture request: " + method + " " + path });
  });

  await signIn(page);
  await page.getByRole("link", { name: "Tools & Access", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tools & access", exact: true })).toBeVisible();
  await expect(page.getByText("Grant a scoped tool permission", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Recent tool audit" })).toHaveCount(0);
  expect(adminEndpointCalls).toEqual([]);
});
