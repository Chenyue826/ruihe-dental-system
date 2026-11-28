<script setup lang="ts">
import {computed} from 'vue';
const p=defineProps<{page:number;total:number;size?:number;busy?:boolean}>();
const emit=defineEmits<{change:[page:number]}>();
const pages=computed(()=>Math.max(1,Math.ceil(p.total/(p.size||20))));
</script>
<template><div class="pager" aria-label="分页"><span>共 {{total}} 条 · 第 {{page}} 页，共 {{pages}} 页</span><div><button class="btn small" :disabled="busy||page<=1" @click="emit('change',page-1)">上一页</button><button class="btn small" :disabled="busy||page>=pages" @click="emit('change',page+1)">下一页</button></div></div></template>
