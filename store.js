/* Namespaced, local-only demo state. No network or account credentials. */
(() => {
  'use strict';
  const key = 'tongyan-demo-v1';
  const empty = () => ({profile:{name:'',major:'',skills:[],interest:'ai',hours:6,bio:''},saved:[],applications:[],listings:[],tasks:{},logs:[]});
  let data=empty(), warning='';
  function reload(){try {
    const raw=localStorage.getItem(key);
    if(raw){const value=JSON.parse(raw); if(!value||typeof value!=='object'||!['saved','applications','listings','logs'].every(k=>Array.isArray(value[k]))||!value.profile||!Array.isArray(value.profile.skills)||!value.tasks||typeof value.tasks!=='object')throw Error('invalid'); data=value;}
  } catch { warning='read'; }}
  reload();
  const clone=value=>JSON.parse(JSON.stringify(value));
  function change(fn){
    const next=clone(data);fn(next);
    try{localStorage.setItem(key,JSON.stringify(next));data=next;warning='';window.dispatchEvent(new Event('tongyan:statechange'));return true;}
    catch{warning='write';return false;}
  }
  const uid=()=>crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  const log=(state,action,project)=>{state.logs.unshift({id:uid(),action,project,at:new Date().toISOString()});state.logs=state.logs.slice(0,100);};
  function project(id){
    const base=window.TongyanData.projects.find(p=>p.id===id);
    if(base)return {...base,role:base.duty,status:'published',end:`2026-${base.deadline.slice(0,5).replace('.','-')}T23:59:00+08:00`,sample:true};
    return data.listings.find(p=>p.id===id);
  }
  window.TongyanStore={get:()=>clone(data),change,uid,log,project,reload,get warning(){return warning;}};
})();
