import type { AuthClient } from "./auth-client";
export interface WorkflowTaskEvent {id:number;event_type:string;message:string;payload:Record<string,unknown>;created_at:string}
export interface AgentWorkflow {id:string;workspace_id:number;created_by_user_id:number;name:string;description:string;goal:string;provider_connection_id:string;skill_package_id:string|null;model_override:string|null;free_only:boolean;budget_limit_usd:number|null;max_steps:number;orchestration_enabled:boolean;memory_enabled:boolean;enabled:boolean;created_at:string;updated_at:string}
export interface WorkflowMetrics {window_days:number;window_start:string;generated_at:string;total_runs:number;sampled_runs:number;truncated:boolean;status_counts:Record<string,number>;terminal_runs:number;successful_runs:number;failed_runs:number;cancelled_runs:number;success_rate:number|null;average_duration_seconds:number|null;total_attempts:number;open_dead_letters:number;event_counts:Record<string,number>}
export interface WorkflowRun {id:string;workflow_id:string;workspace_id:number;created_by_user_id:number;task_id:string|null;idempotency_key:string;status:string;error_summary:string|null;created_at:string;completed_at:string|null;task?:{id:string;status:string;result:Record<string,unknown>|null;error_summary:string|null;created_at:string;completed_at:string|null;events:WorkflowTaskEvent[]}|null}
export interface WorkflowSchedule {id:string;workflow_id:string;workspace_id:number;interval_minutes:number;enabled:boolean;next_run_at:string;last_run_at:string|null;created_at:string;updated_at:string}
export interface WorkflowDeadLetter {id:string;task_id:string;task_title:string;failure_reason:string;failure_source:string;attempt_count:number;status:string;created_at:string;updated_at:string}
export interface WorkflowInput {name:string;description:string;goal:string;provider_connection_id:string;skill_package_id?:string|null;model_override?:string|null;free_only:boolean;budget_limit_usd?:number|null;max_steps:number;orchestration_enabled:boolean;memory_enabled:boolean}
export interface WorkflowGraphNode {id:string;type:string;label:string;config:Record<string,string|number|boolean|null>}
export interface WorkflowGraphEdge {source:string;target:string;label:string}
export interface WorkflowGraph {version:number;nodes:WorkflowGraphNode[];edges:WorkflowGraphEdge[]}
export interface WorkflowGraphRecord {workflow_id:string;revision:number;graph:WorkflowGraph}
export class WorkflowClient {
 constructor(private readonly auth:AuthClient){}
 private root(w:string){return "/api/workspaces/"+encodeURIComponent(w)+"/workflows";}
 list(w:string):Promise<AgentWorkflow[]>{return this.auth.request(this.root(w));}
 create(w:string,p:WorkflowInput):Promise<AgentWorkflow>{return this.auth.request(this.root(w),{method:"POST",body:JSON.stringify(p)});}
 update(w:string,id:string,p:{enabled:boolean}):Promise<AgentWorkflow>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id),{method:"PATCH",body:JSON.stringify(p)});}
 graph(w:string,id:string):Promise<WorkflowGraphRecord>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/graph");}
 saveGraph(w:string,id:string,p:{revision:number;graph:WorkflowGraph}):Promise<WorkflowGraphRecord>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/graph",{method:"PUT",body:JSON.stringify(p)});}
 schedule(w:string,id:string):Promise<WorkflowSchedule|null>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule");}
 saveSchedule(w:string,id:string,p:{interval_minutes:number;enabled:boolean}):Promise<WorkflowSchedule>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule",{method:"PUT",body:JSON.stringify(p)});}
 deleteSchedule(w:string,id:string):Promise<void>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/schedule",{method:"DELETE"});}
 webhooks(w:string,id:string):Promise<WorkflowWebhook[]>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks");}
 createWebhook(w:string,id:string,p:{name:string;event_types:string[];enabled:boolean}):Promise<CreatedWorkflowWebhook>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks",{method:"POST",body:JSON.stringify(p)});}
 updateWebhook(w:string,id:string,hook:string,enabled:boolean):Promise<WorkflowWebhook>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks/"+encodeURIComponent(hook),{method:"PATCH",body:JSON.stringify({enabled})});}
 rotateWebhook(w:string,id:string,hook:string):Promise<{id:string;secret:string;delivery_url:string}>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks/"+encodeURIComponent(hook)+"/rotate-secret",{method:"POST"});}
 deleteWebhook(w:string,id:string,hook:string):Promise<void>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks/"+encodeURIComponent(hook),{method:"DELETE"});}
 webhookDeliveries(w:string,id:string,hook:string):Promise<WorkflowWebhookDelivery[]>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/webhooks/"+encodeURIComponent(hook)+"/deliveries");}
 deadLetters(w:string):Promise<WorkflowDeadLetter[]>{return this.auth.request("/api/workspaces/"+encodeURIComponent(w)+"/tasks/dead-letters");}
 metrics(w:string,id:string,days=30):Promise<WorkflowMetrics>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/metrics?days="+encodeURIComponent(String(days)));}
 runs(w:string,id:string):Promise<WorkflowRun[]>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/runs");}
 run(w:string,id:string,key:string):Promise<WorkflowRun>{return this.auth.request(this.root(w)+"/"+encodeURIComponent(id)+"/runs",{method:"POST",headers:{"Idempotency-Key":key}});}
 retryTask(w:string,taskId:string):Promise<{id:string;status:string;attempt_count:number}>{return this.auth.request("/api/workspaces/"+encodeURIComponent(w)+"/tasks/"+encodeURIComponent(taskId)+"/retry",{method:"POST"});}
}
export interface WorkflowWebhook {id:string;workflow_id:string;workspace_id:number;name:string;event_types:string[];enabled:boolean;created_at:string;updated_at:string}
export interface WorkflowWebhookDelivery {id:string;event_id:string;event_type:string;payload_sha256:string;status:string;run_id:string|null;error_summary:string|null;received_at:string;processed_at:string|null}
export interface CreatedWorkflowWebhook extends WorkflowWebhook {secret:string;delivery_url:string}
