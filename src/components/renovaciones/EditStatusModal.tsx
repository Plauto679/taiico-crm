import { useState } from 'react';
import { X, Mail } from 'lucide-react';
import { prepareRenewalMail, RenewalMailDraft } from '@/modules/renovaciones/service';
import { RenewalFolderModal } from './RenewalFolderModal';
import { RenewalMailComposer } from './RenewalMailComposer';

import { RENEWAL_STATUS_OPTIONS } from '@/lib/renewal-statuses';

interface EditStatusModalProps {
    isOpen: boolean;
    onClose: () => void;
    onSave: (newStatus: string | null, expediente: string | null, email: string | null) => Promise<void>;
    onFolderLinked: (url: string) => void;
    onEmailSent: (status: 'Enviada Manual' | 'Enviado al agente' | 'Enviado al prospectador') => Promise<void>;
    currentStatus?: string | null;
    currentExpediente?: string | null;
    currentEmail?: string | null;
    policyNumber: string;
    insurer: string;
    type: string;
    clientName: string;
    endDate: string;
    prepareMailDraft?: (target: 'client' | 'agent' | 'prospector', email: string) => Promise<RenewalMailDraft>;
    documentReadOnly?: boolean;
    suraFolder?: { sura_policy_id: string; start_date: string; client_id: string };
    readOnly?: boolean;
}

export const EditStatusModal = (props: EditStatusModalProps) => {
    if (!props.isOpen) return null;
    return <EditStatusModalContent {...props} />;
};

