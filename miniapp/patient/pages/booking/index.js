const portal=require('../portal/controller');
const demo=require('./demo');
const {TOKEN}=require('../../utils/portal');
const defaults={...portal.data,...demo.data,realMode:true};
const handlers={};

for(const name of new Set([...Object.keys(portal),...Object.keys(demo)])){
  if(name==='data'||name==='onLoad'||name==='onShow')continue;
  handlers[name]=function(...args){return this.bookingController[name]?.apply(this,args);};
}

Page({
  ...handlers,
  data:defaults,
  onLoad(options){this.bookingOptions=options;},
  onShow(){
    const local=!wx.getStorageSync(TOKEN)&&wx.getStorageSync('adc-local-demo')===true;
    const controller=local?demo:portal;
    if(this.bookingController!==controller){
      this.bookingController=controller;
      this.setData({...defaults,...controller.data,realMode:!local});
      controller.onLoad?.call(this,this.bookingOptions);
    }
    return controller.onShow?.call(this);
  }
});
