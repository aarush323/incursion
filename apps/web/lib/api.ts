import {useCallback,useEffect,useState} from "react"
export class ApiError extends Error {constructor(message:string,public status:number){super(message)}}
export async function api<T>(path:string,data?:unknown,method=data===undefined?'GET':'POST'):Promise<T>{
 const headers=new Headers()
 if(method!=='GET'){
 const csrf=await fetch('/v1/auth/csrf',{cache:'no-store'})
 if(!csrf.ok)throw new Error('Cannot connect to Fieldmark. Please retry.')
 headers.set('X-CSRF-Token',(await csrf.json()).token)
 headers.set('Idempotency-Key',crypto.randomUUID())
 }
 if(data!==undefined&&!(data instanceof FormData))headers.set('Content-Type','application/json')
 const r=await fetch('/v1'+path,{method,cache:'no-store',headers,body:data instanceof FormData?data:JSON.stringify(data)})
 if(!r.ok){
 const value=await r.json().catch(()=>null)
 if(r.status===401&&!path.startsWith('/auth/'))window.location.replace('/login')
 throw new ApiError(typeof value?.detail==='string'?value.detail:'Unable to complete this request. Please try again.',r.status)
 }
 return (r.status===204?undefined:await r.json()) as T
}
export function useRead<T>(path:string|null,interval=0){
 const [value,setValue]=useState<{path:string,data?:T,error?:string}>()
 const [round,setRound]=useState(0)
 const refresh=useCallback(()=>setRound(v=>v+1),[])
 useEffect(()=>{
 if(!path)return
 let alive=true,timeout:number
 async function load(url:string){
 try{const data=await api<T>(url);if(alive)setValue({path:url,data})}
 catch(e){if(alive)setValue({path:url,error:explain(e)})}
 if(alive&&interval)timeout=window.setTimeout(()=>load(url),interval)
 }
 load(path)
 window.addEventListener('focus',refresh)
 return ()=>{alive=false;clearTimeout(timeout);window.removeEventListener('focus',refresh)}
 },[path,round,interval,refresh])
 return {data:value?.path===path?value?.data:undefined,error:value?.path===path?value?.error:undefined,refresh}
}
export const explain=(e:unknown)=>e instanceof ApiError?e.message:'Could not complete this action. Check your connection and retry.'
export function useTask(){
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 async function run(action:()=>Promise<void>){
 if(busy)return
 setBusy(true);setError('')
 try{await action()}catch(e){setError(explain(e))}finally{setBusy(false)}
 }
 return {run,busy,error,setError}
}
export const label=(key:string)=>key==='sql'?'SQL':key==='ml_experimentation'?'ML experimentation':key.replace(/_/g,' ').replace(/^./,v=>v.toUpperCase())
export const date=(x:string|number,hi=false)=>new Date(typeof x==='number'?x*1000:x).toLocaleDateString(hi?'hi-IN':'en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Kolkata'})
export const time=(x:string)=>new Date(x).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'})+' IST'
export const alias=(key:string)=>'FM–'+key.slice(0,6).toUpperCase()
export const sourceName=(source:string)=>({github:'GitHub',gitlab:'GitLab',huggingface:'Hugging Face',codeforces:'Codeforces',rings:'Rings',leetcode:'LeetCode',codechef:'CodeChef',atcoder:'AtCoder',pypi:'PyPI',kaggle:'Kaggle'} as Record<string,string>)[source]??label(source)
