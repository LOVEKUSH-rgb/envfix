import type { AuthClient } from "./auth-client";
export interface Project { id:string; name:string; description:string; created_at:string; updated_at:string; file_count?:number }
export interface ProjectFile { id:string; path:string; version:number; sha256:string; size_bytes:number; updated_at:string }
export interface ProjectFileContent extends ProjectFile { content:string }
export interface ProjectSearchMatch { path:string; line_number:number; version:number; snippet:string }
export interface ProjectRevision { id:string; version:number; sha256:string; created_by_user_id:number; change_request_id:string|null; created_at:string }
export interface ProjectChange { path:string; expected_version:number; new_sha256:string; content_bytes:number }
export interface ChangeRequest { id:string; project_id:string; workspace_id:number; requested_by_user_id:number; reviewed_by_user_id:number|null; title:string; reason:string; status:"pending"|"applied"|"rejected"|"conflict"; changes:ProjectChange[]; created_at:string; reviewed_at:string|null }
export interface ChangeRequestFile { path:string; expected_version:number; current_version:number; before:string; after:string; diff:string; new_sha256:string }
export interface ChangeRequestDetail { request:ChangeRequest; files:ChangeRequestFile[] }
const base=(w:string)=>"/api/workspaces/"+encodeURIComponent(w)+"/projects";
const path=(w:string,p:string)=>base(w)+"/"+encodeURIComponent(p);
export class ProjectClient {
 constructor(private readonly auth:AuthClient){}
 list(w:string):Promise<Project[]>{return this.auth.request(base(w));}
 create(w:string,p:{name:string;description:string}):Promise<Project>{return this.auth.request(base(w),{method:"POST",body:JSON.stringify(p)});}
 get(w:string,p:string):Promise<Project>{return this.auth.request(path(w,p));}
 files(w:string,p:string):Promise<ProjectFile[]>{return this.auth.request(path(w,p)+"/files");}
 readFile(w:string,p:string,f:string):Promise<ProjectFileContent>{return this.auth.request(path(w,p)+"/files/"+f.split("/").map(encodeURIComponent).join("/"));}
 search(w:string,p:string,q:string,limit=20):Promise<{query:string;results:ProjectSearchMatch[]}>{return this.auth.request(path(w,p)+"/files/search?q="+encodeURIComponent(q)+"&limit="+limit);}
 revisions(w:string,p:string,f:string):Promise<ProjectRevision[]>{return this.auth.request(path(w,p)+"/files/revisions?path="+encodeURIComponent(f));}
 changeRequests(w:string,p:string,status?:string):Promise<ChangeRequest[]>{return this.auth.request(path(w,p)+"/change-requests"+(status?"?status="+encodeURIComponent(status):""));}
 changeRequest(w:string,p:string,id:string):Promise<ChangeRequestDetail>{return this.auth.request(path(w,p)+"/change-requests/"+encodeURIComponent(id));}
 stage(w:string,p:string,v:{title:string;reason:string;changes:{path:string;content:string;expected_version:number}[]}):Promise<ChangeRequest>{return this.auth.request(path(w,p)+"/change-requests",{method:"POST",body:JSON.stringify(v)});}
 approve(w:string,p:string,id:string):Promise<ChangeRequest>{return this.auth.request(path(w,p)+"/change-requests/"+encodeURIComponent(id)+"/approve",{method:"POST"});}
 reject(w:string,p:string,id:string):Promise<ChangeRequest>{return this.auth.request(path(w,p)+"/change-requests/"+encodeURIComponent(id)+"/reject",{method:"POST"});}
 rollback(w:string,p:string,id:string,reason:string):Promise<ChangeRequest>{return this.auth.request(path(w,p)+"/rollback",{method:"POST",body:JSON.stringify({revision_id:id,reason})});}
}
