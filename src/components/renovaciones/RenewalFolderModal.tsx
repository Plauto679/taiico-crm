'use client';
import { useEffect, useState } from 'react';
import { fetchFromApi } from '@/lib/api';

type Target = { insurer: string; type: string; policy_number: string; end_date: string };
type Result = { expediente_url: string; folder_name: string; files: { name: string; ok: boolean; message: string }[] };
export function RenewalFolderModal({ target, onClose, onLinked }: { target: Target; onClose: () => void; onLinked: (url: string) => void }) {
    const [context, setContext] = useState<{ ready: boolean; message: string; folder_name: string } | null>(null);
    const [files, setFiles] = useState<File[]>([]);
    const [busy, setBusy] = useState(false);
    const [dragging, setDragging] = useState(false);
    const [error, setError] = useState('');
    const [result, setResult] = useState<Result | null>(null);
    const query = new URLSearchParams(target).toString();
    useEffect(() => {
        let active = true;
        fetchFromApi<{ ready: boolean; message: string; folder_name: string }>(`/renovaciones/expediente?${query}`)
            .then(value => { if (active) setContext(value); })
            .catch(e => { if (active) setError(e instanceof Error ? e.message : 'No se pudo consultar el expediente.'); });
        return () => { active = false; };
    }, [query]);
    const add = (incoming: File[]) => {
        if (busy) return;
        const combined = [...files];
        for (const file of incoming) {
            if (combined.some(f => f.name === file.name)) { setError('Hay archivos con el mismo nombre. Renómbralos antes de agregarlos.'); continue; }
            combined.push(file);
        }
        if (combined.length > 20 || combined.reduce((n, f) => n + f.size, 0) > 25 * 1024 * 1024) {
            setError('El máximo es 20 archivos y 25 MB en total.'); return;
        }
        setFiles(combined);
    };
    const submit = async () => {
        setBusy(true); setError('');
        const data = new FormData();
        Object.entries(target).forEach(([key, value]) => data.append(key, value));
        files.forEach(file => data.append('files', file));
        try {
            const response = await fetchFromApi<Result>('/renovaciones/expediente', { method: 'POST', body: data });
            setResult(response); onLinked(response.expediente_url);
            const failed = new Set(response.files.filter(f => !f.ok).map(f => f.name));
            setFiles(previous => previous.filter(f => failed.has(f.name)));
        } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo crear el expediente.'); }
        finally { setBusy(false); }
    };
    return <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-labelledby="renewal-folder-title">
        <div className="max-h-[90dvh] w-full max-w-lg overflow-y-auto rounded-xl bg-white p-6 text-slate-900 shadow-xl">
            <h2 id="renewal-folder-title" className="text-xl font-semibold">Crear expediente de renovación</h2>
            <p className="mt-2 text-sm text-slate-600">La carpeta se guardará dentro del expediente único del cliente. Si ya existe, se reutilizará.</p>
            {error && <p role="alert" className="mt-3 rounded bg-red-50 p-3 text-sm text-red-800">{error}</p>}
            {!context && !error && <p className="mt-4" role="status">Comprobando expediente…</p>}
            {context && !context.ready && <div className="mt-4 rounded bg-amber-50 p-4"><p>{context.message}</p><a href="/clientes" className="mt-2 inline-block font-semibold text-blue-700 underline">Ir a Clientes</a></div>}
            {context?.ready && <>
                <p className="my-4 break-words rounded bg-slate-50 p-3 text-sm"><strong>Nombre de la carpeta:</strong><br />{result?.folder_name || context.folder_name}</p>
                <div onDragOver={e => { e.preventDefault(); if (!busy) setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); add(Array.from(e.dataTransfer.files)); }} className={`rounded-lg border-2 border-dashed p-6 text-center ${dragging ? 'border-blue-500 bg-blue-50' : 'border-slate-300'}`}>
                    <p className="text-sm">Arrastra los archivos aquí o selecciónalos</p>
                    <input aria-label="Archivos de la renovación" type="file" multiple disabled={busy} className="mt-3 block w-full text-sm" onChange={e => { add(Array.from(e.target.files || [])); e.target.value = ''; }} />
                    <p className="mt-2 text-xs text-slate-500">Opcionales · Máximo 20 archivos y 25 MB en total.</p>
                </div>
                <ul className="mt-3 space-y-2">{files.map(file => <li key={file.name} className="flex items-center justify-between gap-2 text-sm"><span className="break-all">{file.name} ({Math.ceil(file.size / 1024)} KB)</span><button disabled={busy} onClick={() => setFiles(files.filter(f => f !== file))} className="text-red-700 underline">Quitar</button></li>)}</ul>
            </>}
            {result && <div role="status" className="mt-4 rounded bg-slate-50 p-3 text-sm"><a href={result.expediente_url} target="_blank" rel="noreferrer" className="font-semibold text-blue-700 underline">Abrir expediente en Drive</a><p>La liga ya quedó guardada en la renovación.</p><ul>{result.files.map(f => <li key={f.name} className={f.ok ? 'text-green-800' : 'text-red-800'}>{f.name}: {f.message}</li>)}</ul></div>}
            <div className="mt-5 flex justify-end gap-3"><button disabled={busy} onClick={onClose} className="rounded border px-4 py-2 disabled:opacity-50">{result ? 'Volver a la póliza' : 'Cancelar'}</button>{context?.ready && <button disabled={busy} onClick={submit} className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-50">{busy ? 'Guardando en Drive…' : result ? (files.length ? 'Subir archivos pendientes' : 'Verificar expediente') : 'Crear expediente y subir archivos'}</button>}</div>
        </div>
    </div>;
}
