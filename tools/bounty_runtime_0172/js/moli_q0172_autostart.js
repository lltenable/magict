(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null};
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function E(e){return String(e&&e.message||e||"err").slice(0,140)}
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
 var st=hook();
 var sm=(st&&st.sm)||(A.__probeSM&&A.__probeSM.inst);
 if(!st&&!sm)return {e:"no_mc"};
 if(!sm)return {e:"no_active"};
 var a=sm.current;if(!a)return {e:"no_active"};
 if(a.name!=="world")return {e:"not_world"};
 var g=a.game;if(!g)return {e:"no_game"};
 return {a:a,g:g};
}
function run(c){
 var x=ctx();if(x.e)return Z("unknown",x.e);
 var a=x.a,g=x.g,au=g.auto;
 if(!au||typeof au!=="object")return Z("refused","no_auto_state");
 if(typeof au.startAuto!=="function")return Z("unknown","auto_api_unavailable");
 var known=typeof au.auto==="boolean";
 var inBattle=(typeof a.inBattle==="boolean")?a.inBattle:null;
 var mapId=(typeof a.mapId==="number"&&isFinite(a.mapId))?a.mapId:null;
 if(!known)return Z("unknown","auto_state_unknown");
 if(au.auto===true)return V({s:"already_on",auto:true,autoKnown:true,autoShown:typeof au.shown==="boolean"?au.shown:null,autoPlayed:typeof au.played==="number"&&isFinite(au.played)?au.played:null,inBattle:inBattle,mapId:mapId});
 if(au.auto!==false)return Z("unknown","auto_state_not_boolean");
 var before={auto:false,shown:typeof au.shown==="boolean"?au.shown:null,played:typeof au.played==="number"&&isFinite(au.played)?au.played:null};
 try{au.startAuto()}catch(er){return Z("error","start_auto_throw:"+E(er))}
 return V({s:"called",before:false,after:(au.auto===true),auto:(au.auto===true),autoKnown:(typeof au.auto==="boolean"),autoShown:typeof au.shown==="boolean"?au.shown:null,autoPlayed:typeof au.played==="number"&&isFinite(au.played)?au.played:null,inBattle:inBattle,mapId:mapId,beforeShown:before.shown,beforePlayed:before.played});
}
try{
 if(C.op!=="autostart")Z("refused","op");
 else run(C);
}catch(e){Z("unknown","re:"+E(e))}
if(!W())return "ERR write";
return JSON.stringify({ok:true,nonce:O.nonce});
})()
