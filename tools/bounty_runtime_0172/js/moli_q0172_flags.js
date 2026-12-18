(function(){
var C=__MOLI_CMD__,A=globalThis,O={ok:true,t:Date.now(),nonce:C.nonce||null,v:null},F="moli-bounty-result.json",M=9007199254740991,P=64,IT=[731,1330,1331,1332,1333,1335],T=29;
function V(v){O.v=v;return v}
function Z(s,r){return V({s:s,r:r})}
function E(e){return String(e&&e.message||e||"err").slice(0,140)}
function K(v){return (typeof v==="number"||typeof v==="string")&&v!==null&&v!==""&&isFinite(+v)}
function N(v,m){return typeof v==="string"?v.slice(0,m||90):(typeof v==="number"&&isFinite(v))||typeof v==="boolean"||v===null?v:null}
function I(v){return typeof v==="number"&&isFinite(v)&&Math.floor(v)===v}
function W(){try{O.t=Date.now();jsb.fileUtils.writeStringToFile(JSON.stringify(O),jsb.fileUtils.getWritablePath()+F);return true}catch(e){return false}}
function hook(){
var st=A.__moli0172;
if(st&&st.armed)return st;
if(!st)st=A.__moli0172={};
if(!st.armed){try{
var S=A.System;if(!S||typeof S.get!=="function")return null;
var Q=S.get("chunks:///_virtual/ScreenManager.js");
if(!Q||!Q.ScreenManager)return null;
var p=Q.ScreenManager.prototype,d=Object.getOwnPropertyDescriptor(p,"active");
if(!d||!d.get)return null;
var og=d.get,wg=function(){try{st.sm=this}catch(e){}return og.call(this)};
wg.__moli0172=true;
Object.defineProperty(p,"active",{get:wg,set:d.set,configurable:true});
st.armed=true;
}catch(e){return null}}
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
function calls(){var cs=A.__moliCB;if(!cs)cs=A.__moliCB={calls:{}};if(!cs.calls)cs.calls={};return cs.calls}
function PUT(cs,id,rc){
var ks=Object.keys(cs);
while(ks.length>=P){var j=0;for(var i=0;i<ks.length;i++){var e=cs[ks[i]];if(!e||e.s!=="pending"){j=i;break}}delete cs[ks[j]];ks=Object.keys(cs)}
cs[id]=rc;return rc;
}
function NUM(g,it){try{var n=g.itemNum(T,it);if(!K(n))return null;return +n}catch(e){return null}}
function plan(g,r){
var sk=[],o={f:r.f===true,n:K(r.n)?+r.n:null,t:K(r.t)?+r.t:null,items:[],skipped:sk};
if(typeof r.info==="string")o.info=r.info.slice(0,160);
if(!o.f||!r.data||typeof r.data!=="object")return o;
var tb=null;try{tb=g.quests&&g.quests.tables}catch(e){}
var cf=!!tb&&typeof tb.chaFullData==="function",ks=Object.keys(r.data),i,j;
for(i=0;i<ks.length;i++){try{
var key=String(ks[i]),row=r.data[key],e=null;
if(!row||typeof row!=="object"){sk.push({k:key.slice(0,32),r:"row"});continue}
if(cf){try{e=tb.chaFullData(row)}catch(er){e=null}}
if(!e||typeof e!=="object")e=row;
var qv=e.qid;if(qv===undefined||qv===null){qv=row.qid;if(qv===undefined||qv===null)qv=e.data&&e.data.id}
var qid=Number(qv);if(!isFinite(qid)||qid<=0||Math.floor(qid)!==qid||qid>M){sk.push({k:key.slice(0,32),r:"qid"});continue}
var st=Number(e.state);if(!isFinite(st))st=-1;st=Math.floor(st);
var kd=null,ku=true,rq=e.require;
if(Array.isArray(rq)){var ok=true,tp=[];for(j=0;j<rq.length;j++){var x=rq[j];if(!x||typeof x!=="object"||!I(x.kind)){ok=false;break}tp.push(x.kind)}if(ok&&tp.length){kd=tp;ku=false}}
var nm=null,d=e.data;if(d&&typeof d.name==="string")nm=d.name;else if(typeof e.name==="string")nm=e.name;else if(typeof row.name==="string")nm=row.name;
if(nm!==null)nm=nm.slice(0,120);
o.items.push({key:key,qid:qid,state:st,kinds:kd,kindsUnknown:ku,name:nm});
}catch(er){sk.push({k:String(ks[i]).slice(0,32),r:"err"})}}
return o;
}
function RF(c,cs){
if(typeof c.id!=="string"||!/^[A-Za-z0-9_-]{1,80}$/.test(c.id))return Z("refused","id");
var rc=cs[c.id];if(rc)return V(rc);
var k=c.k;if(!I(k)||k<0||k>5)return Z("refused","k");
var it=IT[k];
var x=ctx();if(x.e)return Z("unknown",x.e);
var g=x.g;if(typeof g.ask!=="function")return Z("unknown","no_ask");
var nb=NUM(g,it);
if(nb===null)return V({s:"refused",r:"item_unknown",flagCount:null,itemId:it,k:k});
if(nb<1)return V({s:"refused",r:"no_flag",flagCount:nb,itemId:it,k:k});
rc=PUT(cs,c.id,{s:"pending",at:Date.now()});
var pp;
try{pp=g.ask("initCBByItem",[k])}catch(err){rc.s="error";rc.r="ask_throw:"+E(err);rc.itemId=it;rc.k=k;rc.flagBefore=nb;rc.flagAfter=NUM(g,it);rc.at=Date.now();W();return V(rc)}
if(!pp||typeof pp.then!=="function"){rc.s="error";rc.r="ask_not_promise";rc.itemId=it;rc.k=k;rc.flagBefore=nb;rc.flagAfter=NUM(g,it);rc.at=Date.now();W();return V(rc)}
function tail(){rc.itemId=it;rc.k=k;rc.flagBefore=nb;rc.flagAfter=NUM(g,it);rc.consumed=(rc.flagAfter===null)?null:nb-rc.flagAfter;rc.at=Date.now();W()}
function fin(r){try{
if(r===undefined||r===null){rc.s="error";rc.r="empty_reply"}
else if(typeof r!=="object"){rc.s="error";rc.r="bad_reply"}
else{var o=plan(g,r);rc.s="resolved";rc.f=o.f;rc.n=o.n;rc.t=o.t;rc.items=o.items;rc.skipped=o.skipped;if(o.info!==undefined)rc.info=o.info}
}catch(er){rc.s="error";rc.r="parse:"+E(er)}
tail();
}
function bad(err){rc.s="rejected";rc.e=E(err);tail()}
try{pp.then(fin,bad)}catch(err){rc.s="error";rc.r="then_throw:"+E(err);tail()}
return V(rc);
}
function CNT(c){
var k=c.k;if(!I(k)||k<0||k>5)return Z("refused","k");
var it=IT[k],x=ctx();if(x.e)return Z("unknown",x.e);
var nb=NUM(x.g,it);
if(nb===null)return V({s:"ok",known:false,flagCount:null,itemId:it,k:k,r:"count_unknown"});
return V({s:"ok",known:true,flagCount:nb,itemId:it,k:k});
}
try{
if(C.op==="cbflagcount")CNT(C);
else if(C.op==="cbflag")RF(C,calls());
else Z("refused","op");
}catch(e){Z("unknown","re:"+E(e))}
if(!W())return "ERR write";
return JSON.stringify({ok:true,nonce:O.nonce});
})()
