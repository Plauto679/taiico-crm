// Run with node scripts/test-collection-filters.cjs (uses the existing TypeScript dependency).
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/lib/collection-filters.ts'), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } });
const f = {};
vm.runInNewContext(outputText, { exports: f, Date, Intl });
const today='2026-06-01';
for(const [date,days,color] of [['2020-07-01',30,'green'],['2020-06-30',29,'amber'],['2020-06-01',0,'amber'],['2020-05-31',-1,'red']]){const row={'Inicio Vigencia':date,'Fin Vigencia':'2040-01-01'};assert.equal(f.anniversaryDays(row,today),days);assert(f.collectionRowClass(row,today).includes(color));}
assert.equal(f.anniversaryDays({'Inicio Vigencia':'2024-02-29'},'2025-02-28'),0);
assert.equal(f.collectionRowClass({},today),'');
assert.equal(f.mexicoToday(new Date('2026-06-01T05:00:00Z')),'2026-05-31');
assert(f.matchesCollectionFilter({'Pagado Hasta':'2026-05-31'},'pending',today,{start:'2030-01-01'}));
assert(!f.matchesCollectionFilter({'Pagado Hasta':'2026-06-01'},'pending',today));
assert(!f.matchesCollectionFilter({},'pending',today));
assert(!f.matchesCollectionFilter({'Pagado Hasta':'2026-05-31','Pagado Hasta (portal)':'2026-07-01'},'pending',today));
assert(!f.matchesCollectionFilter({},'supervision',today,{followUp:'Pagado'}));
assert(f.matchesCollectionFilter({},'supervision',today));
assert(f.matchesCollectionFilter({'Inicio Vigencia':'2020-06-01'},'month',today,{month:'06',start:'2040-01-01'}));
console.log('Collection filters: date boundaries, timezone, leap years, missing dates, portal precedence and independent follow-up filters passed.');

// Vida only: persistency follows 24 rolling months; efficiency follows calendar years.
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-01-01'}, '2026-12-11').efficiency, 'Sí');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-01-01'}, '2026-12-11').persistency, 'No');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-12-11'}, '2026-12-11').persistency, 'Sí');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-12-10'}, '2026-12-11').persistency, 'No');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-12-31'}, '2027-01-01').efficiency, 'No');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2025-01-01'}, '2027-01-01').efficiency, 'Sí');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2027-12-31'}, '2027-01-01').efficiency, 'No');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-02-29'}, '2026-02-28').persistencyUntil, '2026-02-28');
assert.equal(f.lifeCollectionIndicators({'Inicio Vigencia':'2024-02-29'}, '2026-03-01').persistency, 'No');
assert.equal(f.lifeCollectionIndicators({}, '2026-12-11').efficiency, 'Sin fecha');
console.log('MetLife Vida efficiency and persistency boundaries passed.');
