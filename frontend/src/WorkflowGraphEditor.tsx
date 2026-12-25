import {useEffect,useMemo,useRef,useState} from "react";
import type {AuthClient} from "./app/auth-client";
import {WorkflowClient,type WorkflowGraph,type WorkflowGraphNode} from "./app/workflow-client";

const labels:Record<string,string>={"trigger.manual":"Manual trigger","trigger.schedule":"Schedule trigger","trigger.webhook":"Webhook trigger","agent.execute":"Agent step","condition":"Condition","approval":"Approval gate"};
const newId=()=> "node-"+crypto.randomUUID().slice(0,8);
const initial:WorkflowGraph={version:1,nodes:[{id:"trigger",type:"trigger.manual",label:"Manual trigger",config:{}},{id:"agent",type:"agent.execute",label:"Run agent",config:{}}],edges:[{source:"trigger",target:"agent",label:""}]};
export default function WorkflowGraphEditor({auth,workspaceId,workflowId,admin}:{auth:AuthClient;workspaceId:string;workflowId:string;admin:boolean}){
 const api=useMemo(()=>new WorkflowClient(auth),[auth]);
 const [graph,setGraph]=useState<WorkflowGraph>(initial),[revision,setRevision]=useState(1),[busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState(""),[from,setFrom]=useState("trigger"),[to,setTo]=useState("agent"),[edgeLabel,setEdgeLabel]=useState("true");
 const alive=useRef(true),request=useRef(0),operation=useRef(0);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;request.current+=1;operation.current+=1;};},[]);
 useEffect(()=>{const scope=workspaceId,id=workflowId;operation.current+=1;setBusy(false);setNotice("");const requestId=++request.current;if(!id){setGraph(initial);setRevision(1);setError("");return()=>{request.current+=1;};}setError("");void api.graph(scope,id).then(value=>{if(alive.current&&requestId===request.current){setGraph(value.graph);setRevision(value.revision);setFrom(value.graph.nodes[0]?.id||"");setTo(value.graph.nodes[1]?.id||"");}}).catch(e=>{if(alive.current&&requestId===request.current)setError(e instanceof Error?e.message:"Could not load graph.");});return()=>{request.current+=1;};},[api,workspaceId,workflowId]);
 const updateNode=(id:string,patch:Partial<WorkflowGraphNode>)=>setGraph(current=>({...current,nodes:current.nodes.map(node=>node.id===id?{...node,...patch}:node)}));
 const addNode=(type:string)=>{if(graph.nodes.length>=24)return;const id=newId();const node:WorkflowGraphNode={id,type,label:labels[type],config:type==="agent.execute"?{instruction:"Describe this agent step."}:type==="condition"?{expression:'content contains "success"'}:{}};setGraph(current=>{const previous=current.nodes[current.nodes.length-1];return {...current,nodes:[...current.nodes,node],edges:[...current.edges,{source:previous.id,target:id,label:previous.type==="condition"?"true":""}]};});setFrom(graph.nodes[graph.nodes.length-1]?.id||"");setTo(id);};
 const connect=()=>{if(!from||!to||from===to||graph.edges.some(edge=>edge.source===from&&edge.target===to))return;setGraph(current=>({...current,edges:[...current.edges,{source:from,target:to,label:graph.nodes.find(node=>node.id===from)?.type==="condition"?edgeLabel:""}]}));};
 const removeNode=(id:string)=>{if(graph.nodes.find(node=>node.id===id)?.type.startsWith("trigger."))return;setGraph(current=>({...current,nodes:current.nodes.filter(node=>node.id!==id),edges:current.edges.filter(edge=>edge.source!==id&&edge.target!==id)}));};
 async function save(){const scope=workspaceId,id=workflowId,requestId=++operation.current;setBusy(true);setError("");setNotice("");try{const result=await api.saveGraph(scope,id,{revision,graph});if(!alive.current||requestId!==operation.current||scope!==workspaceId||id!==workflowId)return;setGraph(result.graph);setRevision(result.revision);setNotice("Graph definition saved.");}catch(e){if(alive.current&&requestId===operation.current&&scope===workspaceId&&id===workflowId)setError(e instanceof Error?e.message:"Graph could not be saved.");}finally{if(alive.current&&requestId===operation.current&&scope===workspaceId&&id===workflowId)setBusy(false);}}
 if(!workflowId)return <section className="wf-panel"><h3>Visual workflow graph</h3><p className="wf-muted">Select a saved workflow to edit its graph.</p></section>;
 return <section className="wf-panel wf-graph-panel">
  <div className="wf-panel-title"><div><h3>Visual workflow graph</h3><p>Build a bounded, typed graph. Definitions are versioned and validated by the server.</p></div><span>Revision {revision}</span></div>
  <div className="wf-graph-callout">Saved graph revisions are snapshotted when a run starts. Agent nodes execute in dependency order, conditions select labelled true/false branches, approval gates pause for a human decision, and completed nodes resume from durable checkpoints.</div>
  {error&&<p className="wf-error" role="alert">{error}</p>}{notice&&<p className="wf-success" role="status">{notice}</p>}
  <div className="wf-graph-toolbar">{(["agent.execute","condition","approval"] as const).map(type=><button key={type} className="wf-secondary" disabled={!admin||busy||graph.nodes.length>=24} onClick={()=>addNode(type)}>{type==="agent.execute"?"＋ Agent step":type==="condition"?"＋ Condition":"＋ Approval gate"}</button>)}</div>
  <div className="wf-graph-canvas" aria-label="Workflow graph nodes">
   {graph.nodes.map((node,index)=><article className="wf-graph-node" key={node.id}>
    <div className="wf-graph-node-head"><span>{labels[node.type]||node.type}</span><small>#{index+1}</small></div>
    <label>Node label<input disabled={!admin||busy} maxLength={100} value={node.label} onChange={event=>updateNode(node.id,{label:event.target.value})}/></label>
    {node.type.startsWith("trigger.")&&<label>Trigger type<select disabled={!admin||busy} value={node.type} onChange={event=>updateNode(node.id,{type:event.target.value,label:labels[event.target.value]})}><option value="trigger.manual">Manual</option><option value="trigger.schedule">Schedule</option><option value="trigger.webhook">Webhook</option></select></label>}
    {node.type==="agent.execute"&&<label>Step instruction<textarea disabled={!admin||busy} maxLength={2000} rows={2} value={String(node.config.instruction||"")} onChange={event=>updateNode(node.id,{config:{...node.config,instruction:event.target.value}})}/></label>}
    {node.type==="condition"&&<label>Condition expression<textarea disabled={!admin||busy} maxLength={2000} rows={2} value={String(node.config.expression||"")} placeholder={'content contains "success"'} onChange={event=>updateNode(node.id,{config:{...node.config,expression:event.target.value}})}/></label>}
    <small className="wf-graph-id">{node.id}</small>
    {admin&&!node.type.startsWith("trigger.")&&<button className="wf-secondary" disabled={busy} onClick={()=>removeNode(node.id)}>Remove node</button>}
   </article>)}
  </div>
  <div className="wf-graph-connect"><strong>Connect nodes</strong><div><label>From<select disabled={!admin||busy} value={from} onChange={event=>setFrom(event.target.value)}>{graph.nodes.map(node=><option key={node.id} value={node.id}>{node.label}</option>)}</select></label><label>To<select disabled={!admin||busy} value={to} onChange={event=>setTo(event.target.value)}>{graph.nodes.map(node=><option key={node.id} value={node.id}>{node.label}</option>)}</select></label>{graph.nodes.find(node=>node.id===from)?.type==="condition"&&<label>Branch<select disabled={!admin||busy} value={edgeLabel} onChange={event=>setEdgeLabel(event.target.value)}><option value="true">True</option><option value="false">False</option></select></label>}<button className="wf-secondary" disabled={!admin||busy||!from||!to||from===to} onClick={connect}>Add connection</button></div>
   {graph.edges.map((edge,index)=><p key={index}>{graph.nodes.find(node=>node.id===edge.source)?.label||edge.source} → {graph.nodes.find(node=>node.id===edge.target)?.label||edge.target}{edge.label?` · ${edge.label}`:""}<button className="wf-link-button" disabled={!admin||busy} onClick={()=>setGraph(current=>({...current,edges:current.edges.filter((_,i)=>i!==index)}))}>Remove</button></p>)}
  </div>
  <div className="wf-graph-footer"><span className="wf-muted">{graph.nodes.length}/24 nodes · {graph.edges.length}/48 connections · cycle-free graph required</span>{admin&&<button disabled={busy} onClick={()=>void save()}>{busy?"Saving…":"Save graph definition"}</button>}</div>
  {!admin&&<p className="wf-muted">Only workspace owners and admins can edit graph definitions.</p>}
 </section>;
}
