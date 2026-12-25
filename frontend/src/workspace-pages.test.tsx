import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { AuthClient } from "./app/auth-client";
import ChatWorkspace from "./ChatWorkspace";
import ModelsWorkspace from "./ModelsWorkspace";
import SkillsWorkspace from "./SkillsWorkspace";
import AgentsWorkspace from "./AgentsWorkspace";
import ProjectsWorkspace from "./ProjectsWorkspace";
import GovernanceWorkspace from "./GovernanceWorkspace";
import WorkflowsWorkspace from "./WorkflowsWorkspace";
import { workspaceRoutes } from "./app/routes";

const auth = {} as AuthClient;
const workspaceId = "workspace-render-test";

const featurePages = [
  ["AI Chat", <ChatWorkspace auth={auth} workspaceId={workspaceId} />],
  ["Model hub", <ModelsWorkspace auth={auth} workspaceId={workspaceId} />],
  ["Skills library", <SkillsWorkspace auth={auth} workspaceId={workspaceId} />],
  ["Durable AI tasks", <AgentsWorkspace auth={auth} workspaceId={workspaceId} />],
  ["Project workspace", <ProjectsWorkspace auth={auth} workspaceId={workspaceId} />],
  ["Tools & access", <GovernanceWorkspace auth={auth} workspaceId={workspaceId} section="tools" role="owner" onWorkspaceCreated={async () => undefined} />],
  ["Evaluations", <GovernanceWorkspace auth={auth} workspaceId={workspaceId} section="evaluations" role="owner" onWorkspaceCreated={async () => undefined} />],
  ["Workspace settings", <GovernanceWorkspace auth={auth} workspaceId={workspaceId} section="settings" role="owner" onWorkspaceCreated={async () => undefined} />],
  ["Reusable agent workflows", <WorkflowsWorkspace auth={auth} workspaceId={workspaceId} role="owner" />],
] as const;

describe("React workspace route rendering", () => {
  it("keeps all ten destinations in the navigation catalog", () => {
    expect(workspaceRoutes).toHaveLength(10);
    expect(new Set(workspaceRoutes.map((route) => route.id)).size).toBe(10);
  });

  it.each(featurePages)("renders the %s feature page without browser globals", (heading, page) => {
    const markup = renderToStaticMarkup(page);
    expect(markup).toContain(heading.replaceAll("&", "&amp;"));
    expect(markup.length).toBeGreaterThan(100);
    expect(markup).not.toContain("<script");
    expect(markup).not.toContain("<iframe");
  });
});
