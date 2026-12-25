import {describe,it,expect,vi} from "vitest";
import {WorkflowClient} from "./workflow-client";
import type {AuthClient} from "./auth-client";
describe("WorkflowClient",()=>{
 it("uses workspace-scoped routes and idempotent run headers",async()=>{
  const request=vi.fn().mockResolvedValue({id:"run-1"});
  const api=new WorkflowClient({request} as unknown as AuthClient);
  await api.list("12");await api.run("12","wf/1","click-001");
  expect(request.mock.calls[0][0]).toBe("/api/workspaces/12/workflows");
  expect(request.mock.calls[1][0]).toBe("/api/workspaces/12/workflows/wf%2F1/runs");
  expect(request.mock.calls[1][1]).toEqual({method:"POST",headers:{"Idempotency-Key":"click-001"}});
 });
 it("encodes workflow ids for updates and run history",async()=>{
  const request=vi.fn().mockResolvedValue([]);
  const api=new WorkflowClient({request} as unknown as AuthClient);
  await api.runs("2","a/b");await api.update("2","a/b",{enabled:false});
  expect(request.mock.calls[0][0]).toBe("/api/workspaces/2/workflows/a%2Fb/runs");
  expect(request.mock.calls[1][0]).toBe("/api/workspaces/2/workflows/a%2Fb");
 });
});
