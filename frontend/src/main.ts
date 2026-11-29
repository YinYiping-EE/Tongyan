import {createApp} from 'vue'
import {createPinia} from 'pinia'
import {createRouter,createWebHistory} from 'vue-router'
import App from './App.vue'
import Discover from './Discover.vue'
import Account from './Account.vue'
import Publish from './Publish.vue'
import './styles.css'
const router=createRouter({history:createWebHistory('/tongyan/'),routes:[
  {path:'/',component:Discover},{path:'/account',component:Account},{path:'/publish',component:Publish}
]})
createApp(App).use(createPinia()).use(router).mount('#app')
