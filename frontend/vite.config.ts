import {defineConfig} from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({base:'/tongyan/',plugins:[vue()],server:{host:'127.0.0.1',port:5173,strictPort:true,proxy:{'/tongyan/api/':'http://127.0.0.1:8000'}}})
