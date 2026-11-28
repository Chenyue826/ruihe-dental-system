<script setup lang="ts">
import { onMounted, onUnmounted, ref, getCurrentInstance } from 'vue';
import Icon from './Icon.vue';
const props=defineProps<{ title: string; wide?: boolean; busy?: boolean; error?: string; dirty?: boolean }>();
const instanceId=getCurrentInstance()!.uid;
function close(){if(props.busy)return;if(props.dirty&&!window.confirm('内容尚未保存，确定放弃本次修改？'))return;emit('close');}
const emit = defineEmits<{ close: [] }>();
const box = ref<HTMLElement>();
let old: Element | null = null;
function keys(e: KeyboardEvent) {
  if (e.key === 'Escape') { e.preventDefault(); close(); }
  if (e.key === 'Tab' && box.value) {
    const elements = [...box.value.querySelectorAll<HTMLElement>('button:not([disabled]), input:not([type=hidden]), select, textarea, a[href]')].filter(x => x.offsetParent);
    if (!elements.length) return;
    if (e.shiftKey && document.activeElement === elements[0]) { e.preventDefault(); elements.at(-1)?.focus(); }
    else if (!e.shiftKey && document.activeElement === elements.at(-1)) { e.preventDefault(); elements[0]?.focus(); }
  }
}
onMounted(() => { box.value?.querySelectorAll<HTMLElement>('.field').forEach((field,i)=>{const label=field.querySelector('label');const control=field.querySelector('input,select,textarea');if(label&&control&&!label.contains(control)){if(!control.id)control.id='field-'+instanceId+'-'+i;label.setAttribute('for',control.id);}}); old = document.activeElement; document.body.style.overflow = 'hidden'; window.addEventListener('keydown', keys); box.value?.querySelector<HTMLElement>('input,select,textarea,button')?.focus(); });
onUnmounted(() => { document.body.style.overflow = ''; window.removeEventListener('keydown', keys); if (old instanceof HTMLElement && old.isConnected) old.focus(); });
</script>
<template><Teleport to="body"><div class="overlay"><section ref="box" class="dialog" :class="{ wide }" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div class="dialog-head"><div><h2 id="modal-title">{{ title }}</h2><p class="dialog-label">瑞禾口腔 · 门诊管理</p></div><button :disabled="busy" aria-label="关闭窗口" @click="close"><Icon name="close" /></button></div><div class="dialog-body"><slot /><div v-if="error" class="form-error" role="alert">{{ error }}</div></div><div class="dialog-foot"><slot name="footer" /></div></section></div></Teleport></template>
