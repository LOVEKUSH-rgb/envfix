import {useCallback,useEffect,useMemo,useState,type FormEvent} from "react";
import {ProjectClient,type Project,type ProjectFile,type ProjectFileContent,type ProjectRevision,type ChangeRequest,type ChangeRequestDetail,type ProjectSearchMatch} from "./app/project-client";
import type {AuthClient} from "./app/auth-client";
const err=(e:unknown)=>e instanceof Error?e.message:"Project request failed.";
const date=(s:string)=>new Date(s).toLocaleString();
export default function ProjectsWorkspace({auth,workspaceId}:{auth:AuthClient;workspaceId:string}){
 const api=useMemo(()=>new ProjectClient(auth),[auth]);
 const[projects,setProjects]=useState<Project[]>([]),[selected,setSelected]=useState("");
 const[files,setFiles]=useState<ProjectFile[]>([]),[file,setFile]=useState<ProjectFileContent|null>(null),[revisions,setRevisions]=useState<ProjectRevision[]>([]);
 const[requests,setRequests]=useState<ChangeRequest[]>([]),[review,setReview]=useState<ChangeRequestDetail|null>(null);
 const[query,setQuery]=useState(""),[matches,setMatches]=useState<ProjectSearchMatch[]>([]);
 const[name,setName]=useState(""),[description,setDescription]=useState("");
 const[title,setTitle]=useState(""),[reason,setReason]=useState(""),[content,setContent]=useState("");
 const[tab,setTab]=useState<"files"|"changes">("files"),[busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState("");
 const refresh=useCallback(async(id=selected)=>{const rows=await api.list(workspaceId);setProjects(rows);if(id){const[d,f,c]=await Promise.all([api.get(workspaceId,id),api.files(workspaceId,id),api.changeRequests(workspaceId,id)]);setProjects(old=>old.map(x=>x.id===id?d:x));setFiles(f);setRequests(c);}},[api,workspaceId,selected]);
 useEffect(()=>{let live=true;void api.list(workspaceId).then(rows=>{if(live){setProjects(rows);setSelected(rows[0]?.id??"");}}).catch(e=>{if(live)setError(err(e));});return()=>{live=false;};},[api,workspaceId]);
 useEffect(()=>{if(!selected){setFiles([]);setRequests([]);setFile(null);return;}let live=true;void Promise.all([api.get(workspaceId,selected),api.files(workspaceId,selected),api.changeRequests(workspaceId,selected)]).then(([d,f,c])=>{if(live){setProjects(old=>old.map(x=>x.id===selected?d:x));setFiles(f);setRequests(c);setFile(null);setReview(null);setRevisions([]);}}).catch(e=>{if(live)setError(err(e));});return()=>{live=false;};},[api,workspaceId,selected]);
 async function act(fn:()=>Promise<unknown>,ok:string){setBusy(true);setError("");setNotice("");try{await fn();if(selected)await refresh(selected);setNotice(ok);}catch(e){setError(err(e));}finally{setBusy(false);}}
 async function create(e:FormEvent<HTMLFormElement>){e.preventDefault();await act(async()=>{const p=await api.create(workspaceId,{name:name.trim(),description:description.trim()});setName("");setDescription("");const rows=await api.list(workspaceId);setProjects(rows);setSelected(p.id);},"Project created.");}
 async function open(f:ProjectFile){setBusy(true);try{const[d,r]=await Promise.all([api.readFile(workspaceId,selected,f.path),api.revisions(workspaceId,selected,f.path)]);setFile(d);setRevisions(r);}catch(e){setError(err(e));}finally{setBusy(false);}}
 async function search(e:FormEvent<HTMLFormElement>){e.preventDefault();if(query.trim().length<2)return;setBusy(true);try{setMatches((await api.search(workspaceId,selected,query.trim())).results);}catch(e){setError(err(e));}finally{setBusy(false);}}
 async function stage(e:FormEvent<HTMLFormElement>){e.preventDefault();if(!file)return;await act(async()=>{await api.stage(workspaceId,selected,{title:title.trim(),reason:reason.trim(),changes:[{path:file.path,content,expected_version:file.version}]});setTitle("");setReason("");setContent("");setTab("changes");},"Proposal staged. The project file remains unchanged until independent approval.");}
 async function inspect(r:ChangeRequest){setBusy(true);try{setReview(await api.changeRequest(workspaceId,selected,r.id));}catch(e){setError(err(e));}finally{setBusy(false);}}
 async function decide(r:ChangeRequest,d:"approve"|"reject"){await act(()=>d==="approve"?api.approve(workspaceId,selected,r.id):api.reject(workspaceId,selected,r.id),d==="approve"?"Approved changes applied.":"Proposal rejected.");setReview(null);}
 async function rollback(r:ProjectRevision){if(!file||!window.confirm("Stage a rollback proposal? The current file will not change until an administrator approves it."))return;await act(()=>api.rollback(workspaceId,selected,r.id,"Restore a previously reviewed project file revision."),"Rollback proposal staged for independent approval.");}
 if(!workspaceId)return <div className="project-panel">Select a workspace to open projects.</div>;
 return <div className="project-workspace">
  <header className="project-heading"><div><h2>Project workspace</h2><p>Organize files, search project context, and review proposed changes before they are applied.</p></div><button className="project-secondary" disabled={busy} onClick={()=>void act(()=>refresh(),"Projects refreshed.")}>Refresh</button></header>
  {error&&<p className="project-error" role="alert">{error}</p>}{notice&&<p className="project-notice" role="status">{notice}</p>}
  <div className="project-layout">
   <aside className="project-panel project-list-panel"><div className="project-panel-title"><h3>Your projects</h3><span>{projects.length}</span></div>
    {projects.map(p=><button key={p.id} className={"project-card"+(selected===p.id?" selected":"")} onClick={()=>{setSelected(p.id);setTab("files");}}><strong>{p.name}</strong><span>{p.description||"No description"}</span><small>{p.file_count??0} files</small></button>)}
    {!projects.length&&<p className="project-muted">Create a project to organize files and agent context.</p>}
    <form className="project-form" onSubmit={create}><h3>New project</h3><label>Project name<input required minLength={2} maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label><label>Description<textarea rows={3} maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label><button disabled={busy}>Create project</button></form>
   </aside>
   <section className="project-panel project-main-panel">{!selected?<div className="project-empty"><h3>No project selected</h3><p>Create your first project to begin.</p></div>:<>
    <div className="project-project-heading"><div><h3>{projects.find(p=>p.id===selected)?.name??"Project"}</h3><p>{projects.find(p=>p.id===selected)?.description}</p></div><span>{files.length} files</span></div>
    <div className="project-tabs"><button className={tab==="files"?"active":""} onClick={()=>setTab("files")}>Files & search</button><button className={tab==="changes"?"active":""} onClick={()=>setTab("changes")}>Change proposals ({requests.filter(r=>r.status==="pending").length} pending)</button></div>
    {tab==="files"?<div className="project-content-grid"><div className="project-file-column">
     <form className="project-search" onSubmit={search}><input aria-label="Search project files" minLength={2} placeholder="Search file contents…" value={query} onChange={e=>setQuery(e.target.value)}/><button disabled={busy||query.trim().length<2}>Search</button></form>
     {matches.length>0&&<div className="project-search-results"><strong>Search results</strong>{matches.map((m,i)=><button key={m.path+i} onClick={()=>{const f=files.find(x=>x.path===m.path);if(f)void open(f);}}><b>{m.path}:{m.line_number}</b><span>{m.snippet}</span></button>)}</div>}
     <div className="project-file-list">{files.map(f=><button key={f.id} className={file?.path===f.path?"selected":""} onClick={()=>void open(f)}><strong>{f.path}</strong><small>v{f.version} · {f.size_bytes.toLocaleString()} bytes</small></button>)}{!files.length&&<p className="project-muted">No files yet. Agents can stage proposals when granted project access.</p>}</div>
    </div><div className="project-editor-column">{file?<><div className="project-file-meta"><div><h4>{file.path}</h4><small>Version {file.version} · SHA-256 {file.sha256.slice(0,14)}…</small></div><button className="project-secondary" onClick={()=>setContent(file.content)}>Copy into proposal</button></div><pre className="project-code">{file.content}</pre>
     <details className="project-proposal"><summary>Propose an edit</summary><form className="project-form" onSubmit={stage}><label>Proposal title<input required minLength={4} maxLength={160} value={title} onChange={e=>setTitle(e.target.value)}/></label><label>Reason<textarea required minLength={8} maxLength={500} rows={2} value={reason} onChange={e=>setReason(e.target.value)}/></label><label>Complete proposed file content<textarea required maxLength={131072} rows={12} value={content} onChange={e=>setContent(e.target.value)}/></label><p className="project-muted">Staged against version {file.version}. A different workspace admin must approve before the file changes.</p><button disabled={busy}>Stage change for review</button></form></details>
     <details className="project-revisions"><summary>Revision history ({revisions.length})</summary>{revisions.map(r=><div className="project-revision" key={r.id}><span>Version {r.version} · {date(r.created_at)}</span><button disabled={busy} onClick={()=>void rollback(r)}>Propose rollback</button></div>)}</details>
    </>:<div className="project-empty"><h4>Select a file</h4><p>Inspect its text and revision history.</p></div>}</div></div>:<div className="project-changes">
     {requests.map(r=><article className="project-change-card" key={r.id}><div className="project-change-heading"><div><strong>{r.title}</strong><small>{r.changes.length} file(s) · {date(r.created_at)}</small></div><span className={"project-status "+r.status}>{r.status}</span></div><p>{r.reason}</p><div className="project-change-actions"><button className="project-secondary" onClick={()=>void inspect(r)}>Inspect before/after</button>{r.status==="pending"&&<><button disabled={busy} onClick={()=>void decide(r,"approve")}>Approve & apply</button><button className="project-danger" disabled={busy} onClick={()=>void decide(r,"reject")}>Reject</button></>}</div></article>)}
     {!requests.length&&<p className="project-muted">No change proposals yet.</p>}
     {review&&<section className="project-review-detail"><div className="project-panel-title"><h3>{review.request.title}</h3><button className="project-secondary" onClick={()=>setReview(null)}>Close</button></div><p>{review.request.reason}</p>{review.files.map(f=><div key={f.path}><h4>{f.path} · v{f.current_version} → proposed</h4><pre className="project-code project-diff">{f.diff||"No textual differences."}</pre></div>)}</section>}
    </div>}
   </>}</section>
  </div>
 </div>;
}
