'use strict';
// node extract-creature-catalog.cjs <本地导出文件> <新建的目录文件.json>
const fs = require('node:fs');
const assert = require('node:assert/strict');
// 玩家实测仅确认这两个组合，不根据模板名或特殊标记推断其他地图。
function markConfirmedElites(groups) {
  for (const [key,name] of [['35:294','愤怒之王'],['16:288','光舞幻蝶']]) {
    const row=groups.get(key);
    assert.equal(row?.name,name);
    assert.equal(row.flags,'特殊标记');
    row.flags+=' · 已确认精英';
  }
}
function extract(source) {
  const entries = JSON.parse(fs.readFileSync(source,'utf8').replace(/^\uFEFF/, ''));
  function table(index, tableId, name, declared, complete, keys) {
    const body = entries[index].response_body;
    assert(body.includes(`<table id="${tableId}" name="${name}" rows="${declared}"`));
    const result = [];
    for (const line of body.split(/\r?\n/)) {
      if (!line.trimEnd().endsWith('/>') || !line.includes(' id="')) continue;
      const row = Object.create(null);
      for (const [,k,v] of line.matchAll(/ (\w+)="([^"]*)"/g)) {
        if (keys.includes(k)) row[k]=v;
      }
      assert(keys.every(k=>Object.hasOwn(row,k)));
      result.push(row);
    }
    assert.equal(result.length,complete);
    return result;
  }
  const maps=table(17,34,'map_creature',1192,1192,['mid','cid','bossFlag','uniqueFlag']);
  const templates=table(25,12,'creature',2045,1767,['id','name']);
  function id(s) {assert(/^\d+$/.test(s)&&Number(s)<=2147483647);return Number(s);}
  const names=new Map(templates.map(t=>[id(t.id),t.name]));
  assert.equal(names.size,templates.length);
  const labels=new Map([[35,'冰石雪原（推定）'],[16,'玉蜂林（推定）']]);
  const groups=new Map();
  for (const m of maps) {
    const mapId=id(m.mid),monsterId=id(m.cid);
    if(!names.has(monsterId)) continue;
    const name=names.get(monsterId);
    assert(/^[\p{Script=Han}A-Za-z0-9【】]{1,64}$/u.test(name));
    const key=`${mapId}:${monsterId}`;
    const item=groups.get(key) ?? {mapId,mapName:labels.get(mapId)??'',monsterId,name,flags:monsterId===483?'共享模板483':'无特殊标记',rows:0};
    if(id(m.bossFlag)!==0||id(m.uniqueFlag)!==0) item.flags='特殊标记';
    item.rows++;
    groups.set(key,item);
  }
  markConfirmedElites(groups);
  const catalog=[...groups.values()].sort((a,b)=>a.mapId-b.mapId||a.monsterId-b.monsterId);
  const matched=catalog.reduce((s,x)=>s+x.rows,0);
  assert.equal(matched,1123);
  assert.equal(groups.get('35:293')?.name,'獠牙之主');
  assert.equal(groups.get('16:286')?.name,'蝴蝶');
  return {catalog,matched,missing:maps.length-matched};
}
try {
  const {catalog,matched,missing}=extract(process.argv[2]);
  const output=process.argv[3];
  fs.mkdirSync(require('node:path').dirname(output),{recursive:true});
  fs.writeFileSync(output,'[\n'+catalog.map(x=>'  '+JSON.stringify(x)).join(',\n')+'\n]\n',{flag:'wx'});
  console.log({entries:catalog.length,maps:new Set(catalog.map(x=>x.mapId)).size,monsters:new Set(catalog.map(x=>x.monsterId)).size,matched,missing});
} catch(e) {console.error('提取失败：',e.code??e.name, e.stack?.match(/extract-creature-catalog\.cjs:(\d+)/)?.[1]);process.exitCode=1;}
