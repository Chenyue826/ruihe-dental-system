import {onMounted,onUnmounted,ref} from 'vue';
// Serial polling pauses in hidden tabs and while forms/editors are being used.
export function useRefresh(refresh:()=>Promise<void>,paused:()=>boolean,ms=15000){
  const notice=ref(''),last=ref('');let timer:ReturnType<typeof setInterval>,running=false,closed=false;
  async function tick(){
    if(closed||running||document.hidden||paused())return;
    const active=document.activeElement;
    if(active&&['INPUT','TEXTAREA','SELECT'].includes(active.tagName))return;
    running=true;
    try{await refresh();if(!closed){last.value=new Date().toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'});notice.value='';}}
    catch{if(!closed)notice.value='暂时无法自动更新，请检查连接或手动刷新。';}
    finally{running=false;}
  }
  onMounted(()=>{timer=setInterval(tick,ms);window.addEventListener('online',tick);document.addEventListener('visibilitychange',tick);});
  onUnmounted(()=>{closed=true;clearInterval(timer);window.removeEventListener('online',tick);document.removeEventListener('visibilitychange',tick);});
  return {last,notice};
}
