'use client';

import { HistoryLink } from '@/components/contacto/HistoryLink';

import { useState } from 'react';
import { X, Trash2 } from 'lucide-react';
import { Cliente } from '@/lib/types/clientes';

interface EditClientModalProps {
    isOpen: boolean;
    onClose: () => void;
    client: Cliente | null;
    onSave: (originalNombre: string, updatedClient: Cliente, generateExpediente?: boolean) => Promise<void>;
    onDelete: (nombre: string) => Promise<void>;
}

export function EditClientModal(props: EditClientModalProps) {
    if (!props.isOpen || !props.client) return null;
    return <ClientForm key={props.client.id || props.client.nombre} {...props} client={props.client}/>;
}

function ClientForm({ onClose, client, onSave, onDelete }: EditClientModalProps & {client: Cliente}) {
    const [nombre, setNombre] = useState(client.nombre || '');
    const [rfc, setRfc] = useState(client.rfc || '');
    const [correo, setCorreo] = useState(client.correo || '');
    const [telefono, setTelefono] = useState(client.telefono || '');
    const [waConsent, setWaConsent] = useState<boolean | undefined>(undefined);
    const [expedienteUrl, setExpedienteUrl] = useState(client.expediente_url || '');
    const [isSaving, setIsSaving] = useState(false);
    const [isDeleting, setIsDeleting] = useState(false);
    const [generateExpediente, setGenerateExpediente] = useState(false);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!nombre.trim()) return;

        setIsSaving(true);
        try {
            await onSave(client.nombre, {
                nombre: nombre.trim(),
                rfc: rfc.trim().toUpperCase() || undefined,
                correo: correo.trim() || undefined,
                telefono: telefono.trim() || undefined,
                whatsapp_renovaciones: waConsent,
                expediente_url: expedienteUrl.trim() || null,
            }, generateExpediente);
            onClose();
        } catch (error) {
            console.error('Error updating client:', error);
            alert(error instanceof Error ? error.message : 'Error al actualizar el cliente');
        } finally {
            setIsSaving(false);
        }
    };

    const handleDelete = async () => {
        if (!confirm('¿Estás seguro de que deseas eliminar este cliente? Esta acción no se puede deshacer.')) return;

        setIsDeleting(true);
        try {
            await onDelete(client.nombre);
            onClose();
        } catch (error) {
            console.error('Error deleting client:', error);
            alert(error instanceof Error ? error.message : 'Error al eliminar el cliente');
        } finally {
            setIsDeleting(false);
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4 backdrop-blur-sm">
            <div className="max-h-[92vh] w-full max-w-md overflow-y-auto rounded-xl bg-white p-6 shadow-xl">
                <div className="flex justify-between items-center mb-4">
                    <h3 className="text-lg font-medium text-gray-900">Editar Cliente</h3>
                    <button onClick={onClose} className="text-gray-400 hover:text-gray-500">
                        <X className="h-6 w-6" />
                    </button>
                </div>

                {client?.id && <HistoryLink clientId={client.id}/>}
                <form onSubmit={handleSubmit} className="space-y-4">
                    <div>
                        <label htmlFor="edit-nombre" className="block text-sm font-medium text-gray-700">
                            Nombre de Cliente <span className="text-red-500">*</span>
                        </label>
                        <input
                            type="text"
                            id="edit-nombre"
                            required
                            value={nombre}
                            onChange={(e) => setNombre(e.target.value)}
                            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm text-gray-900"
                        />
                    </div>

                    <div>
                        <label htmlFor="edit-expediente" className="block text-sm font-medium text-gray-700">
                            Liga del expediente único (Opcional)
                        </label>
                        <input
                            type="url"
                            id="edit-expediente"
                            placeholder="https://drive.google.com/drive/folders/..."
                            value={expedienteUrl}
                            onChange={(e) => setExpedienteUrl(e.target.value)}
                            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm text-gray-900"
                        />
                        <p className="mt-1 text-xs text-slate-500">Debe ser la carpeta única correspondiente al RFC del cliente.</p>
                    </div>

                    <div>
                        <label htmlFor="edit-rfc" className="block text-sm font-medium text-gray-700">
                            RFC (Opcional)
                        </label>
                        <input
                            type="text"
                            id="edit-rfc"
                            value={rfc}
                            onChange={(e) => { setRfc(e.target.value.toUpperCase()); setWaConsent(false); setGenerateExpediente(false); setExpedienteUrl(''); }}
                            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm text-gray-900"
                        />
                        <p className="mt-1 text-xs text-slate-500">El cliente puede guardarse sin RFC. Para generar su expediente único, completa el RFC.</p>
                        {!!rfc.trim() && <label className="mt-3 flex items-start gap-2 rounded-lg bg-indigo-50 p-3 text-sm text-indigo-900">
                            <input type="checkbox" checked={generateExpediente} disabled={isSaving} onChange={e => setGenerateExpediente(e.target.checked)} className="mt-1" />
                            <span>Generar o vincular expediente al guardar.<span className="mt-1 block text-xs">Si ya existe una carpeta con este RFC, se reutiliza. La liga se completa automáticamente.</span></span>
                        </label>}
                    </div>

                    <div>
                        <label htmlFor="edit-correo" className="block text-sm font-medium text-gray-700">
                            Correo (Opcional)
                        </label>
                        <input
                            type="email"
                            id="edit-correo"
                            value={correo}
                            onChange={(e) => setCorreo(e.target.value)}
                            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm text-gray-900"
                        />
                    </div>

                    <div>
                        <label htmlFor="edit-telefono" className="block text-sm font-medium text-gray-700">
                            Teléfono (Opcional)
                        </label>
                        <input
                            type="text"
                            id="edit-telefono"
                            value={telefono}
                            onChange={(e) => { setTelefono(e.target.value); setWaConsent(false); }}
                            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm text-gray-900"
                        />
                    </div>

                    <label className="flex items-start gap-2 text-sm text-gray-700">
                        <input type="checkbox" className="mt-1" disabled={!telefono.trim()}
                            checked={waConsent ?? client.whatsapp_renovaciones ?? false}
                            onChange={e => setWaConsent(e.target.checked)} />
                        <span>El cliente autorizó recibir avisos de renovación MetLife GMM por WhatsApp en este número.</span>
                    </label>
                    <div className="mt-6 flex justify-between items-center">
                        <button
                            type="button"
                            onClick={handleDelete}
                            disabled={isDeleting || isSaving}
                            className="inline-flex items-center px-4 py-2 text-sm font-medium text-white bg-red-600 border border-transparent rounded-md hover:bg-red-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-red-500 disabled:opacity-50"
                        >
                            <Trash2 className="h-4 w-4 mr-2" />
                            Eliminar cliente
                        </button>

                        <div className="flex space-x-3">
                            <button
                                type="button"
                                onClick={onClose}
                                className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500"
                            >
                                Cancelar
                            </button>
                            <button
                                type="submit"
                                disabled={isSaving || isDeleting}
                                className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 border border-transparent rounded-md hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 disabled:opacity-50"
                            >
                                {isSaving ? 'Guardando...' : 'Guardar'}
                            </button>
                        </div>
                    </div>
                </form>
            </div>
        </div>
    );
}
