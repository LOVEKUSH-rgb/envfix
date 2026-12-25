import { describe, expect, it, vi } from "vitest";
import { AgentClient } from "./agent-client";
import type { AuthClient } from "./auth-client";

function clientWithRequest() {
  const request = vi.fn().mockResolvedValue({});
  return { api: new AgentClient({ request } as unknown as AuthClient), request };
}

describe("AgentClient", () => {
  it("lists workspace-scoped durable tasks with a bounded page", async () => {
    const { api, request } = clientWithRequest();
    await api.listTasks("42");
    expect(request).toHaveBeenCalledWith("/api/workspaces/42/tasks?limit=100");
  });

  it("creates a task with an idempotency key and preserves the full policy payload", async () => {
    const { api, request } = clientWithRequest();
    const payload = {
      title: "Prepare release brief", goal: "Research and draft a release brief.",
      context: { project_id: "project-1" }, orchestration_enabled: true, memory_enabled: true,
      memory_limit: 8, auto_route: false, free_only: true, model: "openrouter/free",
      routing_strategy: "cost_optimized" as const, provider_connection_id: "provider-1",
      skill_package_id: "skill-1", max_steps: 25,
    };
    await api.createTask("42", payload, "request-123");
    expect(request).toHaveBeenCalledWith("/api/workspaces/42/tasks", {
      method: "POST", headers: { "Idempotency-Key": "request-123" }, body: JSON.stringify(payload),
    });
  });

  it("encodes task and approval identifiers in action routes", async () => {
    const { api, request } = clientWithRequest();
    await api.decideApproval("42", "task/a", "approval b", "approve");
    expect(request).toHaveBeenCalledWith("/api/workspaces/42/tasks/task%2Fa/approvals/approval%20b/decision", {
      method: "POST", body: JSON.stringify({ decision: "approve" }),
    });
  });

  it("uses the existing cancel, retry, checkpoint and approval APIs", async () => {
    const { api, request } = clientWithRequest();
    await api.cancelTask("42", "task-1");
    await api.retryTask("42", "task-1");
    await api.checkpoints("42", "task-1");
    await api.approvals("42", "task-1");
    expect(request.mock.calls.map((call) => call[0])).toEqual([
      "/api/workspaces/42/tasks/task-1/cancel",
      "/api/workspaces/42/tasks/task-1/retry",
      "/api/workspaces/42/tasks/task-1/checkpoints",
      "/api/workspaces/42/tasks/task-1/approvals",
    ]);
  });

  it("loads only existing workspace provider, enabled skill and project APIs", async () => {
    const { api, request } = clientWithRequest();
    await api.providers("42"); await api.skills("42"); await api.projects("42");
    expect(request.mock.calls.map((call) => call[0])).toEqual([
      "/api/workspaces/42/providers", "/api/workspaces/42/skills?enabled=true&limit=100", "/api/workspaces/42/projects",
    ]);
  });
});

it("loads approval requests and submits explicit decisions using the task-scoped endpoints",async()=>{
 const {api,request}=clientWithRequest();
 await api.approvals("42","task/1");
 await api.decideApproval("42","task/1","approval 2","reject");
 expect(request.mock.calls).toEqual([
  ["/api/workspaces/42/tasks/task%2F1/approvals"],
  ["/api/workspaces/42/tasks/task%2F1/approvals/approval%202/decision",{method:"POST",body:JSON.stringify({decision:"reject"})}],
 ]);
});
