// Offline V8-like fixture: runs the actual minified payload against fake __mc/jsb.
// Never connects to a process. Usage: node node_runtime_fixture.cjs <case>
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const tpl = fs.readFileSync(path.join(__dirname, '..', 'js', 'moli_bounty_runtime.js'), 'utf8');
const gate = (s) => s;
function makeBook(quests) {
  const m = new Map();
  for (const q of quests) m.set(String(q.qid), q);
  return m;
}
function baseGame(quests, over = {}) {
  const netCalls = [];
  let autoVal = over.auto === undefined ? true : over.auto;
  let autoStarts = 0;
  const player = { taskSweep: false, data: { id: 33540, name: 'trrrgts', classId: 1, pmLevel: 80, exp: 1, currentHp: 500, currentMp: 50, currentSp: 10, posMapId: 16, posX: 1600, posY: 500 } };
  const book = { qn: over.qn === undefined ? 40 : over.qn, questList: makeBook(quests) };
  const calls = [];
  const npc = { id: 826, x: 1404, y: 786 };
  const active = {
    name: over.activeName || 'world', game: null, mapId: 16, templateId: 16, inBattle: false, charState: 1,
    battle: { fighting: false }, move: { walkable: true, paused: false, walker: { objX: 1600, objY: 500, posX: 1600, posY: 500, isWalking: false }, routeTo(x,y){calls.push(['routeTo',x,y]);}, closeTo(x,y){calls.push(['closeTo',x,y]);} },
    npcs: { byId: new Map([[826,npc]]) }, clicker: { click(t){calls.push(['click', t.id]); return 'sent';} },
  };
  const g = { player, quests: { book }, auto: { get auto(){return autoVal;}, startAuto(){autoStarts++; autoVal=true;} }, net: { call(m,a){netCalls.push([m,a]); if (over.net) return over.net(m,a); if (m==='initCB') return Promise.resolve({f:true,n:1,data:{'2':{c:2,qid:1437,state:102}}}); if(m==='takeCBQuest'){book.questList.set('1437',{qid:1437,state:103,c:2,data:{name:'捣乱的动物',type:9,finishNpc:277},require:[],questKill:[]}); return Promise.resolve({f:true,i:a[0]});} if(m==='finishQuest'){book.questList.delete('1431'); return Promise.resolve({c:0,flag:true,qid:1431,qn:40});} } } };
  active.game = g;
  return { g, active, book, calls, netCalls, get autoStarts(){return autoStarts;} };
}
function run(cmd, env, opts={}) {
  const written = {};
  const jsb = { fileUtils: { getWritablePath(){return 'mem://';}, writeStringToFile(txt,p){written[p]=txt; return true;} } };
  const context = vm.createContext(Object.assign({ jsb, console, Date, JSON, Math, isFinite, Number, String, Array, Object, Promise }, env));
  const code = tpl.replace('__MOLI_CMD__', JSON.stringify(cmd));
  const ret = vm.runInContext(code, context, {timeout: 1000});
  return { ret, written, out: written['mem://moli-bounty-result.json'] ? JSON.parse(written['mem://moli-bounty-result.json']) : null };
}
module.exports = { run, baseGame };
if (require.main === module) {
  const env = baseGame([
    {qid:'1431',state:104,c:2,data:{name:'ready1',type:9,finishNpc:465},require:[{id:1,kind:2,type:12,itemId:285,num:1,creature:{id:285,name:'蜂'}}],questKill:[{creatureId:'285',num:'-63'}]},
    {qid:'1429',state:103,c:2,data:{name:'progress',type:9,finishNpc:277},require:[{id:2,kind:2,type:12,itemId:285,num:20,creature:{id:285,name:'蜂'}}],questKill:[{creatureId:'285',num:'6'}]},
    {qid:'1415',state:103,c:2,data:{name:'collect',type:9,finishNpc:31},require:[{id:3,kind:1,type:29,itemId:1021,num:20}]}
  ]);
  env.g.auto.auto = true;
  const obs = run({op:'observe',nonce:'n1'}, {__mc:{screens:{active:env.active}}});
  console.log('observe', obs.ret, JSON.stringify(obs.out).slice(0,1200));
  console.log('calls init', JSON.stringify(env.g.net));
}
