import { describe, expect, it, vi } from "vitest";
import { AuthClient, type FetchLike } from "./auth-client";
import { ChatClient, buildConversationPrompt, chatModelOptions, formatChatUsage, modelValue, pollLocalInference, supportsVisionModel, type ChatMessage, type ModelCatalogItem } from "./chat-client";
const catalog: ModelCatalogItem[] = [
 {provider:"openrouter",connection_id:"or",connection_label:"OpenRouter",model_id:"gemma:free",name:"Gemma",availability:"connected",pricing_status:"verified_zero_price",free_tier_status:"verified_zero_price_free_variant"},
 {provider:"openrouter",connection_id:"or",connection_label:"OpenRouter",model_id:"openrouter/free",name:"Free router",availability:"connected",pricing_status:"verified_zero_price",free_tier_status:"provider_managed_free_router"},
 {provider:"groq",connection_id:"groq",model_id:"llama",name:"Llama",availability:"connected",pricing_status:"unknown",free_tier_status:"unknown_account_and_model_pricing"},
 {provider:"ollama",connection_id:null,model_id:"qwen",name:"Qwen",availability:"local_ready",pricing_status:"local_hardware_not_metered",free_tier_status:"local_hardware_cost",capabilities:{local_agent_id:"agent-ready"}},
 {provider:"ollama",connection_id:null,model_id:"offline",name:"Offline",availability:"local_offline",pricing_status:"local_hardware_not_metered",free_tier_status:"local_hardware_cost",capabilities:{local_agent_id:"agent-offline"}},
];
describe("React chat model selection",()=>{
 it("offers connected cloud models and only ready local devices with honest price labels",()=>{
  const options=chatModelOptions(catalog,false);
  expect(options.map(x=>x.config.model)).toEqual(["gemma:free","openrouter/free","llama","qwen"]);
  expect(options.find(x=>x.config.model==="llama")?.label).toContain("pricing unknown");
  expect(options.find(x=>x.config.model==="qwen")?.label).toContain("cost not metered");
  expect(options.some(x=>x.config.model==="offline")).toBe(false);
 });
 it("offers one OpenRouter free router per connection and no paid candidates",()=>{
  const options=chatModelOptions(catalog,true);
  expect(options).toHaveLength(1);
  expect(options[0].config).toMatchObject({provider:"openrouter",model:"openrouter/free",free_only:true});
  expect(options[0].label).toContain("no paid fallback");
 });
 it("creates stable model identities for conversation pinning",()=>{
  expect(modelValue({source:"local",agent_id:"a1",provider:"ollama",model:"qwen",free_only:false})).toBe("local|a1|qwen");
 });
});
describe("conversation prompt and usage",()=>{
 it("uses the most recent twelve messages and labels their roles",()=>{
  const messages=Array.from({length:14},(_,i)=>({id:String(i),sequence:i+1,role:i%2?"assistant":"user",content:"message-"+i} as ChatMessage));
  const prompt=buildConversationPrompt(messages);
  expect(prompt).toContain("User: message-2");expect(prompt).toContain("Assistant: message-13");expect(prompt).not.toContain("message-1\n");
 });
 it("does not imply local or unknown costs are zero",()=>{
  expect(formatChatUsage({total_tokens:22,estimated_cost_usd:null},"openai")).toBe("22 tokens · cost unavailable");
  expect(formatChatUsage({total_tokens:22,estimated_cost_usd:null,cost_note:"not measured"},"ollama")).toContain("local hardware cost not measured");
 });
});
describe("local inference polling",()=>{
 it("waits for queued work and returns a completed response",async()=>{
  const getStatus=vi.fn().mockResolvedValueOnce({request_id:"r",provider:"ollama",model:"qwen",status:"queued"}).mockResolvedValueOnce({request_id:"r",provider:"ollama",model:"qwen",status:"completed",content:"Hello"});
  const wait=vi.fn(async()=>undefined);
  await expect(pollLocalInference({getStatus,wait,attempts:3})).resolves.toMatchObject({status:"completed",content:"Hello"});
  expect(wait).toHaveBeenCalledTimes(1);
 });
 it("surfaces failed requests without provider fallback",async()=>{
  await expect(pollLocalInference({getStatus:async()=>({request_id:"r",provider:"ollama",model:"qwen",status:"failed",error:"Device unavailable"}),wait:async()=>undefined})).rejects.toThrow("Device unavailable");
 });
 it("bounds polling when a device never completes",async()=>{
  await expect(pollLocalInference({getStatus:async()=>({request_id:"r",provider:"ollama",model:"qwen",status:"running"}),wait:async()=>undefined,attempts:2})).rejects.toThrow("request remains queued");
 });
 it("honors cancellation before polling",async()=>{
  const controller=new AbortController();controller.abort();const getStatus=vi.fn();
  await expect(pollLocalInference({getStatus,signal:controller.signal})).rejects.toMatchObject({name:"AbortError"});
  expect(getStatus).not.toHaveBeenCalled();
 });
});
describe("workspace ChatClient API contract",()=>{
 function setup(){
  const storage={value:"session-token",getItem(){return this.value},setItem(_k:string,v:string){this.value=v},removeItem(){this.value=""}};
  const fetcher=vi.fn<FetchLike>().mockResolvedValue(new Response(JSON.stringify({id:"conversation-1"}),{status:201,headers:{"Content-Type":"application/json"}}));
  return {api:new ChatClient(new AuthClient("https://api.example.com",storage,fetcher)),fetcher};
 }
 it("creates a workspace conversation with the source-matched payload and bearer token",async()=>{
  const {api,fetcher}=setup();
  await api.createConversation("42",{source:"cloud",connection_id:"conn-1",provider:"openai",model:"gpt-test",free_only:false});
  expect(fetcher.mock.calls[0][0]).toBe("https://api.example.com/api/workspaces/42/chat/conversations");
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({model_source:"cloud",connection_id:"conn-1",model:"gpt-test"});
  expect(new Headers(fetcher.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer session-token");
 });
 it("sends explicit free-only and preflight policy to the cloud gateway",async()=>{
  const {api,fetcher}=setup();
  await api.generateCloud("42",{source:"cloud",connection_id:"or-1",provider:"openrouter",model:"openrouter/free",free_only:true},"prompt",512,.01);
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({connection_id:"or-1",model:"openrouter/free",free_only:true,max_output_tokens:512,preflight_cost_limit_usd:.01});
 });
 it("queues local inference through the selected paired device",async()=>{
  const {api,fetcher}=setup();
  await api.queueLocal("42",{source:"local",agent_id:"agent-1",provider:"ollama",model:"qwen",free_only:false},"prompt",256);
  expect(fetcher.mock.calls[0][0]).toBe("https://api.example.com/api/workspaces/42/models/local-generate");
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({local_agent_id:"agent-1",model:"qwen",max_output_tokens:256});
 });
});


describe("streaming chat transport", () => {
 it("preserves conversation roles and incrementally delivers deltas", async () => {
  const storage={value:"session-token",getItem(){return this.value},setItem(_k:string,v:string){this.value=v},removeItem(){this.value=""}};
  const encoder=new TextEncoder();
  const body=new ReadableStream<Uint8Array>({start(controller){
   controller.enqueue(encoder.encode('data: {"type":"delta","content":"Hello"}\n\n'));
   controller.enqueue(encoder.encode('data: {"type":"done","provider":"openai","model":"gpt-test","usage":{"total_tokens":8}}\n\n'));
   controller.close();
  }});
  const fetcher=vi.fn<FetchLike>().mockResolvedValue(new Response(body,{status:200,headers:{"Content-Type":"text/event-stream"}}));
  const api=new ChatClient(new AuthClient("https://api.example.com",storage,fetcher));
  const deltas:string[]=[];
  const result=await api.streamCloud("42",{source:"cloud",connection_id:"conn-1",provider:"openai",model:"gpt-test",free_only:false},[
   {role:"user",content:"Hi"},{role:"assistant",content:"Hello"},{role:"user",content:"Again"}
  ],512,undefined,new AbortController().signal,value=>deltas.push(value));
  expect(deltas).toEqual(["Hello"]);
  expect(result).toMatchObject({provider:"openai",model:"gpt-test",usage:{total_tokens:8}});
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({messages:[
   {role:"user",content:"Hi"},{role:"assistant",content:"Hello"},{role:"user",content:"Again"}
  ]});
  expect(String(fetcher.mock.calls[0][0])).toContain("/models/generate-stream");
 });
 it("surfaces provider errors without silently switching models", async () => {
  const storage={value:"session-token",getItem(){return this.value},setItem(_k:string,v:string){this.value=v},removeItem(){this.value=""}};
  const encoder=new TextEncoder();
  const body=new ReadableStream<Uint8Array>({start(controller){
   controller.enqueue(encoder.encode('data: {"type":"error","message":"Rate limit reached"}\n\n'));controller.close();
  }});
  const fetcher=vi.fn<FetchLike>().mockResolvedValue(new Response(body,{status:200}));
  const api=new ChatClient(new AuthClient("https://api.example.com",storage,fetcher));
  await expect(api.streamCloud("42",{source:"cloud",connection_id:"conn-1",provider:"openai",model:"gpt-test",free_only:false},[
   {role:"user",content:"Hi"}
  ],512,undefined,new AbortController().signal,()=>undefined)).rejects.toThrow("Rate limit reached");
 });

 it("sends only explicitly selected conversation attachments with the cloud stream", async () => {
  const storage={value:"session-token",getItem(){return this.value},setItem(_k:string,v:string){this.value=v},removeItem(){this.value=""}};
  const encoder=new TextEncoder();
  const body=new ReadableStream<Uint8Array>({start(controller){
   controller.enqueue(encoder.encode('data: {"type":"delta","content":"Read"}\n\n'));
   controller.enqueue(encoder.encode('data: {"type":"done","provider":"openai","model":"gpt-test","usage":{"total_tokens":8}}\n\n'));
   controller.close();
  }});
  const fetcher=vi.fn<FetchLike>().mockResolvedValue(new Response(body,{status:200,headers:{"Content-Type":"text/event-stream"}}));
  const api=new ChatClient(new AuthClient("https://api.example.com",storage,fetcher));
  await api.streamCloud("42",{source:"cloud",connection_id:"conn-1",provider:"openai",model:"gpt-test",free_only:false},[
   {role:"user",content:"Summarize this"}
  ],512,undefined,new AbortController().signal,()=>undefined,"conversation-1",["attachment-1"]);
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({
   conversation_id:"conversation-1", attachment_ids:["attachment-1"]
  });
 });

 it("confirms vision only for exact allowlisted provider/model pairs", () => {
  expect(supportsVisionModel({source:"cloud",provider:"openai",model:"gpt-4o",connection_id:"c",free_only:false})).toBe(true);
  expect(supportsVisionModel({source:"cloud",provider:"openai",model:"gpt-3.5-turbo",connection_id:"c",free_only:false})).toBe(false);
  expect(supportsVisionModel({source:"local",provider:"ollama",model:"llava",agent_id:"a",free_only:false})).toBe(false);
  expect(supportsVisionModel(null)).toBe(false);
 });
});
