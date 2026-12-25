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

 it("reads, saves and removes workspace-scoped workflow schedules",async()=>{
  const request=vi.fn().mockResolvedValue({id:"schedule-1",interval_minutes:60});
  const api=new WorkflowClient({request} as unknown as AuthClient);
  await api.schedule("7","wf/2");
  await api.saveSchedule("7","wf/2",{interval_minutes:60,enabled:true});
  await api.deleteSchedule("7","wf/2");
  expect(request.mock.calls.map(call=>call[0])).toEqual([
   "/api/workspaces/7/workflows/wf%2F2/schedule",
   "/api/workspaces/7/workflows/wf%2F2/schedule",
   "/api/workspaces/7/workflows/wf%2F2/schedule",
  ]);
  expect(request.mock.calls[1][1]).toEqual({method:"PUT",body:JSON.stringify({interval_minutes:60,enabled:true})});
  expect(request.mock.calls[2][1]).toEqual({method:"DELETE"});
 });

 it('reads and saves versioned graph definitions',async()=>{
  const request=vi.fn().mockResolvedValue({workflow_id:'wf-1',revision:2,graph:{version:1,nodes:[],edges:[]}});
  const api=new WorkflowClient({request} as unknown as AuthClient);
  await api.graph('9','wf/1');
  await api.saveGraph('9','wf/1',{revision:1,graph:{version:1,nodes:[],edges:[]}});
  expect(request.mock.calls[0][0]).toBe('/api/workspaces/9/workflows/wf%2F1/graph');
  expect(request.mock.calls[1][0]).toBe('/api/workspaces/9/workflows/wf%2F1/graph');
  expect(request.mock.calls[1][1]).toEqual({method:'PUT',body:JSON.stringify({revision:1,graph:{version:1,nodes:[],edges:[]}})});
 });

it("loads the workspace dead-letter queue through the scoped task endpoint",async()=>{
 const request=vi.fn().mockResolvedValue([]);
 const api=new WorkflowClient({request} as unknown as AuthClient);
 await api.deadLetters("12");
 expect(request).toHaveBeenCalledWith("/api/workspaces/12/tasks/dead-letters");
});

it("retries a failed durable workflow task through the workspace task endpoint",async()=>{
 const request=vi.fn().mockResolvedValue({id:"task-1",status:"queued",attempt_count:0});
 const api=new WorkflowClient({request} as unknown as AuthClient);
 await api.retryTask("12","task/1");
 expect(request).toHaveBeenCalledWith("/api/workspaces/12/tasks/task%2F1/retry",{method:"POST"});
});

it("loads bounded workflow metrics through the selected workflow route",async()=>{
 const request=vi.fn().mockResolvedValue({window_days:7,total_runs:2});
 const api=new WorkflowClient({request} as unknown as AuthClient);
 await api.metrics("12","wf/1",7);
 expect(request).toHaveBeenCalledWith("/api/workspaces/12/workflows/wf%2F1/metrics?days=7");
});
