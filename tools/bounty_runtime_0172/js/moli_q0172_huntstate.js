(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null};
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function E(e){return String(e&&e.message||e||"err").slice(0,140)}
function W(){try{O.t=Date.now();jsb.fileUtils.writeStringToFile(JSON.stringify(O),jsb.fileUtils.getWritablePath()+"moli-bounty-result.json");return true}catch(e){return false}}
function K(v){return (typeof v==="number"&&isFinite(v))||(typeof v==="string"&&v.trim()!==""&&isFinite(+v))}
function I(v){return typeof v==="number"&&isFinite(v)&&Math.floor(v)===v?v:null}
function hook(){
 var st=A.__moli0172;
 if(!st)st=A.__moli0172={};
 try{
  var S=A.System;if(!S||typeof S.get!=="function")return st.sm?st:null;
  var M=S.get("chunks:///_virtual/ScreenManager.js");
  if(!M||!M.ScreenManager)return st.sm?st:null;
  var proto=M.ScreenManager.prototype;if(!proto)return st.sm?st:null;
  var installed=false,d=Object.getOwnPropertyDescriptor(proto,"active");
  if(d&&typeof d.get==="function"&&!d.get.__moli0172){
   var og=d.get;
   var wg=function(){try{st.sm=this}catch(e){}return og.call(this)};
   wg.__moli0172=true;
   Object.defineProperty(proto,"active",{get:wg,set:d.set,configurable:true});
   installed=true;
  }
  var names=["place","show","popup","overlay","closePopups"];
  for(var i=0;i<names.length;i++){
   var k=names[i],md=Object.getOwnPropertyDescriptor(proto,k);
   if(!md||typeof md.value!=="function"||md.value.__moli0172)continue;
   var wrap=(function(f){var wf=function(){try{st.sm=this}catch(e){}return f.apply(this,arguments)};wf.__moli0172=true;return wf})(md.value);
   try{Object.defineProperty(proto,k,{value:wrap,writable:md.writable,configurable:md.configurable,enumerable:md.enumerable});installed=true}catch(e){}
  }
  if(installed)st.armed=true;
  return st;
 }catch(e){return st.sm?st:null}
}
function ctx(){
 var st=hook();
 var sm=(st&&st.sm)||(A.__probeSM&&A.__probeSM.inst);
 if(!st&&!sm)return {e:"no_mc"};
 if(!sm)return {e:"no_active_getter"};
 var a=sm.current;if(!a)return {e:"no_active"};
 if(a.name!=="world")return {e:"not_world"};
 var g=a.game;if(!g||!g.player)return {e:"no_game"};
 return {a:a,g:g};
}
function read(){
 var x=ctx();if(x.e)return Z("unknown",x.e);
 var a=x.a,g=x.g,q=g.auto,p=g.player.data;
 var qo=typeof q==="object"&&q!==null;
 var ao=qo&&typeof q.auto==="boolean";
 var bo=typeof a.battle==="object"&&a.battle!==null;
 var po=typeof p==="object"&&p!==null;
 return V({
  s:"ok",
  auto:ao?q.auto:null,
  autoShown:qo&&typeof q.shown==="boolean"?q.shown:null,
  autoPlayed:qo&&typeof q.played==="number"&&isFinite(q.played)?q.played:null,
  autoKnown:ao,
  inBattle:typeof a.inBattle==="boolean"?a.inBattle:null,
  fighting:bo&&typeof a.battle.fighting==="boolean"?a.battle.fighting:null,
  mapId:I(a.mapId),
  templateId:I(a.templateId),
  taskSweep:typeof g.player.taskSweep==="boolean"?g.player.taskSweep:null,
  hp:po&&K(p.currentHp)?+p.currentHp:null,
  posX:po&&K(p.posX)?+p.posX:null,
  posY:po&&K(p.posY)?+p.posY:null
 });
}
try{
 if(C.op!=="autostate")Z("unknown","op");
 else read();
}catch(e){Z("unknown","re:"+E(e))}
if(!W())return "ERR write";
return JSON.stringify({ok:true,nonce:O.nonce});
})()
