import type { AuthClient } from "./auth-client";
export interface WorkflowTaskEvent {id:number;event_type:string;message:string;payload:Record<string,unknown>;created_at:string}
export interface AgentWorkflow {id:string;workspace_id:number;created_by_user_id:number;name:string;description:string;goal:string;provider_connection_id:string;skill_package_id:string|null;model_override:string|null;free_only:boolean;budget_limit_usd:number|null;max_steps:number;orchestration_enabled:boolean;memory_enabled:boolean;enabled:boolean;created_at:string;updated_at:string}
export interface WorkflowRun {id:string;workflow_id:string;workspace_id:number;created_by_user_id:number;task_id:string|null;idempotency_key:string;status:string;error_summary:string|null;created_at:string;completed_at:string|null;task?:{id:string;status:string;result:Record<string,unknown>|null;error_summary:string|null;created_at:string;completed_at:string|null;events:WorkflowTaskEvent[]}|null}
export interface WorkflowSchedule {id:string;workflow_id:string;workspace_id:number;interval_minutes:number;enabled:boolean;next_run_at:string;last_run_at:string|null;created_at:string;updated_at:string}
export interface WorkflowInput {name:string;description:string;goal:string;provider_connection_id:string;skill_package_id?:string|null;model_override?:string|null;free_only:boolean;budget_limit_usd?:number|null;max_steps:number;orchestration_enabled:boolean;memory_enabled:boolean}
export class WorkflowClient {
 constructor(private readonly auth:AuthClient){}
 private root(w:string){return "/api/workspaces/"+encodeURIComponent(w)+"/workflows";}
 list(w:string):Promise<AgentWorkflow[]>{return this.auth.request(this.root(w));}
 create(w:string,p:WorkflowInput):Promise<AgentWorkflow>{return this.auth.request(this.root(w),{method:"POST",body:JSON.stringify(p)});}
 update(w:string,id:string,p:{enabled:boolean}):Promise<AgentWorkflow>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id),{method:"PATCH",body:JSON.stringify(p)});}
 schedule(w:string,id:string):Promise<WorkflowSchedule|null>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule");}
 saveSchedule(w:string,id:string,p:{interval_minutes:number;enabled:boolean}):Promise<WorkflowSchedule>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule",{method:"PUT",body:JSON.stringify(p)});}
 deleteSchedule(w:string,id:string):Promise<void>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule",{method:"DELETE"});}
 runs(w:string,id:string):Promise<WorkflowRun[]>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/runs");}
 run(w:string,id:string,key:string):Promise<WorkflowRun>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/runs",{method:"POST",headers:{"Idempotency-Key":key}});}
}
