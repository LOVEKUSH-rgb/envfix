import { describe, expect, it } from "vitest";
import { hashForRoute, routeFromHash, workspaceRoutes } from "./routes";

describe("workspace route catalog", () => {
  it("contains ten unique workspace destinations", () => {
    expect(workspaceRoutes).toHaveLength(10);
    expect(new Set(workspaceRoutes.map((route) => route.id)).size).toBe(10);
    expect(new Set(workspaceRoutes.map((route) => route.label)).size).toBe(10);
  });

  it("creates and resolves stable deep-link hashes", () => {
    for (const route of workspaceRoutes) {
      expect(routeFromHash(hashForRoute(route.id))).toBe(route.id);
    }
  });

  it("falls back safely for unknown or malformed routes", () => {
    expect(routeFromHash("")).toBe("overview");
    expect(routeFromHash("#/workspace/not-a-route")).toBe("overview");
    expect(routeFromHash("#/other/chat")).toBe("overview");
  });
});
