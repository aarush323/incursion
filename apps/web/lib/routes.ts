import type {User} from './types'
export function home(user:User){return user.kind==='manager'?'/work/roles':user.kind==='reviewer'?'/work/reviews':'/passport'}
