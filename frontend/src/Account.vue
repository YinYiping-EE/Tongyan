<script setup lang="ts">
import {ref} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {api,useSession} from './api'
const session=useSession(), router=useRouter(), route=useRoute()
const register=ref(false),username=ref(''),password=ref(''),invite=ref(''),error=ref(''),busy=ref(false)
async function submit(){
  busy.value=true;error.value=''
  try{
    const data={username:username.value,password:password.value}
    if(register.value) await api('/auth/register','POST',{...data,invite_code:invite.value})
    Object.assign(session,await api('/auth/login','POST',data))
    await router.push(route.query.next==='publish'?'/publish':'/')
  }catch(e){error.value=String(e)}finally{busy.value=false}
}
</script>
<template><section class="narrow"><h1>{{register?'邀请码注册':'登录同研'}}</h1><form @submit.prevent="submit">
<label>账号名<input v-model="username" required pattern="[a-zA-Z0-9_]{6,24}" title="6 至 24 位字母、数字或下划线" autocomplete="username"></label>
<label>密码<input v-model="password" type="password" required minlength="8" maxlength="64" :autocomplete="register?'new-password':'current-password'"></label>
<label v-if="register">邀请码<input v-model="invite" required autocomplete="off"></label><p role="alert" v-if="error">{{error}}</p>
<button :disabled="busy">{{register?'注册并登录':'登录'}}</button><button type="button" class="link" @click="register=!register;error=''">{{register?'已有账号，去登录':'使用邀请码注册'}}</button></form></section></template>
