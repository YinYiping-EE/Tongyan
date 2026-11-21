import {defineStore} from 'pinia'
export interface Role {name:string;capacity:number;min_hours:number;accepts_beginners:boolean;prerequisites:string;responsibilities:string;required_skills:string[]}
export interface Project {id:number;title:string;category:string;direction:string;goal:string;expected_output:string;starts_at:string;ends_at:string;deadline:string;status:string;roles:Role[]}
export async function api(path:string,method='GET',body?:unknown) {
  const headers:Record<string,string>={}
  if(body!==undefined) headers['Content-Type']='application/json'
  if(method!=='GET' && useSession().csrf) headers['X-CSRF-Token']=useSession().csrf
  const r=await fetch('/tongyan/api/v1'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body)})
  if(!r.ok) {
    if(r.status===401) useSession().clear()
    throw new Error((await r.json()).message || '请求失败')
  }
  return r.status===204?null:r.json()
}
export const useSession=defineStore('session',{
  state:()=>({username:'',csrf:'',ready:false}),
  actions:{clear(){this.username='';this.csrf=''},async restore(){
    try{Object.assign(this,await api('/auth/me'))}finally{this.ready=true}
  }}
})
