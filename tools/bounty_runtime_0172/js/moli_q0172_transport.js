(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null};
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function E(e){return String(e&&e.message||e||"err").slice(0,140)}
function K(v){return (typeof v==="number"||typeof v==="string")&&v!==null&&v!==""&&isFinite(+v)}
function W(){try{O.t=Date.now();jsb.fileUtils.writeStringToFile(JSON.stringify(O),jsb.fileUtils.getWritablePath()+"moli-bounty-result.json");return true}catch(e){return false}}
function hook(){
 var st=A.__moli0172;
 if(st&&st.armed)return st;
 if(!st)st=A.__moli0172={};
 if(!st.armed){
  try{
   var S=A.System;if(!S||typeof S.get!=="function")return null;
   var M=S.get("chunks:///_virtual/ScreenManager.js");
   if(!M||!M.ScreenManager)return null;
   var proto=M.ScreenManager.prototype,d=Object.getOwnPropertyDescriptor(proto,"active");
   if(!d||!d.get)return null;
   var og=d.get;
   var wg=function(){try{st.sm=this}catch(e){}return og.call(this)};
   wg.__moli0172=true;
   Object.defineProperty(proto,"active",{get:wg,set:d.set,configurable:true});
   st.armed=true;
  }catch(e){return null}
 }
 return st;
}
function ctx(){
 var st=hook();if(!st)return {e:"no_mc"};
 var sm=st.sm||(A.__probeSM&&A.__probeSM.inst);
 if(!sm)return {e:"no_active"};
 var a=sm.current;if(!a)return {e:"no_active"};
 if(a.name!=="world")return {e:"not_world"};
 var g=a.game;if(!g||!g.player)return {e:"no_game"};
 return {a:a,g:g};
}
function G(x){
 var a=x.a,g=x.g,p=g.player,hp=p.data&&p.data.currentHp,bt=a.battle;
 if(p.taskSweep!==false)return "sweep";
 if(a.inBattle!==false)return "in_bt";
 if(!bt||bt.fighting!==false)return "fighting";
 if(!a.move||a.move.walkable!==true)return "not_walkable";
 if(a.move.paused!==false)return "paused";
 if(!K(hp)||+hp<=0)return "player_hp_unknown_or_dead";
 return null;
}
function run(c){
 var x=ctx();if(x.e)return Z("unknown",x.e);
 var why=G(x);if(why)return Z("refused",why);
 var a=x.a,g=x.g,tm=c.toMap,tids=[1515,2946,1363,2948,2949,2950,3722,4942,4941];
 if(typeof tm!=="number"||!isFinite(tm)||tm<=0||Math.floor(tm)!==tm)return Z("refused","bad_map");
 if(tm===49)return Z("refused","guild_map");
 if(tm===a.mapId)return Z("refused","same_map");
 if(typeof c.expectMapId!=="number"||a.mapId!==c.expectMapId)return Z("refused","map_changed");
 if(a.templateId!==a.mapId)return Z("refused","instance");
 var tr=a.links&&a.links.transport,e=tr&&tr.env;
 if(!e||typeof e.itemNum!=="function"||typeof e.useTransport!=="function"||typeof g.useTransport!=="function")return Z("unknown","no_transport_env");
 var led=false,bsy=true;
 try{led=e.leadsTeam()===true}catch(er){led=true}
 try{bsy=e.busy()===true}catch(er){bsy=true}
 if(led)return Z("refused","leads_team");
 if(bsy)return Z("refused","busy");
 var free=0;
 try{for(var i=0;i<tids.length;i++){var n=+e.itemNum(tids[i]);if(isFinite(n)&&n>0)free+=n}}catch(er){return Z("unknown","item_check:"+E(er))}
 if(!(free>0))return Z("refused","no_free_timed_pass");
 try{g.useTransport(tm,false);return V({s:"sent",method:"useTransport",mapId:tm,by:false,freePass:true})}catch(er){return Z("error",E(er))}
}
try{
 if(C.op!=="transport")Z("refused","op");
 else run(C);
}catch(e){Z("unknown","re:"+E(e))}
if(!W())return "ERR write";
return JSON.stringify({ok:true,nonce:O.nonce});
})()