import type {AuthClient} from "./auth-client";
export interface ProviderConnection {id:string;workspace_id:number;provider:string;label:string;default_model:string;input_cost_per_million_usd:number|null;output_cost_per_million_usd:number|null;key_hint:string;is_enabled:boolean;created_at:string;updated_at:string}
export interface ConnectionTest {connection_id:string;provider:string;status:string;credential_valid:boolean;default_model:string;default_model_available:boolean|null;model_count:number;latency_ms:number;checked_at:string;uses_model_tokens:boolean;message:string}
export interface ModelEntry {provider:string;connection_id:string|null;connection_label:string|null;model_id:string;name:string;availability:string;pricing_status:string;input_cost_per_million_usd:number|null;output_cost_per_million_usd:number|null;free_tier_status:string;automatic_free_routing:boolean;capabilities:{text:boolean|null;vision:boolean|null;tools:boolean|null;structured_output:boolean|null;context_length:number|null;local_agent_id?:string;local_agent_name?:string;ollama_inference_enabled?:boolean;device_online?:boolean;ollama_reachable?:boolean};source:string}
export interface ModelCatalog {workspace_id:number;refreshed_at:string;count:number;models:ModelEntry[];warnings:{provider:string;connection_id:string;message:string}[];capability_note:string;pricing_note:string}
export interface UsageItem {request_id:string;provider:string;model:string;prompt_tokens:number;completion_tokens:number;total_tokens:number;estimated_cost_usd:number|null;created_at:string}
export interface UsageAggregate {requests:number;total_tokens:number;estimated_cost_usd:number|null;priced_requests:number;unpriced_requests:number}
export interface UsageReport {items:UsageItem[];total_tokens:number;estimated_cost_usd:number|null;cost_estimates_complete:boolean;returned:number;period:{days:number;since:string;until:string;request_count:number;total_tokens:number;estimated_cost_usd:number|null;priced_requests:number;unpriced_requests:number;cost_estimates_complete:boolean};daily:{date:string;requests:number;total_tokens:number;estimated_cost_usd:number|null;priced_requests:number;unpriced_requests:number}[];providers:(UsageAggregate&{provider:string})[]}
export interface LocalAgent {id:string;name:string;platform:string;status:string;online:boolean;last_seen_at:string|null;ollama_reachable:boolean;models:string[];agent_version:string;created_at:string;ollama_inference_enabled:boolean}
export interface PairingCode {pairing_code:string;expires_at:string;workspace_id:number;instructions:string}
export class ModelsClient{
 constructor(private auth:AuthClient){}
 private root(w:string){return "/api/workspaces/"+encodeURIComponent(w);}
 providers(w:string):Promise<ProviderConnection[]>{return this.auth.request(this.root(w)+"/providers");}
 createProvider(w:string,p:{provider:string;label:string;default_model:string;api_key:string;input_cost_per_million_usd?:number;output_cost_per_million_usd?:number}):Promise<ProviderConnection>{return this.auth.request(this.root(w)+"/providers",{method:"POST",body:JSON.stringify(p)});}
 testProvider(w:string,id:string):Promise<ConnectionTest>{return this.auth.request(this.root(w)+"/providers/"+encodeURIComponent(id)+"/test",{method:"POST"});}
 setProvider(w:string,id:string,enabled:boolean):Promise<ProviderConnection>{return this.auth.request(this.root(w)+"/providers/"+encodeURIComponent(id)+(enabled?"/enable":"/disable"),{method:"POST"});}
 deleteProvider(w:string,id:string):Promise<void>{return this.auth.request(this.root(w)+"/providers/"+encodeURIComponent(id),{method:"DELETE"});}
 catalog(w:string):Promise<ModelCatalog>{return this.auth.request(this.root(w)+"/models/catalog");}
 providerCatalog(w:string,provider:"gemini"|"groq",id:string):Promise<{provider:string;count:number;models:{id:string;name:string;context_length:number|null}[];notice:string}>{return this.auth.request(this.root(w)+"/models/catalog/"+provider+"?connection_id="+encodeURIComponent(id));}
 usage(w:string,days=30,limit=50):Promise<UsageReport>{return this.auth.request(this.root(w)+"/models/usage?days="+days+"&limit="+limit);}
 agents(w:string):Promise<{items:LocalAgent[]}>{return this.auth.request("/local-agents/workspaces/"+encodeURIComponent(w));}
 createPairingCode(w:string,label:string):Promise<PairingCode>{return this.auth.request("/local-agents/workspaces/"+encodeURIComponent(w)+"/pairing-codes",{method:"POST",body:JSON.stringify({label})});}
 revokeAgent(w:string,id:string):Promise<{status:string;agent_id:string}>{return this.auth.request("/local-agents/workspaces/"+encodeURIComponent(w)+"/"+encodeURIComponent(id),{method:"DELETE"});}
 setInference(w:string,id:string,enabled:boolean):Promise<{agent_id:string;ollama_inference_enabled:boolean}>{return this.auth.request("/local-agents/workspaces/"+encodeURIComponent(w)+"/"+encodeURIComponent(id)+"/inference-capability?enabled="+enabled,{method:"PATCH"});}
 routing(w:string):Promise<{minimum_quality_samples:number;minimum_distinct_cases:number;evidence_window_runs:number;connections:{connection_id:string;provider:string;model:string;has_complete_pricing:boolean;quality:{quality_score:number|null;sample_count:number;distinct_case_count:number;run_count:number;eligible:boolean}}[];notes:string[]}>{return this.auth.request(this.root(w)+"/models/routing-profiles");}
}
