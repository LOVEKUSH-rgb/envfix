export interface WorkspaceRoute {
  id: string;
  label: string;
  description: string;
  purpose: string;
}

export const workspaceRoutes = [
  { id: "overview", label: "Overview", description: "Your workspace at a glance.", purpose: "A clear starting point for connecting models and understanding the EnvFix workspace." },
  { id: "chat", label: "AI Chat", description: "Work with connected AI models.", purpose: "Persistent conversations, model selection, and usage-aware chat." },
  { id: "models", label: "Models", description: "Connect providers and discover models.", purpose: "Provider connections, model discovery, capabilities, and cost provenance." },
  { id: "skills", label: "Skills", description: "Build and manage reusable capabilities.", purpose: "Import, review, version, enable, and share skills safely." },
  { id: "agents", label: "Agents", description: "Run observable, durable agent tasks.", purpose: "Create tasks, inspect checkpoints, review outcomes, and manage execution." },
  { id: "projects", label: "Projects", description: "Give work a persistent project context.", purpose: "Organize project files, memory, and reviewed change proposals." },
  { id: "tools", label: "Tools & Access", description: "Control what workspaces and agents can access.", purpose: "Review scoped tool grants and keep external actions permissioned." },
  { id: "evaluations", label: "Evaluations", description: "Measure skill and model behavior.", purpose: "Run repeatable evaluations and inspect evidence instead of relying on claims." },
  { id: "settings", label: "Workspace Settings", description: "Manage people and workspace preferences.", purpose: "Control membership, roles, and workspace-level configuration." },
  { id: "workflows", label: "Workflows", description: "Save reusable agent workflows and inspect every run.", purpose: "Create repeatable agent task templates with durable execution history." },
] as const satisfies readonly WorkspaceRoute[];

export type WorkspaceRouteId = (typeof workspaceRoutes)[number]["id"];

export function routeFromHash(hash: string): WorkspaceRouteId {
  const prefix = "#/workspace/";
  const routeId = hash.startsWith(prefix) ? hash.slice(prefix.length).split(/[/?#]/, 1)[0] : "";
  return workspaceRoutes.find((route) => route.id === routeId)?.id ?? "overview";
}

export function hashForRoute(routeId: WorkspaceRouteId): string {
  return `#/workspace/${routeId}`;
}
