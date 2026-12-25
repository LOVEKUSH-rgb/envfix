import { describe, expect, it, vi } from "vitest";
import { acceptPendingInvitation, withoutQueryParameter } from "./auth-flow";

describe("pending workspace invitations", () => {
  it("does nothing when the current URL has no invitation", async () => {
    const accept = vi.fn(async () => undefined);
    const onAccepted = vi.fn();
    await expect(acceptPendingInvitation({ search: "?tab=projects", accept, onAccepted })).resolves.toBe(false);
    expect(accept).not.toHaveBeenCalled();
    expect(onAccepted).not.toHaveBeenCalled();
  });
  it("accepts the pending token before running the success callback", async () => {
    const order: string[] = [];
    const accept = vi.fn(async (token: string) => { order.push("accept:" + token); });
    const onAccepted = vi.fn(() => { order.push("accepted"); });
    await expect(acceptPendingInvitation({ search: "?invite=secure-token&campaign=mail", accept, onAccepted })).resolves.toBe(true);
    expect(accept).toHaveBeenCalledWith("secure-token");
    expect(order).toEqual(["accept:secure-token", "accepted"]);
  });
  it("keeps the invitation pending when acceptance fails", async () => {
    const accept = vi.fn(async () => { throw new Error("Invitation is invalid or expired"); });
    const onAccepted = vi.fn();
    await expect(acceptPendingInvitation({ search: "?invite=expired-token", accept, onAccepted }))
      .rejects.toThrow("Invitation is invalid or expired");
    expect(onAccepted).not.toHaveBeenCalled();
  });
});
describe("invitation URL cleanup", () => {
  it("removes only the requested parameter and preserves other query values and the route", () => {
    expect(withoutQueryParameter("https://app.example.com/?invite=abc&campaign=mail&tab=projects#projects", "invite"))
      .toBe("/?campaign=mail&tab=projects#projects");
  });
  it("preserves duplicate unrelated parameters", () => {
    expect(withoutQueryParameter("https://app.example.com/?invite=abc&tag=a&tag=b#overview", "invite"))
      .toBe("/?tag=a&tag=b#overview");
  });
});
