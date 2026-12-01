
const fs = require('fs');
const src = fs.readFileSync('D:/AItool/DSH-all/work-konjian/插件制作/dsh-blender-plugin-src/runtime/catalog/data.ts','utf8');
const start = src.indexOf('export const PLAN_CATALOG');
const body = src.slice(start);
const re = /\{\s*f:\s*'([^']+)',[\s\S]*?ops:\s*\[([\s\S]*?)\][\s\S]*?key:/g;
let m, fams = [], total = 0;
while ((m = re.exec(body))) {
  const ops = m[2].split(',').map(s => s.trim().replace(/^'|'$/g, '')).filter(Boolean);
  fams.push({ family: m[1], count: ops.length, ops });
  total += ops.length;
}
console.log(JSON.stringify({ families: fams.length, total, fams: fams.map(f => f.family + ':' + f.count) }, null, 1));
fs.writeFileSync('E:/file/blender-agent/probe/dsh_catalog.json', JSON.stringify({ families: fams.length, total, fams }, null, 1));
