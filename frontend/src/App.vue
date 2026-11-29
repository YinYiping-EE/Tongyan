<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {api,useSession} from './api'
const session=useSession(), notice=ref('')
onMounted(()=>session.restore().catch(()=>{}))
async function logout(){try{await api('/auth/logout','POST');session.clear()}catch(e){notice.value=String(e)}}
</script>
<template><header><div class="bar"><RouterLink class="brand" to="/">同研 <small>Tongyan</small></RouterLink><nav><RouterLink to="/">项目库</RouterLink><RouterLink to="/publish">发布招募</RouterLink><template v-if="session.username"><span>{{session.username}}</span><button class="link" @click="logout">退出</button></template><RouterLink v-else to="/account">登录</RouterLink></nav></div></header><main><p v-if="notice" role="alert">{{notice}}</p><RouterView v-if="session.ready" :key="session.username"/></main></template>
