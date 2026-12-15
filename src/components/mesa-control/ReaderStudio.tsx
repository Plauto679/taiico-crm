'use client';
import Link from 'next/link';
import {ReaderPreview,type Sample,type Hit} from './ReaderPreview';
import { useEffect, useState } from 'react';
import { ArrowLeft, Copy, FileUp, Plus, Save, Trash2 } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';
import { fieldName, RuleResults, type Report } from './RuleResults';

type Mapping={key:string;label:string;position:string;page:number;occurrence:number;end:string};
type Variant={product:string;doc:string;name:string;markers:string;exclude:string;enabled:boolean;examples:string[];fields:Mapping[]};
type Rule={product:string;name:string;doc:string;key:string;op:string;other:string;other_key:string;mode:string;months:number;severity:string;relation:string;enabled:boolean};
type Catalog={variants:Variant[];rules:Rule[];source:string};
export type State={catalog:Catalog;revision:number;published:number;owner:boolean;operators:string[];grants:string[];docs:Record<string,string>;history:{id:number;stamp:string;author:string;action:string}[]};
type Inspection={fields:(Hit[]|null)[];signals:(Hit&{present:boolean;exclude:boolean})[]};
const positions={auto:'Después o debajo',same:'Misma línea',next:'Línea siguiente',above:'Línea anterior',second:'Dos líneas debajo',sat_address:'Domicilio registrado del SAT'};
const api='/mesa-control/rules';
const blank:Mapping={key:'',label:'',position:'auto',page:0,occurrence:0,end:''};
const input='mt-1 block min-w-0 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-normal text-slate-900 focus:outline-sky-700';
const btn='inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-sky-950 hover:bg-sky-50 disabled:opacity-50';
const primary='inline-flex items-center justify-center gap-2 rounded-lg bg-[#153e60] px-4 py-2 text-sm font-semibold text-white hover:bg-sky-900 disabled:opacity-50';
const card='min-w-0 space-y-4 rounded-2xl border border-slate-200 bg-white p-5';
const cols='grid min-w-0 gap-3 sm:grid-cols-2';
const products={GMM:'GMM',Vida:'Vida'};
const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Mexico_City'}).format(new Date());
function Select({label,value,options,change}:{label:string;value:string;options:Record<string,string>;change:(s:string)=>void}){
 return <label className="block min-w-0">{label}<select className={input} value={value} onChange={e=>change(e.target.value)}>
 {!Object.hasOwn(options,value)&&<option value={value}>{value||'Selecciona'}</option>}
 {Object.entries(options).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>;
}
function normalizedTerm(text:string){
 return text.trim().normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ');
}
const suggestionBtn='rounded-md border border-sky-200 bg-white px-2 py-1.5 text-sky-900 hover:bg-sky-50 aria-pressed:border-teal-700 aria-pressed:bg-teal-50 aria-pressed:text-teal-900';
function suggestions(samples:Sample[]){
 const lines=samples.map(s=>new Set(s.text.split(/[\n\f]/).map(l=>l.split(':')[0].trim()).filter(l=>l.length>=3&&l.length<=70&&!/[0-9@]/.test(l))));
 return Array.from(lines[0]||[]).filter(l=>lines.every(set=>set.has(l))).slice(0,18);
}
async function request<T>(url:string,body:unknown){
 const res=await fetch('/api'+api+url,{method:'POST',...(body instanceof FormData?{body}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 const result=await res.json();
 if(!res.ok)throw new Error(typeof result.detail==='string'?result.detail:result.detail?.[0]?.msg||'Revisa la configuración.');
 return result as T;
}
async function read(file:File,visual=false){
 const body=new FormData();body.set('document',file);
 return {...await request<Sample>('/sample?visual='+visual,body),name:file.name,file};
}
function Upload({label,multiple=false,load}:{label:string;multiple?:boolean;load:(files:File[])=>void}){
 return <label className={btn+' cursor-pointer focus-within:ring-2'}><FileUp size={16}/>{label}
 <input type="file" className="sr-only" accept=".pdf,.jpg,.jpeg,.png" multiple={multiple} onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';if(files.length)load(files);}}/></label>;
}
export function ReaderStudio({initial}:{initial:State}){
 const [state,setState]=useState(initial);
 const [cat,setCat]=useState(initial.catalog);
 const [tab,setTab]=useState('Formatos');
 const [product,setProduct]=useState('GMM');
 const [doc,setDoc]=useState('sud');
 const [index,setIndex]=useState(0);
 const [ruleIndex,setRuleIndex]=useState(0);
 const [pool,setPool]=useState<Record<string,Sample>>({});
 const [digest,setDigest]=useState('');
 const [samples,setSamples]=useState<Record<string,string>>({});
 const [reference,setReference]=useState(today);
 const [report,setReport]=useState<Report>();
 const [batch,setBatch]=useState<{sample:string;result:Report}[]>([]);
 const [tested,setTested]=useState('');
 const [kind,setKind]=useState('Emisión');
 const [feedback,setFeedback]=useState<{text:string;before?:Variant;mode?:string;index?:number}>();
 const [mode,setMode]=useState('Campos');
 const [selection,select]=useState({index:0,item:0});
 const [failure,setFailure]=useState({id:'',message:''});
 const [inspection,setInspection]=useState<{key:string;result?:Inspection;error?:string}>();
 const [busy,setBusy]=useState(false);
 const [message,setMessage]=useState('');
 const [error,setError]=useState('');
 const variants=cat.variants.map((v,i)=>({...v,i})).filter(v=>v.product===product&&v.doc===doc);
 const rules=cat.rules.map((r,i)=>({...r,i})).filter(r=>r.product===product);
 const v=variants.find(v=>v.i===index)||variants[0];
 const r=rules.find(r=>r.i===ruleIndex)||rules[0];
 const loaded=v?.examples.map(id=>pool[id]).filter(Boolean)||[];
 const id=v?.examples.includes(digest)?digest:v?.examples[0]||'';
 const current=pool[id];
 const active=kind==='Emisión'&&tab==='Formatos';
 useEffect(()=>{
  if(!active||!id||current)return;
  const controller=new AbortController();
  const load=async()=>{
   const res=await fetch('/api'+api+'/reference/'+id,{method:'POST',signal:controller.signal});
   if(!res.ok)throw Error((await res.json()).detail||'Carga el documento para revisarlo.');
   const file=new File([await res.blob()],'Expediente '+(res.headers.get('X-Expediente')||'de Pendientes'),{type:'application/pdf'});
   const sample=await read(file,true);
   if(sample.digest!==id)throw Error('El documento cambió.');
   if(!controller.signal.aborted)setPool(old=>({...old,[id]:sample}));
  };
  load().catch(e=>{if(!controller.signal.aborted)setFailure({id,message:e.message});});
  return ()=>controller.abort();
 },[active,id,current]);
 const config=JSON.stringify({fields:v?.fields,markers:v?.markers,exclude:v?.exclude});
 const key=id+config;
 useEffect(()=>{
  if(!active||!current)return;
  let valid=true;
  const timer=setTimeout(()=>void request<Inspection>('/inspect',{...JSON.parse(config),text:current.text})
   .then(result=>{if(valid)setInspection({key,result});})
   .catch(e=>{if(valid)setInspection({key,error:e.message});}),200);
  return ()=>{valid=false;clearTimeout(timer);};
 },[active,current,config,key]);
 const info=inspection?.key===key?inspection.result:undefined;
 const selected=mode==='Campos'?info?.fields[selection.index]?.[selection.item]:info?.signals[selection.index];
 function reset(){setFeedback(undefined);select({index:0,item:0});setDigest('');setFailure({id:'',message:''});setReport(undefined);setBatch([]);}
 const dirty=JSON.stringify(cat)!==JSON.stringify(state.catalog);
 function update(c:Catalog){setFeedback(undefined);setCat(c);setReport(undefined);setBatch([]);setMessage('');setError('');}
 function edit(p:Partial<Variant>){update({...cat,variants:cat.variants.map((old,i)=>i===v.i?{...old,...p}:old)});}
 function field(i:number,p:Partial<Mapping>){edit({fields:v.fields.map((f,n)=>i===n?{...f,...p}:f)});}
 function changeRule(p:Partial<Rule>){update({...cat,rules:cat.rules.map((old,i)=>i===r.i?{...old,...p}:old)});}
 function keys(code:string){return Object.fromEntries(cat.variants.filter(v=>v.product===product&&v.doc===code&&v.enabled).flatMap(v=>v.fields.map(f=>[f.key,fieldName(f.key)])));}
 function add(copy=false){
  const next:Variant=copy?{...cat.variants[v.i],name:v.name+' · copia',examples:[],enabled:false}:{name:'Nueva versión',doc,product,markers:'',exclude:'',enabled:true,fields:[blank],examples:[]};
  reset();setMode('Cómo reconocerla');setIndex(cat.variants.length);update({...cat,variants:[...cat.variants,next]});
 }
 async function run(fn:()=>Promise<void>){
  setBusy(true);setError('');setMessage('');
  try{await fn();}catch(e){setError(e instanceof Error?e.message:'No se pudo completar la acción.');}finally{setBusy(false);}
 }
 function save(action:string){
  if(action==='publish'&&!window.confirm('¿Publicar el catálogo completo para las nuevas revisiones de Emisión GMM? Las revisiones en curso conservarán su versión.'))return;
  void run(async()=>{
   const result=await request<State>('',{revision:state.revision,action,catalog:cat});
   setFeedback(undefined);setState(result);setCat(result.catalog);
   setMessage(action==='draft'?'Borrador guardado.':'Versión publicada para nuevas revisiones de Emisión GMM.');
  });
 }
 function test(values:Record<string,string>,full:boolean){
  void run(async()=>{
   const result=await request<Report>('/trial',{catalog:cat,product,samples:values,reference});
   setBatch([]);setReport(result);if(full)setTested(JSON.stringify(cat));
  });
 }
 function applySuggestion(patch:Partial<Variant>,panel:string,target:number,text:string){
  const before=cat.variants[v.i];
  edit(patch);
  setFeedback({text,before,mode,index:selection.index});
  setMode(panel);
  select({index:target,item:0});
 }
 function removeField(i:number){
  const fields=v.fields.filter((_,n)=>n!==i);
  applySuggestion({fields:fields.length?fields:[blank]},'Campos',Math.max(0,i-1),
   'Campo retirado · '+(v.fields[i].label||v.fields[i].key||'Nuevo campo')+(fields.length?'':' · Agrega otro campo antes de guardar.'));
 }
 function toggleSignal(text:string){
  const lines=v.markers.split('\n');
  const matches=(line:string)=>normalizedTerm(line)===normalizedTerm(text);
  const added=!lines.some(matches);
  if(added&&v.exclude.split('\n').some(matches)){
   setFeedback({text:'Esta señal ya figura en las exclusiones. Retírala de ahí antes de agregarla.'});return;
  }
  const markers=added?[v.markers,text].filter(Boolean).join('\n'):lines.filter(line=>!matches(line)).join('\n');
  if(added&&markers.length>400){setFeedback({text:'Las señales admiten hasta 400 caracteres.'});return;}
  applySuggestion({markers},'Cómo reconocerla',added?lines.filter(line=>line.trim()).length:0,
   (added?'Señal obligatoria agregada · ':'Señal retirada · ')+text+(!markers.trim()?' · Agrega una señal antes de guardar.':''));
 }
 function toggleField(label:string,index:number){
  if(index>=0){removeField(index);return;}
  const fields=v.fields.filter(f=>f.key||f.label);
  if(fields.length>=40){setFeedback({text:'La versión admite hasta 40 campos.'});return;}
  const base=normalizedTerm(label).replace(/[^a-z0-9]+/g,'_').replace(/^[^a-z]+|_+$/g,'').slice(0,46)||'campo';
  let key=base;
  for(let n=2;fields.some(f=>f.key===key);n++)key=base+'_'+n;
  applySuggestion({fields:[...fields,{...blank,key,label}]},'Campos',fields.length,'Campo agregado · '+label);
 }
 function testBatch(){
  void run(async()=>{
   const results=[];
   for(const sample of loaded){
    const result=await request<Report>('/trial',{catalog:cat,product,samples:{[doc]:sample.text},reference});
    results.push({sample:sample.name,result});
   }
   setReport(undefined);setBatch(results);
  });
 }
 const tabs=['Formatos','Reglas','Pruebas','Historial'];
 return <main className="h-full overflow-y-auto bg-[#f3f6f8] text-sm text-slate-800">
 <div className="mx-auto max-w-[1600px] space-y-4 px-4 py-5 pb-28 sm:px-8">
 <Link href="/mesa-control" className="inline-flex items-center gap-2 text-sky-800"><ArrowLeft size={16}/>Mesa de control</Link>
 <header className="flex flex-wrap items-center justify-between gap-4">
  <div><h1 className="text-2xl font-semibold tracking-tight text-slate-950">Lector y reglas de Mesa de Control</h1>
  <p className="mt-1 text-slate-600">{state.published?'Versión publicada '+state.published:'Sin publicar · Borrador'}{dirty?' · Cambios sin guardar':''}</p></div>
  <div className="flex flex-wrap gap-2"><button className={btn} disabled={busy||kind!=='Emisión'} onClick={()=>save('draft')}><Save size={16}/>Guardar borrador</button>
  <button className={primary} disabled={busy||kind!=='Emisión'||tested!==JSON.stringify(cat)} title="Ejecuta una prueba del catálogo antes de publicar" onClick={()=>save('publish')}>Publicar versión</button></div>
 </header>
 <nav className="flex flex-wrap gap-4 border-b border-slate-300">{tabs.map(t=><button key={t} disabled={busy} onClick={()=>{setTab(t);setReport(undefined);setBatch([]);setError('');setMessage('');}} className={'border-b-2 px-1 pb-3 font-semibold '+(tab===t?'border-sky-800 text-sky-900':'border-transparent text-slate-500')}>{t}</button>)}</nav>
 {(busy||error||message)&&<p role={error?'alert':'status'} className={'sticky top-2 z-10 rounded-xl p-3 shadow '+(error?'bg-red-50 text-red-900':'bg-teal-50 text-teal-950')}>{busy?'Procesando…':error||message}</p>}
 <fieldset disabled={busy} className="min-w-0 space-y-5">
 {tab!=='Historial'&&<div className="flex flex-wrap items-end gap-4">
 <Select label="Solicitud" options={{Emisión:'Emisión',Servicios:'Servicios'}} value={kind} change={k=>{reset();setKind(k);}}/>
 <Select label="Ramo" options={products} value={product} change={p=>{reset();setProduct(p);setReport(undefined);setBatch([]);setSamples({});}}/>
 {kind==='Emisión'&&tab==='Formatos'&&<Select label="Documento" options={state.docs} value={doc} change={s=>{reset();setDoc(s);setReport(undefined);setBatch([]);}}/>}
 <p className="pb-2 text-slate-600">{kind==='Servicios'?'Servicios aún no está configurado.':product==='Vida'?'Vida está disponible para configurar y probar, pendiente de integración operativa.':'La publicación aplica a nuevas revisiones de Emisión GMM.'}</p></div>}
 {kind==='Servicios'&&tab!=='Historial'&&<section className={card}>Por ahora trabajamos con emisiones nuevas de GMM. Selecciona Emisión para revisar los formatos y las reglas.</section>}
 {active&&<div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
 <section className={card+' lg:sticky lg:top-2'}>
 <div className="flex flex-wrap items-end gap-2">
 {v&&<div className="min-w-0 flex-1 basis-52"><Select label="Versión" value={String(v.i)} options={Object.fromEntries(variants.map(x=>[x.i,x.name+(x.enabled?'':' · Inactiva')]))} change={n=>{reset();setIndex(Number(n));}}/></div>}
 <button className={btn} onClick={()=>add()}><Plus size={15}/>Nueva versión</button></div>
 {v&&<>
 <div className="flex flex-wrap items-end gap-2">
 {id&&<div className="min-w-0 flex-1 basis-44"><Select label="Archivo de ejemplo" value={id} options={Object.fromEntries(v.examples.map((d,i)=>[d,(i+1)+' / '+v.examples.length+' · '+(pool[d]?.name||'Muestra '+(i+1))]))} change={d=>{reset();setDigest(d);}}/></div>}
 <Upload label="Cargar ejemplos" multiple load={files=>void run(async()=>{
   const added:Sample[]=[];for(const file of files)added.push(await read(file,true));
   const ids=Array.from(new Set([...v.examples,...added.map(a=>a.digest)]));if(ids.length>50)throw new Error('Máximo de 50 referencias por versión.');
   reset();setPool(old=>({...old,...Object.fromEntries(added.map(a=>[a.digest,a]))}));setDigest(added[0].digest);edit({examples:ids});
 })}/></div>

 {current?<><ReaderPreview key={id} sample={current} hit={selected?.page?selected:undefined}/>{current.partial&&<p>Lectura parcial. Revisa el original.</p>}</>:
 <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center" role="status">{!id?'Carga uno o varios PDF, JPG o PNG del mismo formato.':failure.id===id?failure.message:'Consultando el archivo en Pendientes y leyendo sus páginas…'}</p>}
 <div className="flex justify-between gap-3 text-xs text-slate-600"><span>Las cargas nuevas solo se ven durante esta sesión. Se guarda su huella.</span>
 {id&&<button className="shrink-0 underline" onClick={()=>{reset();edit({examples:v.examples.filter(d=>d!==id)});}}>Quitar ejemplo</button>}</div>
 </>}
 </section>
 {v?<div className="min-w-0 space-y-4">
 <section className={card}>
 {current&&<details className="rounded-xl border border-slate-200 p-3">
 <summary className="cursor-pointer font-semibold text-sky-800">Sugerencias de etiquetas y señales</summary>
 <p className="my-2 text-xs text-slate-600">Usa + Señal para reconocer el formato y + Campo para leer un valor. Pulsa Quitar para revertir la selección. Evita datos personales.</p>
 <div className="max-h-56 divide-y divide-slate-100 overflow-auto">{suggestions(loaded).map(t=>{
  const signal=v.markers.split('\n').some(line=>normalizedTerm(line)===normalizedTerm(t));
  const fieldIndex=v.fields.findIndex(f=>normalizedTerm(f.label).replace(/:$/,'')===normalizedTerm(t));
  return <div key={t} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
   <span className="min-w-0 flex-1 basis-32 break-words">{t}</span>
   <div className="flex flex-wrap gap-1 font-semibold">
    <button className={suggestionBtn} aria-pressed={signal} onClick={()=>toggleSignal(t)}>{signal?'✓ Quitar señal':'+ Señal'}</button>
    <button className={suggestionBtn} aria-pressed={fieldIndex>=0} onClick={()=>toggleField(t,fieldIndex)}>{fieldIndex>=0?'✓ Quitar campo':'+ Campo'}</button>
   </div></div>;
 })}</div>
 </details>}
 {feedback&&<div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-sky-50 p-3 text-sm text-sky-950">
 <span className="min-w-0 flex-1 break-words">{feedback.text}
 {feedback.before&&<small className="mt-1 block">{dirty?'Cambios sin guardar · Usa Guardar borrador para conservarlos.':'Sin cambios pendientes.'}</small>}</span>
 {feedback.before&&<button className={btn} onClick={()=>{
  if(!feedback.before)return;
  edit(feedback.before);setMode(feedback.mode||'Campos');select({index:feedback.index||0,item:0});
  setFeedback({text:'Cambio deshecho.'});
 }}>Deshacer</button>}</div>}
 <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1">{['Campos','Cómo reconocerla'].map(t=><button key={t} aria-pressed={mode===t} className={'flex-1 rounded-lg px-2 py-2 font-semibold '+(mode===t?'bg-white text-sky-900 shadow-sm':'text-slate-600')} onClick={()=>{select({index:0,item:0});setMode(t);}}>{t}</button>)}</div>
 {current&&!info&&<p role="status">{inspection?.key===key?inspection.error:'Leyendo campos…'}</p>}
 {mode==='Cómo reconocerla'?<>
 <p className="text-sm text-slate-600">Selecciona una señal para encontrarla en el documento. Todas las señales obligatorias deben aparecer y ninguna de las exclusiones.</p>
 {info&&<div className="space-y-2">{info.signals.map((sig,i)=><div className="flex items-center gap-2" key={i}><button onClick={()=>select({index:i,item:0})} className={'flex w-full items-center justify-between gap-2 rounded-lg border p-3 text-left '+(selection.index===i?'border-sky-600 bg-sky-50':'border-slate-200')}>
 <span className="min-w-0 break-words"><span className="block text-xs text-slate-500">{sig.exclude?'Excluir si aparece':'Obligatoria'}</span>{sig.value}</span>
 <span className={'shrink-0 text-xs font-semibold '+(sig.present!==sig.exclude?'text-teal-800':'text-amber-800')}>{sig.present?(sig.page?'Pág. '+sig.page:'Entre páginas'):'Ausente'}</span></button>
 {!sig.exclude&&<button className="text-xs font-semibold text-red-800 underline" onClick={()=>toggleSignal(sig.value)}>Quitar señal</button>}</div>)}</div>}
 <label className="block">Nombre de la versión<input className={input} value={v.name} onChange={e=>edit({name:e.target.value})}/></label>
 <div className={cols}><label>Debe contener todos estos textos<textarea className={input} rows={3} placeholder="Un texto por línea" value={v.markers} onChange={e=>edit({markers:e.target.value})}/></label>
 <label>Excluir si aparece alguno<textarea className={input} rows={3} placeholder="Un texto por línea" value={v.exclude} onChange={e=>edit({exclude:e.target.value})}/></label></div>
 <label className="block"><input type="checkbox" checked={v.enabled} onChange={e=>edit({enabled:e.target.checked})}/> Incluir esta versión al publicar</label>

 <button className={btn} onClick={()=>add(true)}><Copy size={15}/>Duplicar versión</button>
 </>:<>
 <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">Campos del documento</h2>{info&&<span className="rounded-full bg-teal-50 px-3 py-1 text-xs text-teal-900">{info.fields.filter(f=>f?.length).length} de {v.fields.length} con lectura</span>}</div>
 <p className="text-xs text-slate-600">Selecciona un dato para verlo en el original. Revisa que corresponda a la persona y al concepto correctos.</p>
 {v.fields.map((f,i)=><div key={i} className={'rounded-xl border '+(selection.index===i?'border-sky-600 bg-sky-50':'border-slate-200')}>
 {(info?.fields[i]?.length?info.fields[i]:[null]).map((h,j)=><button key={j} onClick={()=>select({index:i,item:j})} aria-pressed={selection.index===i&&selection.item===j} className="block w-full break-words rounded-xl px-3 pt-3 text-left hover:bg-sky-50">
 <span className="flex justify-between gap-2 text-xs font-semibold text-slate-600"><span className="capitalize">{fieldName(f.key)||'Nuevo campo'}</span>{h&&<span className="shrink-0 text-sky-800">Pág. {h.page}</span>}</span>
 <strong className={'mt-1 block '+(h?'text-slate-950':'text-amber-800')}>{h?.value||(info?info.fields[i]===null?'Completa la configuración':f.position==='sat_address'?'Dirección incompleta · Revisar original':'Sin lectura':current?'…':'Sin muestra')}</strong>
 <span className="mt-1 block text-xs text-slate-600">{positions[f.position as keyof typeof positions]} · «{f.label}»{f.end?' · Hasta «'+f.end+'»':''}</span>
 {h&&selection.index===i&&selection.item===j&&<span className="mt-2 block text-xs text-sky-900">Línea de referencia · {h.label}</span>}</button>)}
 <div className="px-3 pt-2 text-right"><button className="text-xs text-red-800 underline" onClick={()=>removeField(i)}>Quitar campo</button></div>
 <details className="p-3"><summary className="cursor-pointer text-xs font-semibold text-sky-800">Editar lectura</summary><div className="mt-3 space-y-2">
 <div className={cols}><label>Clave del campo<input className={input} value={f.key} placeholder="fecha_emision" onChange={e=>field(i,{key:e.target.value.toLowerCase().replaceAll(' ','_')})}/></label>
 <label>Etiqueta impresa<input disabled={f.position==='sat_address'} className={input} value={f.label} placeholder="Fecha del recibo" onChange={e=>field(i,{label:e.target.value})}/></label></div>
 <div className={cols}><Select label="Posición del valor" options={positions} value={f.position} change={position=>field(i,position==='sat_address'?{position,label:'Datos del domicilio registrado',end:'',occurrence:1}:{position})}/>
 <label>Termina antes de (opcional)<input disabled={f.position==='sat_address'} className={input} value={f.end} onChange={e=>field(i,{end:e.target.value})}/></label>
 <label>Página (0 para todas)<input type="number" min={0} max={120} className={input} value={f.page} onChange={e=>field(i,{page:Number(e.target.value)})}/></label>
 <label>Aparición (0 para todas)<input disabled={f.position==='sat_address'} type="number" min={0} max={50} className={input} value={f.occurrence} onChange={e=>field(i,{occurrence:Number(e.target.value)})}/></label></div>
</div></details></div>)}

 <button className={btn} onClick={()=>{select({index:v.fields.length,item:0});edit({fields:[...v.fields,blank]});}}><Plus size={16}/>Agregar campo</button>
 </>}
 <div className="flex flex-wrap gap-2"> <button className={primary} disabled={!current} onClick={()=>test({[doc]:current.text},false)}>Probar ejemplo abierto</button>
 {loaded.length>1&&<button className={btn} onClick={testBatch}>Probar los {loaded.length} ejemplos</button>}
 <button className={btn} onClick={()=>{if(confirm('¿Eliminar esta versión del borrador?'))update({...cat,variants:cat.variants.filter((_,i)=>i!==v.i)});}}><Trash2 size={15}/>Quitar versión</button></div>
 </section>{report&&<RuleResults report={report}/>}
 {batch.map((row,i)=><div key={i} className="space-y-2"><h3 className="break-all font-semibold">{row.sample} · {row.result.records[0]?.names[0]===v.name && row.result.records[0]?.status==='matched'?'Versión esperada':'Verificar versión'}</h3><RuleResults report={row.result}/></div>)}</div>:<p className={card}>Crea una versión y carga ejemplos del documento.</p>}
 </div>}
 {kind==='Emisión'&&tab==='Reglas'&&<div className="grid items-start gap-5 lg:grid-cols-[270px_minmax(0,1fr)]">
 <aside className={card}><h2 className="font-semibold">Reglas · {rules.length}</h2>
 {rules.map(x=><button key={x.i} className={'block w-full rounded-lg border p-3 text-left '+(x.i===r.i?'border-sky-700 bg-sky-50':'border-slate-200')} onClick={()=>setRuleIndex(x.i)}>{x.name} {!x.enabled&&'· Inactiva'}</button>)}
 <button className={btn} onClick={()=>{setRuleIndex(cat.rules.length);update({...cat,rules:[...cat.rules,{name:'Nueva regla',product,doc,key:Object.keys(keys(doc))[0]||'',op:'required',mode:'text',other:'quote',other_key:'',months:3,severity:'error',relation:'all',enabled:true}]});}}><Plus size={16}/>Nueva regla</button></aside>
 {r&&<section className={card}>
 <label className="block">Nombre de la regla<input className={input} value={r.name} onChange={e=>changeRule({name:e.target.value})}/></label>
 <div className={cols}><Select label="Documento de origen" options={state.docs} value={r.doc} change={doc=>changeRule({doc,key:Object.keys(keys(doc))[0]||''})}/>
 <Select label="Campo de origen" options={keys(r.doc)} value={r.key} change={key=>changeRule({key})}/></div>
 <div className={cols}><Select label="Validación" options={{required:'Campo obligatorio',max_age:'Antigüedad máxima',equals:'Igual a otro campo'}} value={r.op} change={op=>changeRule({op})}/>
 <Select label="Si no cumple" options={{error:'Error · bloquea la validación',warning:'Aviso · permite continuar'}} value={r.severity} change={severity=>changeRule({severity})}/></div>
 {r.op==='max_age'&&<label className="block">Meses calendario hasta recibir el expediente<input className={input} type="number" min={1} max={120} value={r.months} onChange={e=>changeRule({months:Number(e.target.value)})}/></label>}
 {r.op==='equals'&&<div className={cols}><Select label="Comparar con" options={state.docs} value={r.other} change={other=>changeRule({other,other_key:Object.keys(keys(other))[0]||''})}/>
 <Select label="Campo de destino" options={keys(r.other)} value={r.other_key} change={other_key=>changeRule({other_key})}/>
 <Select label="Comparar como" options={{text:'Texto',amount:'Importe y unidad',date:'Fecha'}} value={r.mode} change={mode=>changeRule({mode})}/></div>}
 <Select label="Aplicar según las personas del documento de origen" value={r.relation} options={{all:'Siempre',same:'Contratante y asegurado iguales',different:'Contratante y asegurado distintos'}} change={relation=>changeRule({relation})}/>
 <p className="text-xs text-slate-600">La condición usa los nombres de los campos contratante y asegurado. Si falta un valor o hay varias lecturas, Mesa solicita revisión manual. Para importes, $ sin otra unidad se interpreta como MXN.</p>
 <label className="block"><input type="checkbox" checked={r.enabled} onChange={e=>changeRule({enabled:e.target.checked})}/> Incluir la regla al publicar</label>
 <button className="text-red-800 underline" onClick={()=>{if(confirm('¿Quitar esta regla del borrador?'))update({...cat,rules:cat.rules.filter((_,i)=>i!==r.i)});}}>Quitar regla</button>
 </section>}</div>}
 {kind==='Emisión'&&tab==='Pruebas'&&<div className="grid items-start gap-5 lg:grid-cols-2">
 <section className={card}><h2 className="text-lg font-semibold">Expediente de prueba</h2>
 <p>Prueba un archivo por categoría o pega texto. No se crea un movimiento en Mesa ni en Pendientes.</p>
 <label className="block">Manual o referencia de esta versión<input className={input} value={cat.source} onChange={e=>update({...cat,source:e.target.value})}/></label>
 <label className="block">Fecha de recepción<input type="date" className={input} value={reference} onChange={e=>{setReference(e.target.value);setReport(undefined);setBatch([]);}}/></label>
 {product==='GMM'&&<button className={btn} onClick={()=>{setReport(undefined);setBatch([]);setReference('2026-12-14');setSamples({sud:'Gastos médicos mayores\nContratante: Ana Luna\nAsegurado: Ana Luna\nSuma asegurada: $1,000,000',quote:'Cotización\nSuma asegurada: $900,000',proof:'CFE\nFecha de emisión: 12/09/2026'});}}>Cargar ejemplo con aviso y discrepancia</button>}
 {Object.entries(state.docs).filter(([code])=>cat.variants.some(x=>x.product===product&&x.doc===code&&x.enabled)).map(([code,label])=><div key={code} className="space-y-2 border-t border-slate-200 pt-3">
 <div className="flex flex-wrap items-center justify-between gap-2"><strong>{label}</strong><Upload label="Leer archivo" load={files=>void run(async()=>{const sample=await read(files[0]);setSamples({...samples,[code]:sample.text});setReport(undefined);setBatch([]);if(sample.partial)setMessage('La lectura es parcial. Verifica el original.');})}/></div>
 {cat.variants.filter(x=>x.product===product&&x.doc===code).flatMap(x=>x.examples).filter(id=>pool[id]).map((id,i)=><button key={i} className="mr-3 text-sky-800 underline" onClick={()=>{setSamples({...samples,[code]:pool[id].text});setReport(undefined);setBatch([]);}}>{pool[id].name}</button>)}
 <textarea className={input} aria-label={'Texto '+label} placeholder="Texto de prueba" rows={3} value={samples[code]||''} onChange={e=>{setSamples({...samples,[code]:e.target.value});setReport(undefined);setBatch([]);}}/></div>)}
 <div className="flex flex-wrap gap-2"><button className={primary} disabled={!Object.values(samples).some(v=>v.trim())||!reference} onClick={()=>test(samples,true)}>Ejecutar prueba</button>
 <button className={btn} onClick={()=>{setPool({});setSamples({});setReport(undefined);setBatch([]);}}>Limpiar muestras</button></div>
 <p className="text-xs text-slate-600">Revisa los resultados antes de publicar. La prueba habilita la publicación del catálogo completo, incluidas las versiones de otros documentos. Se conserva el historial.</p>
 </section>
 {report?<RuleResults report={report}/>:<p className={card}>Aquí verás la versión reconocida, los campos leídos y cada validación con su evidencia.</p>}
 </div>}
 {tab==='Historial'&&<section className={card}><h2 className="text-lg font-semibold">Historial de cambios</h2>
 {!state.history.length&&<p>Aún no hay cambios guardados.</p>}
 {state.history.map(h=><div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 py-3" key={h.id}>
 <div><strong>#{h.id} · {h.action==='access'?'Accesos':h.action==='draft'?'Borrador':'Publicación'}</strong><p>{h.author} · {new Date(h.stamp).toLocaleString('es-MX')}</p></div>
 {h.action!=='access'&&<button className={btn} onClick={()=>void run(async()=>{if(dirty&&!confirm('¿Reemplazar cambios locales?'))return;update(await fetchFromApi<Catalog>(api+'/versions/'+h.id));setKind('Emisión');reset();setTab('Formatos');setMessage('Versión recuperada en el editor. Prueba y publica para activarla.');})}>Recuperar en el editor</button>}</div>)}</section>}
 </fieldset></div></main>;
}
