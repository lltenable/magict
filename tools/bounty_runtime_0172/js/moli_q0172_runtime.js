(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null};
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function N(v,m){return typeof v==="string"?v.slice(0,m||90):typeof v==="number"||typeof v==="boolean"||v===null?v:null}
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
 var q=g.quests,b=q&&q.book;
 if(!b||!b.questList||typeof b.questList.forEach!=="function")return {e:"no_quests"};
 return {a:a,g:g,b:b,q:q};
}
function G(x){
 if(x.e)return x.e;
 var a=x.a,g=x.g,bt=a.battle,p=g.player,hp=p.data&&p.data.currentHp;
 if(p.taskSweep!==false)return "sweep";
 if(a.inBattle!==false)return "in_bt";
 if(!bt||bt.fighting!==false)return "fighting";
 if(!a.move||a.move.walkable!==true)return "not_walkable";
 if(a.move.paused!==false)return "paused";
 if(!K(hp)||+hp<=0)return "player_hp_unknown_or_dead";
 return null;
}
function obs(){
 var x=ctx();if(x.e)return Z(x.e);
 var a=x.a,g=x.g,p=g.player,d=p.data,m=a.move,bt=a.battle,b=x.b,qs=[];
 var qn=+b.qn;
 if(!d||typeof d!=="object"||!K(d.id)||+d.id<=0||typeof d.name!=="string"||!d.name||!K(d.currentHp)||!K(d.posMapId))return Z("unknown","player");
 if(+d.posMapId<0||Math.floor(+d.posMapId)!==+d.posMapId)return Z("unknown","player");
 if(typeof p.taskSweep!=="boolean"||typeof a.inBattle!=="boolean"||!bt||typeof bt.fighting!=="boolean"||!m||typeof m.walkable!=="boolean"||typeof m.paused!=="boolean")return Z("unknown","scene");
 if(!K(a.mapId)||+a.mapId<0||Math.floor(+a.mapId)!==+a.mapId||!K(b.qn)||Math.floor(qn)!==qn)return Z("unknown","mapqn");
 var ks=["id","name","classId","pmLevel","exp","currentHp","currentMp","currentSp","posMapId","posX","posY"],out=[];
 for(var i=0;i<ks.length;i++){var vv=d[ks[i]];if(i===1?typeof vv!=="string"||!vv:!K(vv))return Z("unknown","p");out.push(N(vv,49))}
 try{
  b.questList.forEach(function(v,k){
   if(!v||!v.data||Number(v.data.type)!==9)return;
   var r=[N(v.qid!==undefined?v.qid:k,60),N(v.state,30),N(v.data.name,90),N(v.c,60),N(v.data.finishNpc,60),N(v.fName!==undefined?v.fName:v.data.fName,90),null,Array.isArray(v.questKill)?[]:null];
   if(Array.isArray(v.require)){r[6]=[];v.require.slice(0,49).forEach(function(e){if(e&&typeof e==="object"){var c=e.creature||{};r[6].push([N(e.id,60),N(e.kind,30),N(e.type,30),N(e.itemId,60),N(e.num,60),N(e.name,90),N(e.itemName,90),N(c.id,60),N(c.name,90)])}})}
   if(Array.isArray(v.questKill)){r[7]=[];v.questKill.slice(0,49).forEach(function(e){if(e&&typeof e==="object")r[7].push([N(e.creatureId,60),N(e.num,60)])})}
   qs.push(r);
  });
 }catch(e){return Z("unknown","qr:"+E(e))}
 return V({s:"ready",p:out,qn:qn,q:qs,sc:{m:+a.mapId,ib:a.inBattle,fg:bt.fighting,wk:m.walkable,pz:m.paused,sw:p.taskSweep}});
}
function npc(c){
 var x=ctx();if(x.e)return Z("unknown",x.e);
 var a=x.a,why=c.read===true?null:G(x);
 if(why)return Z("refused",why);
 var id=c.id;if(typeof id!=="number"||!isFinite(id)||id<=0||Math.floor(id)!==id)return Z("refused","n");
 var by=a.npcs&&a.npcs.byId;
 if(!by||typeof by.get!=="function")return Z("unknown","p");
 var t;try{t=by.get(id)}catch(e){return Z("error",E(e))}
 if(!t)return Z("refused","n");
 if(c.read===true)return V({s:"npc",id:id,x:N(t.x,60),y:N(t.y,60),busy:t.busy===true,m:N(a.mapId,30)});
 return Z("refused","click_disabled");
}
function move(c){
 var x=ctx(),w=G(x);if(w)return Z("refused",w);
 var a=x.a,m=a.move,fn=c.close===true?"closeTo":"routeTo";
 if(typeof c.x!=="number"||typeof c.y!=="number"||!isFinite(c.x)||!isFinite(c.y))return Z("refused","x");
 if(typeof c.expectMapId!=="number"||a.mapId!==c.expectMapId)return Z("refused","map");
 if(typeof m[fn]!=="function")return Z("refused","fn");
 try{m[fn](c.x,c.y);return V({s:"sent",method:fn})}catch(e){return Z("error",E(e))}
}
try{
 if(C.op==="observe")obs();
 else if(C.op==="npc")npc(C);
 else if(C.op==="move")move(C);
 else Z("refused","op");
}catch(e){Z("unknown","re:"+E(e))}
if(!W())return "ERR write";
return JSON.stringify({ok:true,nonce:O.nonce});
})()