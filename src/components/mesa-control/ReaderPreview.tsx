'use client';
import {useEffect, useRef, useState} from 'react';
import {ChevronLeft, ChevronRight, ZoomIn, ZoomOut} from 'lucide-react';

import {regions,type Page,type Hit,type Sample} from './evidenceRegions';
export type {Sample,Hit} from './evidenceRegions';
const button='rounded-md border border-slate-300 bg-white p-1.5 hover:bg-sky-50 disabled:opacity-35';
export function ReaderPreview({sample,hit}:{sample:Sample;hit?:Hit}){
 const [manual,setManual]=useState<{page:number;hit?:Hit}>();
 const [zoom,setZoom]=useState(100);
 const [result,setResult]=useState<{page:number;data?:Page;error?:string}>();
 const marker=useRef<HTMLSpanElement>(null);
 const pages=sample.text.split('\f');
 const page=manual&&manual.hit===hit?manual.page:hit?.page||1;
 const data=result?.page===page?result.data:undefined;
 const error=result?.page===page?result.error:undefined;
 const boxes=data&&hit?.page===page?regions(data,sample.geometry[page-1]||[],hit):[];
 useEffect(()=>{
  const controller=new AbortController();
  const body=new FormData();body.set('document',sample.file);
  fetch('/api/mesa-control/rules/visual/'+page,{method:'POST',body,signal:controller.signal})
   .then(async res=>{if(!res.ok)throw Error();return res.json();})
   .then(data=>setResult({page,data}))
   .catch(()=>{if(!controller.signal.aborted)setResult({page,error:'No se pudo mostrar la imagen. Consulta el texto de la página.'});});
  return ()=>controller.abort();
 },[sample,page]);
 useEffect(()=>{
  if(data&&marker.current)marker.current.scrollIntoView({block:'nearest',inline:'nearest'});
 },[data,hit,zoom]);
 const go=(n:number)=>setManual({page:n,hit});
 return <div className="space-y-2">
  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
   <div className="flex items-center gap-2">
    <button className={button} aria-label="Página anterior" disabled={page<=1} onClick={()=>go(page-1)}><ChevronLeft size={15}/></button>
    <select className="rounded border border-slate-200 py-1" aria-label="Página del archivo" value={page} onChange={e=>go(Number(e.target.value))}>{pages.map((_,i)=><option key={i} value={i+1}>Página {i+1} de {pages.length}</option>)}</select>
    <button className={button} aria-label="Página siguiente" disabled={page>=pages.length} onClick={()=>go(page+1)}><ChevronRight size={15}/></button>
   </div>
   <div className="flex items-center gap-2">
    <button className={button} aria-label="Reducir" disabled={zoom===100} onClick={()=>setZoom(zoom-25)}><ZoomOut size={15}/></button>{zoom}%
    <button className={button} aria-label="Ampliar" disabled={zoom===250} onClick={()=>setZoom(zoom+25)}><ZoomIn size={15}/></button>
   </div>
  </div>
  {hit&&<div className="rounded-lg bg-sky-50 px-3 py-2 text-xs text-sky-950 break-words">
   {hit.page!==page?<button className="underline" onClick={()=>go(hit.page)}>Volver al dato en la página {hit.page}</button>:
   <>{data&&!boxes.length?'Sin ubicación única · Revisa el original':boxes.length?'Zona de lectura':'Buscando ubicación…'} · <strong>{hit.value}</strong></>}
  </div>}
  <div className="max-h-[60vh] min-h-52 overflow-auto rounded-lg border border-slate-200 bg-slate-100 p-2">
   {data?<div className="relative mx-auto shadow" style={{width:zoom+'%'}}>
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img className="block w-full" alt={'Documento original, página '+page} src={'data:image/jpeg;base64,'+data.image} onLoad={()=>marker.current?.scrollIntoView({block:'nearest',inline:'nearest'})}/>
    {boxes.map((b,i)=><span key={i} ref={i===0?marker:null} className="pointer-events-none absolute rounded-sm bg-amber-300/35 outline-2 outline-amber-600" style={{top:b.y*100+'%',left:b.x*100+'%',width:b.width*100+'%',height:b.height*100+'%'}}/>)}
   </div>:<p className="p-6 text-center">{error||'Preparando página…'}</p>}
  </div>
  <details><summary className="cursor-pointer text-xs font-semibold text-sky-800">Texto de la página · {({ocr:'OCR',text:'PDF', 'text+ocr':'PDF y OCR'} as Record<string,string>)[sample.methods[page-1]]||'Revisar'}</summary>
  <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words bg-slate-50 p-3 text-xs">{pages[page-1]}</pre></details>
 </div>;
}
