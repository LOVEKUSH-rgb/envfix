import type { AuthClient } from "./auth-client";

export interface ToolDefinition {
  name:string; description:string; category:string; risk:"read"|"write"|"external"|"compute";
  approval_required:boolean; execution_available:boolean; granted_to_current_user:boolean;
  grant_project_id:string|null; grant_skill_package_id:string|null; grant_expires_at:string|null;
  grant_max_invocations_per_day:number|null;
}
export interface ToolGrant {
  id:string; user_id:number; tool_name:string; is_enabled:boolean; granted_by_user_id:number;
  project_id:string|null; skill_package_id:string|null; expires_at:string|null;
  max_invocations_per_day:number|null; created_at:string; updated_at:string;
}
export interface ToolApproval {
  id:string; workspace_id:number; requested_by_user_id:number; reviewed_by_user_id:number|null;
  tool_name:string; arguments:Record<string,unknown>; reason:string;
  status:"pending"|"approved"|"denied"|"expired"; expires_at:string; reviewed_at:string|null; created_at:string;
}
export interface ToolAudit {
  id:number; actor_user_id:number; approval_id:string|null; tool_name:string;
  event_type:string; summary:string; metadata:Record<string,unknown>; created_at:string;
}
export interface WorkspaceMember {user_id:number;email:string;full_name:string;role:string;joined_at:string}
export interface WorkspaceInvitation {id:string;email:string;role:string;expires_at:string;invitation_url:string;delivery:"email"|"copy_link"}
export interface ModelEvaluationCase {id:string;prompt:string;expected_contains:string[];require_json:boolean}
export interface ModelEvaluationResult {
  connection_id:string;provider:string;model:string;case_id?:string;status:"succeeded"|"failed"|"skipped";
  output?:string;error?:string;prompt_tokens?:number;completion_tokens?:number;
  estimated_cost_usd:number|null;score:number|null;checks?:{expected_contains:{text:string;passed:boolean}[];json_valid:boolean|null};
  manual_review_required?:boolean;
}
export interface ModelEvaluationRun {
  id:string;workspace_id:number;status:string;connection_ids:string[];suite:ModelEvaluationCase[];
  results:ModelEvaluationResult[];max_cost_usd:number;estimated_cost_usd:number;
  actual_estimated_cost_usd:number|null;cost_estimates_complete:boolean;created_at:string;
  completed_at:string|null;scoring_note:string;
}
export class GovernanceClient {
  constructor(private readonly auth:AuthClient){}
  private root(w:string){return "/api/workspaces/"+encodeURIComponent(w);}
  toolCatalog(w:string):Promise<ToolDefinition[]>{return this.auth.request(this.root(w)+"/tools/catalog");}
  grants(w:string):Promise<ToolGrant[]>{return this.auth.request(this.root(w)+"/tools/grants");}
  saveGrant(w:string,p:{user_id:number;tool_name:string;enabled:boolean;project_id?:string|null;skill_package_id?:string|null;expires_in_hours?:number|null;max_invocations_per_day?:number|null}):Promise<ToolGrant>{return this.auth.request(this.root(w)+"/tools/grants",{method:"POST",body:JSON.stringify(p)});}
  approvals(w:string,status?:"pending"|"approved"|"denied"|"expired"):Promise<ToolApproval[]>{return this.auth.request(this.root(w)+"/tools/approvals"+(status?"?status="+status:""));}
  reviewApproval(w:string,id:string,decision:"approve"|"deny"):Promise<ToolApproval>{return this.auth.request(this.root(w)+"/tools/approvals/"+encodeURIComponent(id)+"/"+decision,{method:"POST"});}
  audit(w:string,limit=100):Promise<ToolAudit[]>{return this.auth.request(this.root(w)+"/tools/audit?limit="+limit);}
  members(w:string):Promise<{current_user_role:string;items:WorkspaceMember[]}>{return this.auth.request("/auth/workspaces/"+encodeURIComponent(w)+"/members");}
  invite(w:string,p:{email:string;role:"admin"|"member"}):Promise<WorkspaceInvitation>{return this.auth.request("/auth/workspaces/"+encodeURIComponent(w)+"/invitations",{method:"POST",body:JSON.stringify(p)});}
  removeMember(w:string,userId:number):Promise<{status:string;user_id:number}>{return this.auth.request("/auth/workspaces/"+encodeURIComponent(w)+"/members/"+userId,{method:"DELETE"});}
  createWorkspace(name:string):Promise<{id:number;name:string;role:string;team:{id:number;name:string;api_key:string;plan:string}}>{return this.auth.request("/auth/workspaces",{method:"POST",body:JSON.stringify({name})});}
  modelEvaluations(w:string,limit=30):Promise<ModelEvaluationRun[]>{return this.auth.request(this.root(w)+"/model-evaluations?limit="+limit);}
  createModelEvaluation(w:string,p:{connection_ids:string[];cases:ModelEvaluationCase[];max_cost_usd:number;max_output_tokens:number}):Promise<ModelEvaluationRun>{return this.auth.request(this.root(w)+"/model-evaluations",{method:"POST",body:JSON.stringify(p)});}
  modelEvaluation(w:string,id:string):Promise<ModelEvaluationRun>{return this.auth.request(this.root(w)+"/model-evaluations/"+encodeURIComponent(id));}
}
