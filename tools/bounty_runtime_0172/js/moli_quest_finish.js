(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null},F="moli-bounty-result.json";
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function N(v,m){return typeof v==="string"?v.slice(0,m||90):typeof v==="number"||typeof v==="boolean"?v:null}
function E(e){return String(e&&e.message||e||"err").slice(0,140)}
function K(v){return(typeof v==="number"||typeof v==="string")&&v!==null&&v!==""&&isFinite(+v)}
function W(){try{O.t=Date.now();jsb.fileUtils.writeStringToFile(JSON.stringify(O),jsb.fileUtils.getWritablePath()+F);return true}catch(e){return false}}
function X(){
 var mc=A.__mc,s=mc&&mc.screens,a=s&&s.active,g=a&&a.game,b=g&&g.quests&&g.quests.book;
 if(!s)return{e:"no_mc"};if(!a)return{e:"no_active"};if(a.name!=="world")return{e:"not_world"};
 if(!g||!g.player)return{e:"no_game"};if(!b||!b.questList||typeof b.questList.get!=="function")return{e:"no_quests"};return{a:a,g:g,b:b}
}
function G(x){
 if(x.e)return x.e;var a=x.a,m=a.move,p=x.g.player,hp=p.data&&p.data.currentHp;
 if(p.taskSweep!==false)return"sweep";if(a.inBattle!==false)return"in_battle";if(!a.battle||a.battle.fighting!==false)return"fighting";
 if(!m||m.walkable!==true)return"not_walkable";if(m.paused!==false)return"paused";if(!K(hp)||+hp<=0)return"player_hp_unknown_or_dead";return null
}
function FMT(z){
 var o={},ks=["c","flag","info","qid","qn"],i,k;
 if(!z||typeof z!=="object")return null;
 for(i=0;i<ks.length;i++){k=ks[i];if(z[k]!==undefined&&z[k]!==null&&typeof z[k]!=="object")o[k]=typeof z[k]==="string"?z[k].slice(0,140):z[k]}
 return o
}
function RESTORE(q,hadOwn,ownVal){
 try{if(hadOwn)q.onFinishQuest=ownVal;else delete q.onFinishQuest}catch(e){}
}
function run(c){
 var st=A.__mFin3||(A.__mFin3={calls:{}}),rc=st.calls[c.id];
 if(typeof c.id!=="string"||!/^[A-Za-z0-9_-]{1,80}$/.test(c.id))return Z("refused","id");
 if(rc)return V(rc);
 var x=X();if(x.e)return Z("unknown",x.e);
 var g=x.g,a=x.a,b=x.b,q=g.quests,qid=c.qid,n=c.n;
 if(typeof qid!=="number"||!isFinite(qid)||qid<=0||Math.floor(qid)!==qid||qid>9007199254740991)return Z("refused","bad_qid");
 if(typeof n!=="number"||!isFinite(n)||n<=0||Math.floor(n)!==n||n>9007199254740991)return Z("refused","bad_npc");
 if(!q||typeof q.finish!=="function")return Z("unknown","official_finish_missing");
 var why=G(x);if(why)return Z("refused",why);
 var e=b.questList.get(qid);
 if(!e)return Z("refused","gone");
 if(Number(e.state)!==104)return Z("refused","not_104");
 if(!e.data||Number(e.data.type)!==9)return Z("refused","not_bounty");
 if(Number(e.data.id)!==qid)return Z("refused","entry_id_mismatch");
 if(Number(e.data.finishNpc)!==n)return Z("refused","finishNpc_mismatch");
 if(Number(e.data.at)===2)return Z("refused","award_select_required");
 if(typeof q.onFinishQuest!=="function")return Z("unknown","official_onFinishQuest_missing");
 rc=st.calls[c.id]={s:"pending",at:Date.now()};
 function done(){rc.at=Date.now();O.v=rc;W()}
 var hadOwn=false,ownVal=null;
 try{hadOwn=Object.prototype.hasOwnProperty.call(q,"onFinishQuest");if(hadOwn)ownVal=q.onFinishQuest}catch(e){}
 var origOF=q.onFinishQuest,restored=false;
 function restore(){if(restored)return;restored=true;RESTORE(q,hadOwn,ownVal)}
 function wrapped(z){
  try{rc.p=FMT(z);rc.official=1;rc.rawAt=Date.now();W()}catch(e){rc.pe=E(e)}
  return origOF.apply(q,arguments)
 }
 try{q.onFinishQuest=wrapped}catch(e){delete st.calls[c.id];return Z("refused","onFinish_hook_failed:"+E(e))}
 var pp;
 try{pp=q.finish(e,-1,n)}catch(err){restore();rc.s="rejected";rc.e="official_throw:"+E(err);done();return V(rc)}
 if(!pp||typeof pp.then!=="function"){restore();rc.s="rejected";rc.e="official_nonpromise";done();return V(rc)}
 try{
  pp.then(function(ret){restore();rc.ret=ret===true;rc.has=!!b.questList.get(qid);rc.log=String(b.questLog||"").indexOf("|"+qid+"|")>=0;rc.qn=N(b.qn,30);rc.s="resolved";done()},
   function(err){restore();rc.s="rejected";rc.e="official_reject:"+E(err);done()})
 }catch(err){restore();rc.s="rejected";rc.e="official_then_throw:"+E(err);done();return V(rc)}
 return V(rc)
}
try{if(C.op==="questfinish")run(C);else Z("refused","op")}catch(e){Z("unknown","re:"+E(e))}
if(!W())return"ERR write";
return JSON.stringify({ok:true,nonce:O.nonce})
})()
