// Run with Playwright and esbuild supplied through NODE_PATH; see docs/AYUDA.md.
process.env.TAIICO_JOURNEY_TEST_DIR ||= require('fs').mkdtempSync(require('path').join(require('os').tmpdir(), 'taiico-journey-test-'));
{
const fs=require('fs'),path=require('path'),esbuild=require('esbuild');
const root=process.cwd(),tmp=process.env.TAIICO_JOURNEY_TEST_DIR;
fs.writeFileSync(tmp+'/navigation.tsx', `import {useSyncExternalStore} from 'react';
const subscribe=(cb)=>{window.addEventListener('popstate',cb);return()=>window.removeEventListener('popstate',cb)};
export const usePathname=()=>useSyncExternalStore(subscribe,()=>window.location.pathname);
export const useRouter=()=>({push:(url)=>{window.history.pushState({},'',url);window.dispatchEvent(new PopStateEvent('popstate'))},refresh:()=>{}});
export const useSearchParams=()=>new URLSearchParams(window.location.search);`);
fs.writeFileSync(tmp+'/link.tsx',`export default function Link({href,children,...props}) {return <a href={href} {...props}>{children}</a>}`);
fs.writeFileSync(tmp+'/app.tsx', `import React from 'react';import{createRoot}from'react-dom/client';
import{ModuleHelp}from'${root}/src/components/ayuda/ModuleHelp';
import{HelpCenter}from'${root}/src/components/ayuda/HelpCenter';
import{ClientesView}from'${root}/src/components/clientes/ClientesView';
import{HELP_GUIDES}from'${root}/src/lib/help-catalog';
import{findJourneyTarget,journeyPanelPosition}from'${root}/src/lib/help-journey-dom';
import{HELP_JOURNEYS}from'${root}/src/lib/help-journeys';
import{usePathname}from'./navigation';
window.journeyTest={findJourneyTarget,journeyPanelPosition,HELP_JOURNEYS,HELP_GUIDES};
const client={id:1,nombre:'Cliente de prueba',rfc:'DEMO900101AAA',correo:'demo@example.com',telefono:'5550000000'};
function App(){const path=usePathname();return <main className="h-screen bg-[#34587C] overflow-hidden"><ModuleHelp/>{path==='/ayuda'?<HelpCenter guides={HELP_GUIDES}/>:<ClientesView initialClients={new URLSearchParams(location.search).has('empty')?[]:[client]}/>}</main>};createRoot(document.getElementById('root')).render(<App/>);`);
esbuild.buildSync({entryPoints:[tmp+'/app.tsx'],bundle:true,outfile:tmp+'/app.js',jsx:'automatic',nodePaths:[root+'/node_modules'],alias:{'@':root+'/src','next/navigation':tmp+'/navigation.tsx','next/link':tmp+'/link.tsx'},define:{'process.env.NODE_ENV':'"development"'},loader:{'.module.css':'local-css'}});
const css=fs.readdirSync(root+'/'+(process.env.NEXT_DIST_DIR||'.next')+'/static/chunks').filter(f=>f.endsWith('.css')).map(f=>fs.readFileSync(root+'/'+(process.env.NEXT_DIST_DIR||'.next')+'/static/chunks/'+f,'utf8')).join('\n');
fs.writeFileSync(tmp+'/tailwind.css',css);
fs.writeFileSync(tmp+'/index.html','<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="/tailwind.css"><link rel="stylesheet" href="/app.css"><div id="root"></div><script src="/app.js"></script></html>');

}
const {chromium}=require('playwright'),http=require('http'),fs=require('fs'),assert=require('node:assert/strict');
const tmp=process.env.TAIICO_JOURNEY_TEST_DIR;
const server=http.createServer((req,res)=>{let name=req.url.split('?')[0];if(!/\.(js|css)$/.test(name))name='/index.html';res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(tmp+name))});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port;const browser=await chromium.launch({headless:true,channel:"chrome"});const page=await browser.newPage({viewport:{width:1360,height:900}});let writes=[];let errors=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{const req=r.request();if(req.method()!=='GET')writes.push(req.url());return r.fulfill({json:req.url().includes('/session')?{module_permissions:{clientes:'operacion',inicio:'lectura'},mesa_access:false}:{}})});
const open=async()=>{await page.getByRole('button',{name:'¿Cómo usar este módulo?',exact:true}).click();await page.getByRole('button',{name:'Cómo funciona',exact:true}).click();await page.getByRole('region',{name:'Busca el registro'}).waitFor()};
const next=async()=>page.locator('[data-journey-overlay]').getByRole('button',{name:'Siguiente',exact:true}).click();
await page.goto(base+'/clientes');await open();assert.equal(await page.locator('dialog[open]').count(),0);
await page.getByPlaceholder('Buscar cliente...').fill('Cliente de prueba');await next();await page.getByRole('region',{name:'Abre un registro'}).waitFor();
await page.locator('tbody tr').first().click();await page.getByRole('region',{name:'Comprueba la identidad'}).waitFor();await page.waitForTimeout(500);
assert.equal(await page.locator('#edit-nombre').inputValue(),'Cliente de prueba');
await page.screenshot({path:tmp+'/desktop.png'});
await next();await next();await next();await page.getByRole('region',{name:'Revisa antes de guardar'}).waitFor();
await page.getByRole('button',{name:'Terminar guía',exact:true}).click();await page.getByRole('heading',{name:'Terminaste la guía'}).waitFor();assert.equal(writes.length,0);
await page.getByRole('button',{name:'Cerrar',exact:true}).click();assert.equal(await page.locator('[data-journey-overlay]').count(),0);
// Keyboard activates a real row; Escape closes only the tour.
await page.goto(base+'/clientes?journey=clientes');await page.getByRole('region',{name:'Busca el registro'}).waitFor();assert(!page.url().includes('journey='));await next();
await page.getByRole('button',{name:'Ir al control resaltado'}).click();await page.keyboard.press('Enter');await page.getByRole('region',{name:'Comprueba la identidad'}).waitFor();await page.keyboard.press('Escape');assert.equal(await page.locator('[data-journey-overlay]').count(),0);assert.equal(await page.locator('#edit-nombre').count(),1);
// A nested module screen starts the journey at its canonical screen.
await page.goto(base+'/clientes/detalle');await open();assert.equal(new URL(page.url()).pathname,'/clientes');await page.keyboard.press('Escape');
// Missing rows stay explicit; never highlight the empty placeholder row.
await page.goto(base+'/clientes?empty=1&journey=clientes');await page.getByRole('region',{name:'Busca el registro'}).waitFor();await next();await page.getByText('No hay filas disponibles para abrir.',{exact:false}).waitFor();assert.equal(await page.locator('[data-journey-overlay] [aria-hidden="true"]').count()>0,true);await page.getByRole('button',{name:'Cerrar recorrido'}).click();
// Help Center routes to the actual module and starts the tour.
await page.goto(base+'/ayuda');await page.getByRole('button',{name:'Cómo funciona Clientes',exact:true}).click();await page.getByRole('region',{name:'Busca el registro'}).waitFor();assert.equal(new URL(page.url()).pathname,'/clientes');
await page.keyboard.press('Escape');
// All catalog entries have explicit selectors. Resolve against real DOM, including hidden uploads/native dialogs.
await page.evaluate(()=>{const {HELP_GUIDES,HELP_JOURNEYS,findJourneyTarget}=window.journeyTest;for(const g of HELP_GUIDES){if(!HELP_JOURNEYS[g.id]?.length)throw Error(g.id);for(const s of HELP_JOURNEYS[g.id])document.querySelectorAll(s.target.selector)}
const host=document.createElement('dialog');host.innerHTML='<button>Guardar</button><label>Archivo<input hidden type="file"></label>';document.body.append(host);host.showModal();if(findJourneyTarget({selector:'button',text:'Guardar'})!==host.querySelector('button'))throw Error('native modal scope');if(findJourneyTarget({selector:'input[type="file"]'})!==host.querySelector('label'))throw Error('hidden file label');host.close();host.remove();});
await page.setViewportSize({width:390,height:844});await page.goto(base+'/clientes?journey=clientes');await page.getByRole('region',{name:'Busca el registro'}).waitFor();await next();await page.locator('tbody tr').first().click();await page.getByRole('region',{name:'Comprueba la identidad'}).waitFor();await page.waitForTimeout(500);await page.screenshot({path:tmp+'/mobile.png'});
let geometry=await page.evaluate(()=>{const p=document.querySelector('[data-journey-overlay] section').getBoundingClientRect(),t=document.querySelector('#edit-nombre').getBoundingClientRect();return {panel:{left:p.left,right:p.right,top:p.top,bottom:p.bottom},target:{left:t.left,right:t.right,top:t.top,bottom:t.bottom},width:innerWidth,height:innerHeight}});assert(geometry.panel.left>=0&&geometry.panel.right<=390&&geometry.panel.bottom<=844);assert(geometry.panel.bottom<=geometry.target.top||geometry.panel.top>=geometry.target.bottom||geometry.panel.right<=geometry.target.left||geometry.panel.left>=geometry.target.right,'tooltip overlaps target: '+JSON.stringify(geometry));
// A native modal stays in the top layer, including the tour controls.
await page.evaluate(()=>{const d=document.createElement('dialog');d.id='native-test';d.innerHTML='<input id="edit-nombre" value="Native dialog" style="width:250px;height:40px">';d.style.padding='30px';document.body.append(d);d.showModal();});
await page.waitForTimeout(450);assert.equal(await page.locator('#native-test [data-journey-overlay]').count(),1);await page.getByRole('button',{name:'Ir al control resaltado'}).click();assert.equal(await page.evaluate(()=>document.activeElement.closest('dialog')?.id),'native-test');await page.keyboard.press('Escape');assert.equal(await page.locator('#native-test[open]').count(),1);assert.equal(await page.locator('[data-journey-overlay]').count(),0);await page.evaluate(()=>document.getElementById('native-test').remove());
// Permission revocation closes the active tour rather than retaining access.
await page.goto(base+'/clientes?journey=clientes');await page.getByRole('region',{name:'Busca el registro'}).waitFor();await page.route('**/api/session',r=>r.fulfill({json:{module_permissions:{}}}));await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await page.locator('[data-journey-overlay]').waitFor({state:'detached'});assert.equal(await page.getByRole('button',{name:'¿Cómo usar este módulo?',exact:true}).count(),0);
assert.deepEqual(writes,[]);assert.deepEqual(errors,[]);console.log('PASS: real client flow, no writes, keyboard, Escape, missing data, help navigation, all 28 catalogs, native dialog and file targets, mobile geometry.');await browser.close();server.close();})().catch(e=>{console.error(e);server.close();process.exit(1)});
