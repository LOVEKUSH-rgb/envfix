import { expect, test, type Page } from "@playwright/test";

const user = {
  id: 7,
  email: "developer@example.test",
  full_name: "Test Developer",
  email_verified: true,
};

test("skill import stays inert until reviewed, approved, enabled and explicitly executed", async ({ page }) => {
  let imported = false;
  let skillEnabled = false;
  let approvedCapabilities: string[] = [];
  let executionAttempts = 0;
  const skill = () => ({
    id: "skill-1",
    workspace_id: 41,
    created_by_user_id: 7,
    slug: "safe-demo",
    name: "Safe Demo",
    description: "A browser-fixture skill used to verify the review lifecycle.",
    version: "1.0.0",
    source_filename: "safe-demo.skill",
    source_type: "upload",
    source_url: null,
    sha256_digest: "a".repeat(64),
    risk_flags: [],
    requested_capabilities: ["workspace.skills.execute"],
    approved_capabilities: approvedCapabilities,
    capability_review_status: approvedCapabilities.length ? "reviewed" : "pending",
    capability_reviewed_by_user_id: approvedCapabilities.length ? 7 : null,
    capability_reviewed_at: approvedCapabilities.length ? "2026-12-25T10:00:00Z" : null,
    review_status: skillEnabled ? "approved" : "pending_review",
    enabled: skillEnabled,
    created_at: "2026-12-25T10:00:00Z",
    updated_at: "2026-12-25T10:00:00Z",
    manifest: { runtime: { type: "wasm" } },
    files: { "SKILL.md": "# Safe Demo\n\nUntrusted fixture instructions. They must remain inert." },
  });

  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/auth/login" && method === "POST") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        access_token: "browser-test-session", token_type: "bearer", expires_in: 3600,
        user, workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }],
      }) });
    }
    if (path === "/auth/me") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        user, workspaces: [{ id: 41, name: "Test workspace", role: "owner" }],
      }) });
    }
    if (path === "/auth/overview") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        totals: { teams: 0, events: 0, fixes_successful: 0 },
        workspaces: [{ id: 41, name: "Test workspace", role: "owner", teams: [] }],
      }) });
    }

    if (path === "/api/workspaces/41/skills" && method === "GET") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(imported ? [skill()] : []) });
    }
    if (path === "/api/workspaces/41/skills/import" && method === "POST") {
      imported = true;
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(skill()) });
    }
    if (path === "/api/workspaces/41/skills/skill-1" && method === "GET") {
      return route.fulfill({ status: imported ? 200 : 404, contentType: "application/json", body: JSON.stringify(imported ? skill() : { detail: "Not found" }) });
    }
    if (path === "/api/workspaces/41/skills/skill-1/capabilities/review" && method === "POST") {
      approvedCapabilities = route.request().postDataJSON().approved_capabilities;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(skill()) });
    }
    if (path === "/api/workspaces/41/skills/skill-1/enable" && method === "POST") {
      skillEnabled = true;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(skill()) });
    }
    if (path === "/api/workspaces/41/skills/skill-1/execute" && method === "POST") {
      executionAttempts += 1;
      return route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({
        detail: "An independent workspace tool grant is required.",
      }) });
    }
    if (path === "/api/skills/catalog") {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }
    if (path === "/api/workspaces/41/skills/marketplace") {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }
    if (path === "/api/workspaces/41/skills/audit") {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }

    return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({
      detail: "Browser fixture: endpoint not configured.",
    }) });
  });

  await page.goto("/");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("test-only-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Good to have you back, Test." })).toBeVisible();
  await page.getByRole("link", { name: "Skills", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Skills library" })).toBeVisible();

  await page.locator('input[name="archive"]').setInputFiles({
    name: "safe-demo.skill",
    mimeType: "application/zip",
    buffer: Buffer.from("mock archive; server response is fixture-controlled"),
  });
  await page.getByRole("button", { name: "Import archive" }).click();
  await expect(page.getByRole("status")).toContainText("Package imported disabled and pending review.");
  await page.getByText("SKILL.md", { exact: true }).click();
  await expect(page.getByText("Untrusted fixture instructions.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run WebAssembly now" })).toBeDisabled();
  expect(executionAttempts).toBe(0);

  await page.locator('input[type="checkbox"]').check();
  await page.getByRole("button", { name: "Save capability approvals" }).click();
  await expect(page.getByRole("status")).toContainText("Capability review saved.");
  await expect(page.getByRole("button", { name: "Acknowledge & enable" })).toBeEnabled();
  await page.getByRole("button", { name: "Acknowledge & enable" }).click();
  await expect(page.getByRole("status")).toContainText("Skill activated.");
  await expect(page.getByRole("button", { name: "Run WebAssembly now" })).toBeEnabled();

  // Import, inspection, capability review and activation must never execute the package.
  expect(executionAttempts).toBe(0);
  await page.getByRole("button", { name: "Run WebAssembly now" }).click();
  await expect(page.getByRole("alert")).toContainText("An independent workspace tool grant is required.");
  expect(executionAttempts).toBe(1);
});