const EditStatusModalContent = ({
    onClose,
    onSave,
    onEmailSent,
    onFolderLinked,
    currentStatus,
    currentExpediente,
    currentEmail,
    policyNumber,
    insurer,
    type,
    clientName,
    endDate,
    prepareMailDraft,
    suraFolder,
    documentReadOnly = false,
    readOnly = false
}: EditStatusModalProps) => {
    const [status, setStatus] = useState<string | null>(currentStatus || null);
    const [expediente, setExpediente] = useState<string>(currentExpediente || '');
    const [email, setEmail] = useState<string>(currentEmail || '');
    const [sendingTarget, setSendingTarget] = useState<'client' | 'agent' | 'prospector' | null>(null);
    const [isSaving, setIsSaving] = useState(false);
    const [draft, setDraft] = useState<RenewalMailDraft | null>(null);
    const [mailError, setMailError] = useState('');
    const [folderOpen, setFolderOpen] = useState(false);

    const handleSave = async () => {
        setIsSaving(true);
        try {
            await onSave(status, expediente || null, email || null);
            onClose();
        } catch (error: unknown) {
            console.error('Failed to update renewal', error);
            const detail = error instanceof Error ? error.message : 'Desconocido';
            alert('Error al actualizar la póliza: ' + detail);
        } finally {
            setIsSaving(false);
        }
    };

    const prepareMail = async (target: 'client' | 'agent' | 'prospector') => {
        if (sendingTarget || isSaving) return;
        setSendingTarget(target); setMailError('');
        try {
            setDraft(prepareMailDraft ? await prepareMailDraft(target, email) : await prepareRenewalMail({
                insurer, type, policy_number: String(policyNumber), target,
                end_date: endDate, expediente,
                ...(target === 'client' && email.trim() ? { contact_email: email.trim() } : {}),
            }));
        } catch (error) {
            setMailError(error instanceof Error ? error.message : 'No se pudo preparar el correo.');
        } finally { setSendingTarget(null); }
    };
    const handleSendEmail = () => prepareMail('client');
    const handleSendAgentEmail = () => prepareMail('agent');

    const isSending = sendingTarget !== null;
    const canSendToAgent = (insurer.toLowerCase() === 'metlife' && ['GMM', 'VIDA'].includes(type.toUpperCase()))
        || ['AARCO_AXA', 'AARCO', 'AXA'].includes(insurer.toUpperCase())
        || (insurer === 'SURA' && !!prepareMailDraft);

    if (folderOpen) return <RenewalFolderModal target={{ ...suraFolder, insurer, type, policy_number: String(policyNumber), end_date: endDate }} onClose={() => setFolderOpen(false)} onLinked={url => { setExpediente(url); onFolderLinked(url); }} />;

    if (draft) return <RenewalMailComposer draft={draft} onBack={() => setDraft(null)} onSent={async () => { await onEmailSent(draft.target === 'agent' ? 'Enviado al agente' : draft.target === 'prospector' ? 'Enviado al prospectador' : 'Enviada Manual'); onClose(); }} />;

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-2 sm:p-4">
            <div role="dialog" aria-modal="true" aria-label="Actualizar Póliza" className="max-h-[calc(100dvh-1rem)] w-full max-w-md overflow-y-auto rounded-lg bg-white p-4 shadow-xl sm:p-6">
                <div className="flex justify-between items-center mb-4">
                    <h3 className="text-lg font-medium text-gray-900">
                        Actualizar Póliza
                    </h3>
                    <button
                        onClick={onClose}
                        disabled={isSending || isSaving}
                        className="text-gray-400 hover:text-gray-500"
                    >
                        <X className="h-6 w-6" />
                    </button>
                </div>

                <div className="space-y-4">
                    <div>
                        <p className="text-sm text-gray-500">Aseguradora: <span className="font-medium text-gray-900">{insurer}</span></p>
                        <p className="text-sm text-gray-500">Póliza: <span className="font-medium text-gray-900">{policyNumber}</span></p>
                        <p className="text-sm text-gray-500">Cliente: <span className="font-medium text-gray-900">{clientName}</span></p>
                    </div>

                    <div>
                        <label htmlFor="status" className="block text-sm font-medium text-gray-700 mb-1">
                            Estatus de Renovación
                        </label>
                        <select
                            id="status"
                            disabled={readOnly || isSaving || isSending}
                            value={status || ''}
                            onChange={(e) => setStatus(e.target.value || null)}
                            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-gray-900"
                        >
                            <option value="">Seleccionar estatus</option>
                            {currentStatus && !RENEWAL_STATUS_OPTIONS.includes(currentStatus as typeof RENEWAL_STATUS_OPTIONS[number]) && (
                                <option value={currentStatus} disabled>
                                    Estatus anterior: {currentStatus}
                                </option>
                            )}
                            {RENEWAL_STATUS_OPTIONS.map((option) => (
                                <option key={option} value={option}>{option}</option>
                            ))}
                        </select>
                    </div>

                    <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">{documentReadOnly ? 'Documentación' : 'Link Expediente'}</label>
                        <input
                            type="text"
                            readOnly={documentReadOnly || readOnly}
                            value={expediente}
                            onChange={(e) => setExpediente(e.target.value)}
                            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-gray-900"
                            placeholder="Link o ruta a la carpeta"
                        />
                        {!readOnly && (!documentReadOnly || (suraFolder && !expediente.trim())) && <button type="button" disabled={isSending || isSaving} onClick={() => setFolderOpen(true)} className="mt-2 text-sm font-semibold text-blue-700 underline">Crear expediente de renovación / agregar archivos</button>}
                    </div>

                    <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Email de Contacto</label>
                        <input
                            type="email"
                            disabled={readOnly || isSaving || isSending}
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            className="w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-gray-900"
                            placeholder="ejemplo@correo.com"
                        />
                    </div>
                </div>

                <div className="mt-6 flex flex-col gap-3">
                    {mailError && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{mailError}</p>}
                    {!readOnly && <div className="flex flex-wrap gap-3">
                        <button
                            onClick={handleSendEmail}
                            disabled={isSending || isSaving}
                            className="inline-flex items-center px-4 py-2 text-sm font-medium text-white bg-green-600 border border-transparent rounded-md hover:bg-green-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-green-500 disabled:opacity-50"
                        >
                            <Mail className="h-4 w-4 mr-2" />
                            {sendingTarget === 'client' ? 'Preparando…' : 'Enviar al cliente'}
                        </button>
                        <button
                            onClick={() => prepareMail('prospector')}
                            disabled={isSending || isSaving}
                            className="inline-flex items-center px-4 py-2 text-sm font-medium text-white bg-blue-600 border border-transparent rounded-md hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 disabled:opacity-50"
                        >
                            <Mail className="h-4 w-4 mr-2" />
                            {sendingTarget === 'prospector' ? 'Preparando…' : 'Enviar al prospectador'}
                        </button>
                        {canSendToAgent && (
                            <button
                                onClick={handleSendAgentEmail}
                                disabled={isSending || isSaving}
                                className="inline-flex flex-auto items-center justify-center px-4 py-2 text-sm font-medium text-white bg-indigo-600 border border-transparent rounded-md hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 disabled:opacity-50"
                            >
                                <Mail className="h-4 w-4 mr-2" />
                                {sendingTarget === 'agent' ? 'Preparando…' : 'Enviar al agente'}
                            </button>
                        )}
                    </div>}

                    <div className="grid grid-cols-2 gap-3 sm:flex sm:justify-end sm:space-x-3">
                        <button
                            onClick={onClose}
                            disabled={isSending || isSaving}
                            className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500"
                        >
                            Cancelar
                        </button>
                        {!readOnly && <button
                            onClick={handleSave}
                            disabled={isSending || isSaving}
                            className="inline-flex items-center px-4 py-2 text-sm font-medium text-white bg-blue-600 border border-transparent rounded-md hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 disabled:opacity-50"
                        >
                            {isSaving ? 'Guardando...' : 'Guardar'}
                        </button>}
                    </div>
                </div>
            </div>
        </div>
    );
}
