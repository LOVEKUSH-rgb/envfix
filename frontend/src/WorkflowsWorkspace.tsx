import {useCallback,useEffect,useMemo,useState,type FormEvent} from "react";
import type {AuthClient} from "./app/auth-client";
import {WorkflowClient,type AgentWorkflow,type WorkflowInput,type WorkflowRun,type WorkflowSchedule,type WorkflowWebhook,type WorkflowWebhookDelivery,type CreatedWorkflowWebhook} from "./app/workflow-client";
import {ModelsClient,type ProviderConnection} from "./app/models-client";
import {SkillClient,type SkillPackage} from "./app/skill-client";
import WorkflowGraphEditor from "./WorkflowGraphEditor";
const message=(e:unknown)=>e instanceof Error?e.message:"Workflow request failed.";
const date=(s:string|null|undefined)=>s?new Date(s).toLocaleString():"—";
const pretty=(v:unknown)=>JSON.stringify(v,null,2);
export default function WorkflowsWorkspace({auth,workspaceId,role}:{auth:AuthClient;workspaceId:string;role:string}){
 const api=useMemo(()=>new WorkflowClient(auth),[auth]),models=useMemo(()=>new ModelsClient(auth),[auth]),skills=useMemo(()=>new SkillClient(auth),[auth]),admin=role==="owner"||role==="admin";
 const[webhooks,setWebhooks]=useState<WorkflowWebhook[]>([]),[deliveries,setDeliveries]=useState<WorkflowWebhookDelivery[]>([]),[createdHook,setCreatedHook]=useState<CreatedWorkflowWebhook|null>(null),[hookName,setHookName]=useState("GitHub events"),[hookEvents,setHookEvents]=useState("push, release.published");
 const[workflows,setWorkflows]=useState<AgentWorkflow[]>([]),[providers,setProviders]=useState<ProviderConnection[]>([]),[availableSkills,setAvailableSkills]=useState<SkillPackage[]>([]),[selected,setSelected]=useState(""),[runs,setRuns]=useState<WorkflowRun[]>([]),[schedule,setSchedule]=useState<WorkflowSchedule|null>(null),[scheduleMinutes,setScheduleMinutes]=useState("60");
 const[busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState("");
 const[name,setName]=useState("Daily research"),[description,setDescription]=useState(""),[goal,setGoal]=useState("Prepare a concise, evidence-based research brief about developer AI tools."),[providerId,setProviderId]=useState(""),[skillId,setSkillId]=useState(""),[model,setModel]=useState(""),[freeOnly,setFreeOnly]=useState(false),[budget,setBudget]=useState("0.05"),[steps,setSteps]=useState("8"),[orchestration,setOrchestration]=useState(false),[memory,setMemory]=useState(false);
 const refresh=useCallback(async()=>{if(!workspaceId)return;const[w,p,s]=await Promise.all([api.list(workspaceId),models.providers(workspaceId),skills.list(workspaceId)]);setWorkflows(w);setProviders(p.filter(x=>x.is_enabled));setAvailableSkills(s.filter(x=>x.enabled));setProviderId(current=>current||p.find(x=>x.is_enabled)?.id||"");setSelected(current=>w.some(x=>x.id===current)?current:w[0]?.id||"");},[workspaceId,api,models,skills]);
 const refreshRuns=useCallback(async()=>{if(!selected||!workspaceId){setRuns([]);return;}setRuns(await api.runs(workspaceId,selected));},[workspaceId,selected,api]);
 const refreshWebhooks=useCallback(async()=>{if(!selected||!workspaceId){setWebhooks([]);setDeliveries([]);return;}const rows=await api.webhooks(workspaceId,selected);setWebhooks(rows);if(rows.length)setDeliveries(await api.webhookDeliveries(workspaceId,selected,rows[0].id));else setDeliveries([]);},[workspaceId,selected,api]);
 const refreshSchedule=useCallback(async()=>{if(!selected||!workspaceId){setSchedule(null);return;}const value=await api.schedule(workspaceId,selected);setSchedule(value);if(value)setScheduleMinutes(String(value.interval_minutes));},[workspaceId,selected,api]);
 useEffect(()=>{let live=true;void refresh().catch(e=>{if(live)setError(message(e));});return()=>{live=false;};},[refresh]);
 useEffect(()=>{let live=true;void refreshRuns().catch(e=>{if(live)setError(message(e));});const timer=window.setInterval(()=>{if(document.visibilityState==="visible")void refreshRuns().catch(e=>{if(live)setError(message(e));});},5000);return()=>{live=false;window.clearInterval(timer);};},[refreshRuns]);
 useEffect(()=>{let live=true;void refreshSchedule().catch(e=>{if(live)setError(message(e));});return()=>{live=false;};},[refreshSchedule]);
 useEffect(()=>{let live=true;void refreshWebhooks().catch(e=>{if(live)setError(message(e));});return()=>{live=false;};},[refreshWebhooks]);
 async function act(fn:()=>Promise<unknown>,ok:string){setBusy(true);setError("");setNotice("");try{await fn();await refresh();await refreshRuns();await refreshSchedule();await refreshWebhooks();setNotice(ok);}catch(e){setError(message(e));}finally{setBusy(false);}}
 async function create(event:FormEvent){event.preventDefault();if(!providerId){setError("Connect an enabled provider in Models before creating a workflow.");return;}const maxSteps=Number(steps),maxBudget=budget.trim()?Number(budget):null;if(!Number.isInteger(maxSteps)||maxSteps<1||maxSteps>100){setError("Step limit must be between 1 and 100.");return;}if(maxBudget!==null&&(!Number.isFinite(maxBudget)||maxBudget<=0||maxBudget>1000)){setError("Budget must be greater than $0 and at most $1,000.");return;}const input:WorkflowInput={name:name.trim(),description:description.trim(),goal:goal.trim(),provider_connection_id:providerId,skill_package_id:skillId||null,model_override:model.trim()||null,free_only:freeOnly,budget_limit_usd:maxBudget,max_steps:maxSteps,orchestration_enabled:orchestration,memory_enabled:memory};await act(async()=>{const created=await api.create(workspaceId,input);setSelected(created.id);setName("New workflow");setDescription("");},"Reusable workflow saved.");}
 async function run(w:AgentWorkflow){await act(async()=>{await api.run(workspaceId,w.id,crypto.randomUUID());setSelected(w.id);},"Workflow queued as a durable agent task.");}
 async function toggle(w:AgentWorkflow){await act(()=>api.update(workspaceId,w.id,{enabled:!w.enabled}),w.enabled?"Workflow disabled.":"Workflow enabled.");}
 if(!workspaceId)return <div className="wf-panel">Select a workspace to continue.</div>;
 return <div className="wf-workspace">
  <header className="wf-heading"><div><h2>Reusable agent workflows</h2><p>Save a reviewed task configuration once, launch repeat runs, and inspect the durable agent execution behind each run.</p></div><button className="wf-secondary" disabled={busy} onClick={()=>void act(refresh,"Workflows refreshed.")}>Refresh</button></header>
  <div className="wf-notice">Manual and recurring runs enter the existing durable Agent queue, so worker leases, cancellation, checkpoints, approvals and free-only enforcement remain in effect. Schedules are bounded to 15 minutes through 30 days. Webhook triggers support one-time secrets, replay-window checks and delivery deduplication. Manual, scheduled and webhook runs execute the saved graph revision with durable node checkpoints and explicit approval gates.</div>
  {error&&<p className="wf-error" role="alert">{error}</p>}{notice&&<p className="wf-success" role="status">{notice}</p>}
  <div className="wf-layout">
   <section className="wf-panel"><div className="wf-panel-title"><h3>Saved workflows</h3><span>{workflows.length}</span></div>
    {workflows.map(w=><article className={selected===w.id?"wf-card selected":"wf-card"} key={w.id}><button className="wf-select" onClick={()=>setSelected(w.id)}><strong>{w.name}</strong><small>{w.description||"No description"}</small><span>{w.enabled?"Enabled":"Disabled"} · {w.free_only?"Free-only":"Provider policy"}</span></button><div className="wf-card-actions"><button disabled={!admin||busy||!w.enabled} onClick={()=>void run(w)}>Run now</button>{admin&&<button className="wf-secondary" disabled={busy} onClick={()=>void toggle(w)}>{w.enabled?"Disable":"Enable"}</button>}</div></article>)}
    {!workflows.length&&<p className="wf-muted">No saved workflows yet. Create one using the form.</p>}
   </section>
   <section className="wf-panel"><h3>Create a reusable workflow</h3><p className="wf-muted">This saves an agent-task configuration. The prompt is treated as untrusted input and is not executed as a shell command.</p>
    {!admin&&<p className="wf-muted">Only workspace owners and admins can create, disable or run workflows.</p>}
    {admin&&<form className="wf-form" onSubmit={create}>
     <label>Name<input required minLength={3} maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label><label>Description<input maxLength={500} value={description} onChange={e=>setDescription(e.target.value)}/></label>
     <label>Agent goal<textarea required minLength={10} maxLength={20000} rows={5} value={goal} onChange={e=>setGoal(e.target.value)}/></label>
     <label>Provider connection<select required value={providerId} onChange={e=>setProviderId(e.target.value)}><option value="">Choose enabled provider</option>{providers.map(p=><option key={p.id} value={p.id}>{p.label} · {p.provider} · {p.default_model}</option>)}</select></label>
     <label>Enabled skill (optional)<select value={skillId} onChange={e=>setSkillId(e.target.value)}><option value="">No skill</option>{availableSkills.map(s=><option key={s.id} value={s.id}>{s.name} · {s.version}</option>)}</select></label>
     <label>Model override (optional)<input maxLength={120} value={model} onChange={e=>setModel(e.target.value)} placeholder="Use provider default"/></label>
     <div className="wf-fields"><label>Maximum steps<input type="number" min="1" max="100" value={steps} onChange={e=>setSteps(e.target.value)}/></label><label>Spend cap in USD<input type="number" min="0.000001" max="1000" step="0.001" value={budget} onChange={e=>setBudget(e.target.value)} placeholder="Requires configured prices"/></label></div>
     <label className="wf-check"><input type="checkbox" checked={freeOnly} onChange={e=>setFreeOnly(e.target.checked)}/> Require verified OpenRouter free-only routing</label><label className="wf-check"><input type="checkbox" checked={orchestration} onChange={e=>setOrchestration(e.target.checked)}/> Enable bounded multi-agent orchestration</label><label className="wf-check"><input type="checkbox" checked={memory} onChange={e=>setMemory(e.target.checked)}/> Allow explicit workspace memory retrieval</label>
     <button disabled={busy||!providers.length}>{busy?"Saving…":"Save workflow"}</button>
    </form>}
   </section>
  </div>
  <WorkflowGraphEditor auth={auth} workspaceId={workspaceId} workflowId={selected} admin={admin}/>
  <section className="wf-panel"><div className="wf-panel-title"><div><h3>Recurring schedule</h3><p>Run this workflow automatically using the durable agent queue. Minimum interval: 15 minutes; maximum: 30 days.</p></div></div>
   {!selected&&<p className="wf-muted">Select a workflow to configure its schedule.</p>}
   {selected&&<div className="wf-schedule-controls">
    <label>Repeat every (minutes)<input type="number" min="15" max="43200" step="1" value={scheduleMinutes} onChange={e=>setScheduleMinutes(e.target.value)} disabled={!admin||busy}/></label>
    <div className="wf-card-actions">{admin&&<button disabled={busy||!selected} onClick={()=>void act(async()=>{const n=Number(scheduleMinutes);if(!Number.isInteger(n)||n<15||n>43200)throw new Error("Schedule interval must be between 15 minutes and 30 days.");await api.saveSchedule(workspaceId,selected,{interval_minutes:n,enabled:true});},"Recurring schedule saved.")}>{schedule?.enabled?"Update schedule":"Enable schedule"}</button>}
    {admin&&schedule?.enabled&&<button className="wf-secondary" disabled={busy} onClick={()=>void act(()=>api.saveSchedule(workspaceId,selected,{interval_minutes:schedule.interval_minutes,enabled:false}),"Schedule paused.")}>Pause</button>}
    {admin&&schedule&&<button className="wf-secondary" disabled={busy} onClick={()=>void act(()=>api.deleteSchedule(workspaceId,selected),"Schedule removed.")}>Remove</button>}</div>
    {schedule?<p className="wf-muted">Status: <strong>{schedule.enabled?"Active":"Paused"}</strong> · Next run: {date(schedule.next_run_at)} · Last run: {date(schedule.last_run_at)}</p>:<p className="wf-muted">No recurring schedule configured.</p>}
    {!admin&&<p className="wf-muted">Only workspace owners and admins can configure schedules.</p>}
   </div>}
  </section>
  <section className="wf-panel"><div className="wf-panel-title"><div><h3>Webhook triggers</h3><p>Connect external services to start this workflow. Secrets are shown only once when created or rotated.</p></div><button className="wf-secondary" disabled={busy||!selected} onClick={()=>void refreshWebhooks()}>Refresh</button></div>
   {!selected&&<p className="wf-muted">Select a workflow to manage webhook triggers.</p>}
   {selected&&admin&&<form className="wf-form" onSubmit={async e=>{e.preventDefault();const events=[...new Set(hookEvents.split(",").map(x=>x.trim()).filter(Boolean))];if(!events.length){setError("Add at least one event type.");return;}await act(async()=>{setCreatedHook(await api.createWebhook(workspaceId,selected,{name:hookName.trim(),event_types:events,enabled:true}));},"Webhook subscription created. Copy its secret now; it will not be shown again.");}}>
    <label>Subscription name<input required minLength={3} maxLength={120} value={hookName} onChange={e=>setHookName(e.target.value)}/></label><label>Allowed event types (comma-separated)<input required value={hookEvents} onChange={e=>setHookEvents(e.target.value)} placeholder="push, issue.opened"/></label><button disabled={busy}>Create webhook subscription</button>
   </form>}
   {createdHook&&<div className="wf-notice"><strong>Copy this one-time secret now</strong><pre>{createdHook.secret}</pre><p>Delivery endpoint: {createdHook.delivery_url}</p><button className="wf-secondary" onClick={()=>{void navigator.clipboard?.writeText(createdHook.secret);}}>Copy secret</button><button className="wf-secondary" onClick={()=>setCreatedHook(null)}>I saved it</button></div>}
   {webhooks.map(h=><article className="wf-card" key={h.id}><div><strong>{h.name}</strong><small>{h.event_types.join(", ")}</small><span>{h.enabled?"Enabled":"Disabled"} · {h.id.slice(0,8)}</span></div><div className="wf-card-actions">{admin&&<button className="wf-secondary" disabled={busy} onClick={()=>void act(()=>api.updateWebhook(workspaceId,selected,h.id,!h.enabled),h.enabled?"Webhook disabled.":"Webhook enabled.")}>{h.enabled?"Disable":"Enable"}</button>}{admin&&<button className="wf-secondary" disabled={busy} onClick={()=>void act(async()=>{setCreatedHook({...h,...await api.rotateWebhook(workspaceId,selected,h.id)});},"Webhook secret rotated; the previous secret is invalid.")}>Rotate secret</button>}{admin&&<button className="wf-secondary" disabled={busy} onClick={()=>void act(()=>api.deleteWebhook(workspaceId,selected,h.id),"Webhook deleted.")}>Delete</button>}</div></article>)}
   {selected&&!webhooks.length&&<p className="wf-muted">No webhook subscriptions configured.</p>}
   {deliveries.length>0&&<div><h4>Recent deliveries</h4>{deliveries.map(d=><p className="wf-muted" key={d.id}><strong>{d.event_type}</strong> · {d.event_id} · {d.status} · {date(d.received_at)}{d.error_summary?" · "+d.error_summary:""}</p>)}</div>}
   {!admin&&<p className="wf-muted">Only workspace owners and admins can manage webhook subscriptions.</p>}
  </section>
  <section className="wf-panel"><div className="wf-panel-title"><div><h3>Run history</h3><p>Choose a saved workflow to inspect its runs and underlying agent events.</p></div><button className="wf-secondary" disabled={busy||!selected} onClick={()=>void refreshRuns()}>Refresh runs</button></div>
   {!selected&&<p className="wf-muted">Select a workflow to see its run history.</p>}
   {runs.map(r=><details className="wf-run" key={r.id}><summary><span><strong>{r.status.replaceAll("_"," ")}</strong><small>Created {date(r.created_at)} · Run {r.id.slice(0,8)}</small></span><span>{r.task_id?"Agent task "+r.task_id.slice(0,8):"Submission pending"}</span></summary>
    <div className="wf-run-body"><p>Task status: <strong>{r.task?.status||r.status}</strong> · Completed: {date(r.completed_at)}</p>{r.error_summary&&<p className="wf-error">{r.error_summary}</p>}{r.task?.result&&<><h4>Agent result</h4><pre>{pretty(r.task.result)}</pre></>}{r.task?.events?.length?<><h4>Execution events</h4><ol>{r.task.events.map(e=><li key={e.id}><strong>{e.event_type}</strong> — {e.message}<small>{date(e.created_at)}</small></li>)}</ol></>:null}</div>
   </details>)}
   {selected&&!runs.length&&<p className="wf-muted">No runs yet. Use Run now to enqueue this workflow.</p>}
  </section>
 </div>;
}
