<script setup lang="ts">
import {onMounted,reactive,ref} from 'vue'
import {api,useSession,type Role,type Project} from './api'
const session=useSession(),drafts=ref<Project[]>([]),error=ref(''),notice=ref(''),busy=ref(false)
const role=():Role=>({name:'',capacity:1,min_hours:4,accepts_beginners:true,prerequisites:'',responsibilities:'',required_skills:[]})
function blank(){return {title:'',category:'学生科研',direction:'ai',goal:'',expected_output:'',starts_at:'',ends_at:'',deadline:'',roles:[role()]}}
const form=reactive(blank()), editing=ref<number|null>(null)
function localTime(value:string){
  const d=new Date(value)
  return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
function edit(p:Project){
  editing.value=p.id
  Object.assign(form,{title:p.title,category:p.category,direction:p.direction,goal:p.goal,expected_output:p.expected_output,
    starts_at:localTime(p.starts_at),ends_at:localTime(p.ends_at),deadline:localTime(p.deadline),
    roles:p.roles.map(({name,capacity,min_hours,accepts_beginners,prerequisites,responsibilities,required_skills})=>
      ({name,capacity,min_hours,accepts_beginners,prerequisites,responsibilities,required_skills:[...required_skills]}))})
  document.querySelector('#project-form')?.scrollIntoView()
}
async function refresh(){drafts.value=await api('/projects/mine')}
onMounted(()=>{if(session.username)refresh().catch(e=>error.value=String(e))})
async function save(){
  busy.value=true;error.value='';notice.value=''
  try{const iso=(s:string)=>new Date(s).toISOString()
    const p=await api(editing.value?'/projects/'+editing.value:'/projects',editing.value?'PUT':'POST',{...form,starts_at:iso(form.starts_at),ends_at:iso(form.ends_at),deadline:iso(form.deadline)})
    drafts.value=[p,...drafts.value.filter(old=>old.id!==p.id)];editing.value=null;Object.assign(form,blank());notice.value='草稿已保存，请核对岗位后确认发布。'
  }catch(e){error.value=String(e)}finally{busy.value=false}
}
async function publish(p:Project){busy.value=true;error.value='';try{await api('/projects/'+p.id+'/publish','POST');p.status='published';notice.value='项目已发布，可在项目库查看。'}catch(e){error.value=String(e)}finally{busy.value=false}}
</script>
<template><h1>发布招募</h1><RouterLink v-if="!session.username" to="/account?next=publish">登录后发布招募</RouterLink><template v-else>
<p v-if="error" role="alert">{{error}}</p><p v-if="notice" role="status">{{notice}}</p>
<article v-for="p in drafts" :key="p.id"><small>{{p.status==='draft'?'草稿':'招募中'}}</small><h2>{{p.title}}</h2><p v-for="r in p.roles" :key="r.name">{{r.name}} · 每周 {{r.min_hours}} 小时 · {{r.capacity}} 人 · {{r.prerequisites}}</p><button class="link" v-if="p.status==='draft'" :disabled="busy" @click="edit(p)">编辑草稿</button><button v-if="p.status==='draft'" :disabled="busy" @click="publish(p)">确认发布</button></article>
<form id="project-form" @submit.prevent="save"><h2>{{editing?'编辑草稿':'新建项目'}}</h2><label>项目名称<input v-model="form.title" required minlength="5" maxlength="60"></label><div class="grid"><label>项目类别<select v-model="form.category"><option v-for="s in ['学生科研','学科竞赛','大创','课程项目']" :key="s">{{s}}</option></select></label><label>方向<select v-model="form.direction"><option value="ai">人工智能</option><option value="web">软件与 Web</option><option value="hardware">嵌入式与硬件</option></select></label></div>
<label>项目目标<textarea v-model="form.goal" required/></label><label>预期成果<input v-model="form.expected_output" required></label>
<div class="grid"><label>开始时间<input type="datetime-local" v-model="form.starts_at" required></label><label>结束时间<input type="datetime-local" v-model="form.ends_at" required></label><label>招募截止<input type="datetime-local" v-model="form.deadline" required></label></div>
<fieldset v-for="(r,i) in form.roles" :key="i"><legend>岗位 {{i+1}}</legend><label>岗位名称<input v-model="r.name" required minlength="2" maxlength="30"></label><div class="grid"><label>招募人数<input type="number" v-model.number="r.capacity" min="1" max="20" required></label><label>每周最低投入（小时）<input type="number" v-model.number="r.min_hours" min="0.5" max="40" step="any" required></label></div>
<label class="check"><input type="checkbox" v-model="r.accepts_beginners">接收新手</label><label>所需基础<input v-model="r.prerequisites" required></label><label>技能标签（逗号分隔，选填）<input :value="r.required_skills.join(', ')" @change="r.required_skills=($event.target as HTMLInputElement).value.split(/[,，]/).map(s=>s.trim()).filter(Boolean)"></label><label>主要职责<input v-model="r.responsibilities" required></label><button class="link" type="button" v-if="form.roles.length>1" @click="form.roles.splice(i,1)">移除岗位</button></fieldset>
<button type="button" class="link" @click="form.roles.push(role())">添加岗位</button> <button :disabled="busy">保存草稿</button></form></template></template>
