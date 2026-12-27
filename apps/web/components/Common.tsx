'use client'
import Link from 'next/link'
import {useEffect,useRef,useState} from 'react'
import {Check,Copy,LoaderCircle,LogOut,X} from 'lucide-react'
import {api,label,useTask} from '../lib/api'
import type {User} from '../lib/types'

const ROLE_LABEL:Record<User['kind'],string>={candidate:'Candidate',manager:'Hiring manager',reviewer:'Reviewer'}

export function Brand(){
return <Link className="brand" href="/" aria-label="Fieldmark home"><svg width="36" height="28" viewBox="0 0 36 28" fill="currentColor" aria-hidden><path d="M0 25 12 4l4.5 8L9 25zM12 25 25 2l11 23h-7l-5-11-6 11z"/></svg>Fieldmark</Link>
}
export function Notice({error}:{error?:string}){
 return error?<p className="notice" role="alert">{error}</p>:null
}
export function Loading({error}:{error?:string}){
 return error?<Notice error={error}/>:<p className="loading" role="status"><LoaderCircle className="spin" size={18}/>Loading…</p>
}
export function Status({value}:{value:string}){
 const tone=['clear','complete','approved','supported','active','verified','pass'].includes(value)?'green':['flagged','failed','rejected','contradicted'].includes(value)?'red':['pending','partial','review','waitlisted','incomplete'].includes(value)?'amber':'blue'
 return <span className={'status '+tone}>{label(value)}</span>
}
export function SignOut({user}:{user:User}){
 const {run,busy,error}=useTask()
 return <div className="account"><span className="avatar">{user.alias[0]}</span><span className="accountText"><span className="account-name">{user.alias}</span><span className="accountRole">{ROLE_LABEL[user.kind]}</span></span><button className="icon" disabled={busy} aria-label="Sign out" title="Sign out" onClick={()=>run(async()=>{await api('/auth/logout',{});location.replace('/')})}><LogOut size={17}/></button><Notice error={error}/></div>
}
export function CopyButton({value,text='Copy link'}:{value:string;text?:string}){
 const [status,setStatus]=useState('')
 return <button className="secondary" onClick={async()=>{try{await navigator.clipboard.writeText(value);setStatus('Copied')}catch{setStatus('Select link to copy')}setTimeout(()=>setStatus(''),2400)}}>{status==='Copied'?<Check/>:<Copy/>}{status||text}</button>
}
export function Dialog({title,close,children}:{title:string;close:()=>void;children:React.ReactNode}){
 const ref=useRef<HTMLDialogElement>(null)
 useEffect(()=>{const d=ref.current!;d.showModal();return()=>d.close()},[])
 return <dialog ref={ref} aria-label={title} onCancel={close}><header className="dialogHead"><h2>{title}</h2><button className="icon" aria-label="Close" onClick={close}><X/></button></header><div className="dialogBody">{children}</div></dialog>
}
export function Meter({level}:{level:number|null}){
 return <span aria-label={level==null?'Unknown':'Level '+level+' of 4'} className="meter">{[1,2,3,4].map(i=><i key={i} className={level!=null&&level>=i?'filled':''}/>)}</span>
}
