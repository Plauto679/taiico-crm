'use client';
import {useState} from 'react';

export type IdentityResult = {person:string; certified:boolean; complete:boolean; address_matches:boolean; proof_id:string; replacement:string};
export type Signals = {front:boolean; back:boolean; mark:boolean; edge:boolean; address:boolean; unread:string[]};
type Doc = {id:string;name:string;kind:string;identity_check?:IdentityResult};
const yesNo = (v?:boolean)=>v===undefined?'':v?'yes':'no';
const field = 'block w-full rounded-lg border border-slate-300 bg-white p-2';
function Question({label,value,set}:{label:string;value:string;set:(s:string)=>void}){
    return <label className="block">{label}<select className={field} value={value} onChange={e=>set(e.target.value)}>
        <option value="">Por verificar</option><option value="yes">Sí</option><option value="no">No</option>
    </select></label>;
}
export function IdentityCheck({doc,documents,signals,disabled,save,label}:{doc:Doc;documents:Doc[];signals:Signals;disabled:boolean;save?:(r:IdentityResult)=>void;label:(key:string)=>string}){
    const prior = doc.identity_check;
    const [person,setPerson]=useState(prior?.person || '');
    const [complete,setComplete]=useState(yesNo(prior?.complete));
    const [certified,setCertified]=useState(yesNo(prior?.certified));
    const [matches,setMatches]=useState(yesNo(prior?.address_matches));
    const [proof,setProof]=useState(prior?.proof_id || '');
    const [replacement,setReplacement]=useState(prior?.replacement || '');
    const proofs=documents.filter(d=>d.kind==='Comprobante de domicilio');
    const others=documents.filter(d=>d.id!==doc.id && d.kind===doc.kind && !d.identity_check?.replacement);
    return <div className="space-y-2 rounded-xl border border-sky-200 bg-sky-50 p-3 text-sm">
        <h4 className="font-semibold">Revisión de la identificación</h4>
        <p>{signals.mark?'Se detectó una posible leyenda de cotejo. Verifica que el agente haya indicado «Cotejado contra original» y revisa su nombre, clave, fecha y firma.':'No se reconoció la leyenda de cotejo. Verifica el original.'}</p>
        <p>{signals.front && signals.back?'Se reconocieron indicios de ambas caras.':'No se reconocieron ambas caras.'} {signals.edge?'Hay texto junto al borde. Posible recorte. ':''}Comprueba las cuatro esquinas y que todos los datos sean legibles.</p>
        {!signals.address && <p className="text-amber-900">Domicilio o CP sin lectura completa. Si falta en la identificación, exige un comprobante.</p>}
        {!!signals.unread.length && <p className="text-amber-900">Sin lectura segura · {signals.unread.map(label).join(', ')}</p>}
        {save && <details className="border-t border-sky-200 pt-2">
            <summary className="cursor-pointer font-semibold text-sky-900">{prior?'Revisar resultado guardado · '+prior.person:'Verificar leyenda de cotejo, integridad y domicilio'}</summary>
            <fieldset disabled={disabled} className="mt-3 space-y-3">
                <label className="block">Persona identificada<input maxLength={200} className={field} value={person} onChange={e=>setPerson(e.target.value)}/></label>
                {!!others.length && <label className="block">Versión del documento<select className={field} value={replacement} onChange={e=>setReplacement(e.target.value)}>
                    <option value="">Revisar esta identificación</option>
                    {others.map(d=><option key={d.id} value={d.id}>Sustituida por {d.name} · {d.id.slice(0,6)}</option>)}
                </select></label>}
                {!replacement && <>
                    <Question label="¿El agente indicó «Cotejado contra original» en la identificación?" value={certified} set={setCertified}/>
                    <Question label="¿Ambas caras completas, legibles y sin recortes?" value={complete} set={setComplete}/>
                    <Question label="¿El domicilio está completo y coincide con la solicitud?" value={matches} set={setMatches}/>
                    {matches==='no' && <label className="block">Comprobante de domicilio verificado<select className={field} value={proof} onChange={e=>setProof(e.target.value)}>
                        <option value="">Pendiente de comprobante</option>{proofs.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}
                    </select></label>}
                    {(complete==='no'||certified==='no'||(matches==='no'&&!proof)) && <p className="text-amber-900">La validación quedará pendiente. Puedes solicitar corrección al volver al expediente.</p>}
                </>}
                <button type="button" disabled={!person.trim() || (!replacement && (!complete || !certified || !matches))}
                    className="rounded-lg bg-sky-900 px-3 py-2 text-white disabled:opacity-40"
                    onClick={()=>save({person,complete:complete==='yes',certified:certified==='yes',address_matches:matches==='yes',proof_id:!replacement && matches==='no'?proof:'',replacement})}>Guardar revisión de identificación</button>
            </fieldset>
        </details>}
    </div>;
}
