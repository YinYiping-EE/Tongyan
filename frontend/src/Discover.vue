<script setup lang="ts">
import {ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {api,type Project} from './api'
const route=useRoute(),router=useRouter()
const direction=ref(String(route.query.direction||'')),hours=ref(Number(route.query.max_hours)||40),beginners=ref(route.query.beginners==='true')
const items=ref<Project[]>([]),more=ref(false),busy=ref(false),error=ref(''),page=ref(1)
let sequence=0
async function load(){
  const seq=++sequence;busy.value=true;error.value=''
  try{
    const query=new URLSearchParams({direction:direction.value,max_hours:String(hours.value),beginners:String(beginners.value),page:String(page.value)})
    const data=await api('/projects?'+query)
    if(seq===sequence){items.value=data.items;more.value=data.has_more}
  }catch(e){if(seq===sequence){error.value=String(e);items.value=[];more.value=false}}
  finally{if(seq===sequence)busy.value=false}
}
function filter(){page.value=1;router.replace({query:{direction:direction.value||undefined,max_hours:String(hours.value),beginners:beginners.value?'true':undefined}});load()}
watch(page,load,{immediate:true})
</script>
<template><h1>项目库</h1><form class="filters" @submit.prevent="filter"><label>项目方向<select v-model="direction"><option value="">全部方向</option><option value="ai">人工智能</option><option value="web">软件与 Web</option><option value="hardware">嵌入式与硬件</option></select></label><label>每周最多投入（小时）<input v-model.number="hours" type="number" min="0.5" max="40" step="any" required></label><label class="check"><input v-model="beginners" type="checkbox">只看接收新手</label><button>筛选</button></form>
<p v-if="error" role="alert">{{error}}</p><p v-else-if="busy" role="status">正在查询…</p><p v-else-if="!items.length">没有符合条件的招募岗位。</p>
<article v-for="p in items" :key="p.id"><small>{{p.category}} · 截止 {{new Date(p.deadline).toLocaleDateString()}}</small><h2>{{p.title}}</h2><p>{{p.goal}}</p><p>预期成果 · {{p.expected_output}}</p>
<section v-for="r in p.roles" :key="r.name" class="role"><strong>{{r.name}}</strong><span>{{r.accepts_beginners?'接收新手':'需要相关经验'}} · 每周 {{r.min_hours}} 小时 · 招 {{r.capacity}} 人</span><p>所需基础 · {{r.prerequisites}}</p><p>主要职责 · {{r.responsibilities}}</p></section></article>
<div v-if="page>1||more"><button :disabled="page<=1||busy" @click="page--">上一页</button> 第 {{page}} 页 <button :disabled="!more||busy" @click="page++">下一页</button></div></template>
