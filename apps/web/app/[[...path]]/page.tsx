import {cookies} from 'next/headers'
import {redirect} from 'next/navigation'
import {home} from '../../lib/routes'
import {Start} from '../../components/Start'
import Candidate from '../../components/Candidate'
import Employer from '../../components/Employer'
import Reviews from '../../components/Reviews'
import Verify from '../../components/Verify'
import EvaluationView from '../../components/EvaluationView'
import type {User} from '../../lib/types'
export const dynamic='force-dynamic'
export default async function Page({params}:{params:Promise<{path?:string[]}>}){
 const {path=[]}=await params
 if(path[0]==='verify')return <Verify key={path[1]} handle={path[1]}/>
 if(path[0]==='evaluation')return <EvaluationView/>
 const cookie=(await cookies()).get('fieldmark_session')?.value
 const base=process.env.FIELD_API_ORIGIN+'/v1/'
 const session=cookie?await fetch(base+'auth/me',{cache:'no-store',headers:{cookie:'fieldmark_session='+cookie}}):null
 const actor:User|undefined=session?.ok?await session.json():undefined
 if(!path.length||path[0]==='login'||(!actor&&path[0]==='invite')){
 if(actor&&path[0]==='login')redirect(home(actor))
 const {synthetic}=await (await fetch(base+'health',{cache:'no-store'})).json()
 return <Start user={actor} synthetic={synthetic} login={path.length?path[1]||'login':undefined} invite={path[0]==='invite'}/>
 }
 if(!actor)redirect('/login')
 if(actor.kind==='reviewer')return <Reviews user={actor}/>
 if(actor.kind==='manager')return <Employer path={path} user={actor}/>
 return <Candidate path={path} user={actor}/>
}
