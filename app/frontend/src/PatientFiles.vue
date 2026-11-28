<script setup lang="ts">
import {ref,onMounted} from 'vue';
import {api,key} from './api';
const props=defineProps<{visitId:number}>();
const items=ref<any[]>([]),busy=ref(false),error=ref(''),pending=ref<any>(null);
async function load(){items.value=await api('/visits/'+props.visitId+'/patient-files');}
onMounted(()=>load().catch((e:any)=>error.value=e.message));
async function choose(e:Event){const f=(e.target as HTMLInputElement).files?.[0];pending.value=null;if(!f)return;if(f.size>512*1024){error.value='单个附件最多512KB，请先压缩影像或PDF。';return;}try{const data=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('文件读取失败'));reader.readAsDataURL(f);});pending.value={name:f.name,data,request_key:key()};error.value='';}catch(e:any){error.value=e.message;}}
async function upload(){if(busy.value||!pending.value)return;busy.value=true;error.value='';try{await api('/visits/'+props.visitId+'/patient-files','POST',pending.value);pending.value=null;await load();}catch(e:any){error.value=e.message;}finally{busy.value=false;}}
async function toggle(f:any){if(busy.value)return;busy.value=true;error.value='';try{await api('/patient-files/'+f.id+'/publication','POST',{published:!f.published,revision:f.revision,request_key:key()});await load();}catch(e:any){error.value=e.message;}finally{busy.value=false;}}
</script>
<template><section style="border-top:1px solid #d9e2eb;margin-top:24px;padding-top:18px"><h3>患者资料附件</h3><p class="form-hint">最多 5 份，每份不超过 512 KB。支持 PDF、PNG 和 JPEG，附件需单独发布。</p><p v-if="error" class="inline-error">{{error}}</p><div v-for="f in items" :key="f.id" class="row-actions" style="padding:10px 0;justify-content:space-between"><span>{{f.name}} · {{Math.ceil(f.bytes/1024)}}KB · {{f.published?'患者可见':'未发布'}}</span><button type="button" class="btn small" :disabled="busy" @click="toggle(f)">{{f.published?'撤回公开':'发布给患者'}}</button></div><input type="file" accept=".pdf,.png,.jpg,.jpeg" :disabled="busy" aria-label="选择患者资料附件" @change="choose"/><button type="button" class="btn" :disabled="busy||!pending" @click="upload">上传附件（暂不公开）</button></section></template>
