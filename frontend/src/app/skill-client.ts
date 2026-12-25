import type { AuthClient } from "./auth-client";
export interface SkillPublication { id:string; visibility:"private"|"workspace"|"public"; status:string; published_at?:string|null }
export interface SkillPackage { id:string;workspace_id:number;created_by_user_id:number;slug:string;name:string;description:string;version:string;source_filename:string;source_type:string;source_url?:string|null;sha256_digest:string;risk_flags:string[];requested_capabilities:string[];approved_capabilities:string[];capability_review_status:string;capability_reviewed_by_user_id?:number|null;capability_reviewed_at?:string|null;review_status:string;enabled:boolean;created_at:string;updated_at:string;manifest?:Record<string,unknown>;files?:Record<string,string>;publication?:SkillPublication }
export interface BuiltinSkill {slug:string;name:string;description:string;category:string;tags:string[];version:string}
export interface MarketplaceSkill {id:string;skill_id:string;slug:string;name:string;description:string;version:string;category:string;tags:string[];sha256_digest:string;visibility:string;status:string;published_at:string;source_type:string;installed?:boolean}
export interface SkillPreview extends MarketplaceSkill {skill_md_preview:string;preview_truncated:boolean;trust_notice:string}
export interface SkillAuditEvent {id:string;skill_id?:string|null;actor_user_id:number;event_type:string;summary:string;metadata:Record<string,unknown>;created_at:string}
export interface SkillHistory {slug:string;versions:SkillPackage[];events:SkillAuditEvent[]}
export interface SkillEvaluation {[key:string]:unknown}
export interface SkillExecution {skill_id:string;version:string;runtime:string;result:Record<string,unknown>;limits:Record<string,unknown>}
const base=(workspaceId:string)=>"/api/workspaces/"+encodeURIComponent(workspaceId)+"/skills";
const item=(workspaceId:string,skillId:string)=>base(workspaceId)+"/"+encodeURIComponent(skillId);
const query=(values:Record<string,string|number|boolean|undefined>)=>{const p=new URLSearchParams();for(const [k,v] of Object.entries(values))if(v!==undefined)p.set(k,String(v));const s=p.toString();return s?"?"+s:"";};
export class SkillClient{
 constructor(private readonly auth:AuthClient){}
 list(w:string,q=""):Promise<SkillPackage[]>{return this.auth.request(base(w)+query({q:q||undefined,limit:100}));}
 get(w:string,id:string):Promise<SkillPackage>{return this.auth.request(item(w,id));}
 catalog(q="",category=""):Promise<BuiltinSkill[]>{return this.auth.request("/api/skills/catalog"+query({q:q||undefined,category:category||undefined}),{},false);}
 installBuiltin(w:string,slug:string):Promise<SkillPackage>{return this.auth.request(base(w)+"/install/"+encodeURIComponent(slug),{method:"POST"});}
 upload(w:string,file:File):Promise<SkillPackage>{const body=new FormData();body.append("file",file);return this.auth.request(base(w)+"/import",{method:"POST",body});}
 importGithub(w:string,repository:string,ref="main",skillPath=""):Promise<SkillPackage>{return this.auth.request(base(w)+"/import/github",{method:"POST",body:JSON.stringify({repository,ref,skill_path:skillPath||null})});}
 createVersion(w:string,id:string,file:File):Promise<SkillPackage>{const body=new FormData();body.append("file",file);return this.auth.request(item(w,id)+"/versions",{method:"POST",body});}
 history(w:string,id:string):Promise<SkillHistory>{return this.auth.request(item(w,id)+"/history");}
 reviewCapabilities(w:string,id:string,approved:string[]):Promise<SkillPackage>{return this.auth.request(item(w,id)+"/capabilities/review",{method:"POST",body:JSON.stringify({approved_capabilities:approved})});}
 enable(w:string,id:string):Promise<SkillPackage>{return this.auth.request(item(w,id)+"/enable",{method:"POST",body:JSON.stringify({acknowledge_untrusted:true})});}
 disable(w:string,id:string):Promise<SkillPackage>{return this.auth.request(item(w,id)+"/disable",{method:"POST"});}
 remove(w:string,id:string):Promise<void>{return this.auth.request(item(w,id),{method:"DELETE"});}
 audit(w:string):Promise<SkillAuditEvent[]>{return this.auth.request(base(w)+"/audit?limit=100");}
 evaluate(w:string,id:string):Promise<SkillEvaluation>{return this.auth.request(item(w,id)+"/evaluation");}
 execute(w:string,id:string,input:Record<string,unknown>):Promise<SkillExecution>{return this.auth.request(item(w,id)+"/execute",{method:"POST",body:JSON.stringify({input})});}
 publish(w:string,id:string,visibility:"private"|"workspace"|"public",acknowledgeRights:boolean):Promise<MarketplaceSkill>{return this.auth.request(item(w,id)+"/publish",{method:"POST",body:JSON.stringify({visibility,acknowledge_rights:acknowledgeRights})});}
 unpublish(w:string,id:string):Promise<{status:string}>{return this.auth.request(item(w,id)+"/publish",{method:"DELETE"});}
 marketplace(w:string,q=""):Promise<MarketplaceSkill[]>{return this.auth.request(base(w)+"/marketplace"+query({q,limit:100}));}
 preview(w:string,id:string):Promise<SkillPreview>{return this.auth.request(base(w)+"/marketplace/"+encodeURIComponent(id));}
 installMarketplace(w:string,id:string):Promise<SkillPackage>{return this.auth.request(base(w)+"/install/marketplace/"+encodeURIComponent(id),{method:"POST"});}
}