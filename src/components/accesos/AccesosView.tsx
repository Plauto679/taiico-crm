'use client';

import { Pencil, Search, Trash2, X } from 'lucide-react';
import { useMemo, useState } from 'react';
import {
    ReaderPermissions,
    updateReaderPermission, GmailGrant, updateGmailPermission,
    AccessModuleConfig,
    AccessAgentOption,
    AccessPermission,
    AccessUser,
    AccessUserInput,
    createAccessUser,
    deleteAccessUser,
    updateAccessUser,
} from '@/modules/accesos/service';

const EMPTY_USER: AccessUserInput = {
    username: '',
    password: '',
    role: 'agente',
    promotorias: [],
    rfc: '',
    aseguradoras: [],
    module_permissions: {},
};
const AGENT_OPERATION_MODULES = new Set(['agentes', 'cartera', 'pendientes', 'renovaciones']);

function normalizeSearch(value: string) {
    return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function permissionLabel(permission: string) {
    if (permission === 'operacion') return 'Operación';
    if (permission === 'lectura') return 'Lectura';
    return 'Ninguno';
}

function toInput(user: AccessUser): AccessUserInput {
    const modulePermissions = user.role === 'agente'
        ? Object.fromEntries(
            Object.entries(user.module_permissions).map(([module, permission]) => [
                module,
                permission === 'operacion' && !AGENT_OPERATION_MODULES.has(module)
                    ? 'lectura'
                    : permission,
            ]),
        ) as Record<string, AccessPermission>
        : user.module_permissions;
    return {
        username: user.username,
        password: '',
        role: user.role,
        promotorias: user.promotorias,
        rfc: user.rfc,
        aseguradoras: user.aseguradoras,
        module_permissions: modulePermissions,
    };
}

export function AccesosView({
    initialUsers,
    initialReader, initialGmail,
    modules,
    promotorias,
    agents,
}: {
    initialUsers: AccessUser[];
    initialGmail?: Record<string, GmailGrant>;
    initialReader?: ReaderPermissions;
    modules: AccessModuleConfig[];
    promotorias: string[];
    agents: AccessAgentOption[];
}) {
    const [gmail, setGmail] = useState(initialGmail);
    const [gmailEnabled, setGmailEnabled] = useState(false);
    const [reader, setReader] = useState(initialReader);
    const [readerEnabled, setReaderEnabled] = useState(false);
    const [users, setUsers] = useState(initialUsers);
    const [query, setQuery] = useState('');
    const [editing, setEditing] = useState<AccessUserInput | null>(null);
    const [isCreate, setIsCreate] = useState(false);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');

    const activeModules = useMemo(
        () => modules.filter((module) => module.key !== 'inicio'),
        [modules],
    );
    const records = useMemo(() => {
        const names = new Map(agents.map((agent) => [agent.rfc, agent.name]));
        return users.map((user) => {
            const name = user.role === 'agente' && user.rfc ? names.get(user.rfc) : undefined;
            const modules = activeModules
                .filter(({ key }) => user.module_permissions[key] !== 'ninguno')
                .map(({ label }) => label);
            if (user.role === 'admin' && user.module_permissions.pendientes === 'operacion'
                && reader?.users[user.username.toLowerCase()]) {
                modules.push('Lector y Reglas de Mesa de Control');
            }
            const searchText = normalizeSearch([
                user.username, name, user.role, user.rfc, ...user.promotorias, ...modules,
            ].join(' '));
            return { user, name, modules, searchText };
        });
    }, [users, agents, activeModules, reader]);
    const terms = normalizeSearch(query).split(/\s+/).filter(Boolean);
    const results = terms.length
        ? records.filter(({ searchText }) => terms.every((term) => searchText.includes(term)))
        : records;

    const grant = editing && !isCreate && editing.role === 'admin' ? gmail?.[editing.username.toLowerCase()] : undefined;
    const canAssignReader = !!editing && !isCreate && editing.role === 'admin'
        && reader?.users[editing.username.toLowerCase()] !== undefined;
    const selectedAgent = useMemo(
        () => editing?.role === 'agente'
            ? agents.find((agent) => agent.rfc === editing.rfc)
            : undefined,
        [agents, editing],
    );

    function openCreate() {
        setError('');
        setIsCreate(true);
        setEditing({
            ...EMPTY_USER,
            module_permissions: Object.fromEntries(
                modules.map((module) => [module.key, 'ninguno']),
            ),
        });
    }

    function openEdit(user: AccessUser) {
        setError('');
        setIsCreate(false);
        setGmailEnabled(!!gmail?.[user.username.toLowerCase()]?.enabled);
        setReaderEnabled(reader?.users[user.username.toLowerCase()] === true);
        setEditing(toInput(user));
    }

    function updateField<K extends keyof AccessUserInput>(field: K, value: AccessUserInput[K]) {
        if (!editing) return;
        setEditing({ ...editing, [field]: value });
    }

    function togglePromotoria(promotoria: string) {
        if (!editing) return;
        const current = new Set(editing.promotorias);
        if (current.has(promotoria)) current.delete(promotoria);
        else current.add(promotoria);
        updateField('promotorias', Array.from(current));
    }

    function updateModulePermission(module: string, permission: AccessPermission) {
        if (!editing) return;
        updateField('module_permissions', {
            ...editing.module_permissions,
            [module]: permission,
        });
    }

    function updateRole(role: AccessUserInput['role']) {
        if (!editing) return;
        const modulePermissions = role === 'agente'
            ? Object.fromEntries(
                Object.entries(editing.module_permissions).map(([module, permission]) => [
                    module,
                    permission === 'operacion' && !AGENT_OPERATION_MODULES.has(module)
                        ? 'lectura'
                        : permission,
                ]),
            ) as Record<string, AccessPermission>
            : editing.module_permissions;
        setEditing({ ...editing, role, module_permissions: modulePermissions });
    }

    async function save() {
        if (!editing || saving) return;
        setSaving(true);
        setError('');
        try {
            const payload = {
                ...editing,
                password: editing.password?.trim() ? editing.password : undefined,
            };
            const previous = users.find(user => user.username === editing.username);
            const changeReader = reader && canAssignReader && readerEnabled !== reader.users[editing.username.toLowerCase()];
            if (changeReader && readerEnabled && editing.module_permissions.pendientes !== 'operacion') {
                throw new Error('El lector requiere Operación en Pendientes.');
            }
            const changeGmail = grant && gmailEnabled !== grant.enabled;
            const onlyReader = (changeReader || changeGmail) && previous && JSON.stringify(editing) === JSON.stringify(toInput(previous));
            const response = onlyReader ? { user: previous } : isCreate
                ? await createAccessUser(payload)
                : await updateAccessUser(payload);
            if (changeGmail && grant) {
                try {
                    setGmail(await updateGmailPermission(editing.username, gmailEnabled, grant.revision));
                } catch (e) {
                    if (!onlyReader) throw new Error('Se guardó el usuario. Revisa el permiso de Gmail y vuelve a intentarlo.');
                    throw e;
                }
            }
            if (changeReader && reader) {
                try {
                    setReader(await updateReaderPermission(editing.username, readerEnabled, reader.revision));
                    window.location.reload();
                } catch (e) {
                    if (!onlyReader || changeGmail) throw new Error('Se guardaron los demás cambios. El permiso del lector quedó pendiente. Recarga Accesos y verifica el permiso.');
                    throw e;
                }
            }
            setUsers((current) => {
                const withoutUser = current.filter(
                    (user) => user.username !== response.user.username,
                );
                return [...withoutUser, response.user].sort((a, b) => a.username.localeCompare(b.username));
            });
            setEditing(null);
        } catch (saveError) {
            setError(saveError instanceof Error ? saveError.message : 'No se pudo guardar el usuario');
        } finally {
            setSaving(false);
        }
    }

    async function removeUser(username: string) {
        if (!window.confirm(`¿Eliminar el usuario ${username}?`)) return;
        setError('');
        await deleteAccessUser(username);
        setUsers((current) => current.filter((user) => user.username !== username));
    }

    return (
        <div className="flex h-full min-h-0 flex-col gap-4">
            <div className="flex items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-white">Accesos</h1>
                    <p className="text-sm text-blue-100">
                        Administra usuarios, roles, promotorías y permisos por módulo.
                    </p>
                </div>
                <button
                    type="button"
                    onClick={openCreate}
                    className="min-h-11 shrink-0 cursor-pointer rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow hover:bg-blue-700"
                >
                    Crear usuario
                </button>
            </div>

            {error && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
                    {error}
                </div>
            )}

            <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-white p-3 shadow-sm">
                <div className="relative min-w-0 flex-[1_1_20rem]">
                    <Search aria-hidden="true" size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
                    <input
                        type="search"
                        aria-label="Buscar por usuario, nombre, RFC, promotoría, rol o módulo"
                        placeholder="Buscar por usuario, nombre, RFC, promotoría, rol o módulo"
                        value={query}
                        onChange={(event) => setQuery(event.target.value)}
                        className="h-11 w-full rounded-lg border border-slate-300 bg-slate-50 px-10 text-sm text-slate-900 placeholder:text-slate-500 focus:outline-2 focus:outline-blue-600 [&::-webkit-search-cancel-button]:hidden"
                    />
                    {query && (
                        <button
                            type="button"
                            aria-label="Limpiar búsqueda"
                            onClick={() => setQuery('')}
                            className="absolute inset-y-0 right-0 grid w-11 cursor-pointer place-items-center rounded-lg text-slate-600 hover:bg-slate-200"
                        >
                            <X size={18} aria-hidden="true" />
                        </button>
                    )}
                </div>
                <span role="status" className="pr-2 text-sm font-medium tabular-nums text-slate-600">
                    {terms.length > 0 && `${results.length} de `}{users.length} {users.length === 1 ? 'usuario' : 'usuarios'}
                </span>
            </div>

            <ul className="@container min-h-0 space-y-3 overflow-y-auto pb-2">
                {results.map(({ user, name, modules }) => (
                    <li
                        key={user.username}
                        className="grid items-center gap-4 rounded-xl bg-white p-4 text-sm text-slate-700 shadow-sm @3xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)_auto]"
                    >
                        <div className="min-w-0 [overflow-wrap:anywhere]">
                            <div className="flex flex-wrap items-center gap-2">
                                <h2 className="text-base font-semibold text-slate-900">{user.username}</h2>
                                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold capitalize ${user.role === 'admin'
                                    ? 'bg-violet-100 text-violet-800' : 'bg-blue-50 text-blue-800'}`}>
                                    {user.role}
                                </span>
                            </div>
                            {name && <p className="mt-1">{name}</p>}
                            <p className="mt-1 text-slate-600">RFC {user.rfc || '—'}</p>
                        </div>
                        <div className="space-y-1 [overflow-wrap:anywhere]">
                            <p><strong className="font-semibold">Promotoría</strong> {user.promotorias.join(', ') || '—'}</p>
                            <p><strong className="font-semibold">Módulos activos</strong> {modules.join(', ') || 'Ninguno'}</p>
                        </div>
                        <div className="flex gap-3" role="group" aria-label={`Acciones de ${user.username}`}>
                            <button
                                type="button"
                                onClick={() => openEdit(user)}
                                className="inline-flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-2 rounded-lg bg-blue-600 px-3 font-semibold text-white hover:bg-blue-700"
                            >
                                <Pencil size={16} aria-hidden="true" />
                                Editar
                            </button>
                            <button
                                type="button"
                                onClick={() => removeUser(user.username)}
                                className="inline-flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 font-semibold text-red-700 hover:bg-red-100"
                            >
                                <Trash2 size={16} aria-hidden="true" />
                                Eliminar
                            </button>
                        </div>
                    </li>
                ))}
                {!results.length && (
                    <li className="rounded-xl bg-white p-6 text-center text-sm text-slate-600">
                        {users.length ? 'No se encontraron usuarios. Prueba con otra búsqueda.' : 'Aún no hay usuarios registrados.'}
                    </li>
                )}
            </ul>

            {editing && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-6">
                    <div className="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-2xl bg-white shadow-2xl">
                        <div className="border-b px-6 py-4">
                            <h2 className="text-lg font-bold text-slate-900">
                                {isCreate ? 'Crear usuario' : 'Editar usuario'}
                            </h2>
                            <p className="text-sm text-slate-500">
                                Los permisos generales se guardan en Drive. El permiso del lector se guarda en Mesa de Control.
                            </p>
                        </div>
                        <div className="grid gap-4 overflow-y-auto px-6 py-5 md:grid-cols-2">
                            <label className="text-sm font-semibold text-slate-700">
                                Usuario
                                <input
                                    value={editing.username}
                                    onChange={(event) => updateField('username', event.target.value)}
                                    disabled={!isCreate}
                                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                />
                            </label>
                            <label className="text-sm font-semibold text-slate-700">
                                Contraseña {isCreate ? '' : '(opcional)'}
                                <input
                                    type="password"
                                    value={editing.password || ''}
                                    onChange={(event) => updateField('password', event.target.value)}
                                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                />
                            </label>
                            <label className="text-sm font-semibold text-slate-700">
                                Rol
                                <select
                                    value={editing.role}
                                    onChange={(event) => updateRole(event.target.value as AccessUserInput['role'])}
                                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                >
                                    <option value="admin">Admin</option>
                                    <option value="agente">Agente</option>
                                </select>
                            </label>
                            {editing.role === 'agente' ? (
                                <label className="text-sm font-semibold text-slate-700">
                                    Agente relacionado
                                    <select
                                        value={editing.rfc}
                                        onChange={(event) => {
                                            const agent = agents.find((item) => item.rfc === event.target.value);
                                            if (!agent) return updateField('rfc', '');
                                            setEditing({
                                                ...editing,
                                                rfc: agent.rfc,
                                                promotorias: agent.promotoria ? [agent.promotoria.toUpperCase()] : [],
                                                aseguradoras: editing.aseguradoras.length ? editing.aseguradoras : ['METLIFE'],
                                            });
                                        }}
                                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                    >
                                        <option value="">Selecciona un agente</option>
                                        {agents.map((agent) => (
                                            <option key={`${agent.rfc}-${agent.definitive_key}-${agent.start_key}`} value={agent.rfc}>
                                                {agent.name} · RFC {agent.rfc}
                                            </option>
                                        ))}
                                    </select>
                                    {selectedAgent && (
                                        <span className="mt-2 block text-xs font-normal text-slate-500">
                                            Clave definitiva: {selectedAgent.definitive_key || '—'} · Clave de arranque: {selectedAgent.start_key || '—'}
                                        </span>
                                    )}
                                </label>
                            ) : (
                                <label className="text-sm font-semibold text-slate-700">
                                    RFC
                                    <input
                                        value={editing.rfc}
                                        onChange={(event) => updateField('rfc', event.target.value)}
                                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal uppercase"
                                    />
                                </label>
                            )}
                            <label className="text-sm font-semibold text-slate-700 md:col-span-2">
                                Aseguradoras
                                <input
                                    value={editing.aseguradoras.join(', ')}
                                    onChange={(event) => updateField(
                                        'aseguradoras',
                                        event.target.value.split(',').map((item) => item.trim()).filter(Boolean),
                                    )}
                                    placeholder="Ej. METLIFE, SURA"
                                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                />
                            </label>
                            <div className="md:col-span-2">
                                <p className="mb-2 text-sm font-semibold text-slate-700">Promotoría</p>
                                <div className="flex flex-wrap gap-2">
                                    {promotorias.map((promotoria) => (
                                        <label key={promotoria} className="flex items-center gap-2 rounded-full border px-3 py-2 text-sm">
                                            <input
                                                type="checkbox"
                                                checked={editing.promotorias.includes(promotoria)}
                                                onChange={() => togglePromotoria(promotoria)}
                                            />
                                            {promotoria}
                                        </label>
                                    ))}
                                </div>
                            </div>
                            <div className="md:col-span-2">
                                <p className="mb-2 text-sm font-semibold text-slate-700">Permisos por módulo</p>
                                <div className="grid gap-3 md:grid-cols-3">
                                    {grant && <label className="text-sm font-semibold text-slate-700">
                                        Sincronización de correo con Contacto con Clientes
                                        <select className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                            disabled={saving} value={gmailEnabled?'si':'no'} onChange={e=>setGmailEnabled(e.target.value==='si')}>
                                            <option value="no">Sin permiso</option><option value="si">Permitir activación</option>
                                        </select>
                                        <span className="text-xs font-normal text-slate-600">Requiere Mail, Clientes y cartera MetLife. El acceso al historial se administra por separado. El titular activa la lectura en Mail. Revocar detiene la sincronización.</span>
                                    </label>}
                                    {canAssignReader && (
                                        <label className="text-sm font-semibold text-slate-700">
                                            Lector y Reglas de Mesa de Control
                                            <select
                                                aria-label="Lector y Reglas de Mesa de Control"
                                                value={readerEnabled ? 'operacion' : 'ninguno'}
                                                disabled={saving}
                                                onChange={event => setReaderEnabled(event.target.value === 'operacion')}
                                                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                            >
                                                <option value="ninguno">Ninguno</option>
                                                <option value="operacion">Operación</option>
                                            </select>
                                            {editing.module_permissions.pendientes !== 'operacion' &&
                                                <span className="text-xs font-normal text-amber-800">Requiere Operación en Pendientes.</span>}
                                        </label>
                                    )}
                                    {activeModules.filter(module => !['contacto', 'portales', 'activos'].includes(module.key) || editing.role === 'admin').map((module) => (
                                        <label key={module.key} className="text-sm font-semibold text-slate-700">
                                            {module.label}
                                            <select
                                                value={editing.module_permissions[module.key] || 'ninguno'}
                                                onChange={(event) => updateModulePermission(
                                                    module.key,
                                                    event.target.value as AccessPermission,
                                                )}
                                                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-normal"
                                            >
                                                <option value="ninguno">{permissionLabel('ninguno')}</option>
                                                <option value="lectura">{permissionLabel('lectura')}</option>
                                                {(editing.role === 'admin' || AGENT_OPERATION_MODULES.has(module.key)) && (
                                                    <option value="operacion">{permissionLabel('operacion')}</option>
                                                )}
                                            </select>
                                        </label>
                                    ))}
                                </div>
                            </div>
                        </div>
                        {error && <p role="alert" className="px-6 py-2 text-sm text-red-800">{error}</p>}
                        <div className="flex justify-end gap-3 border-t px-6 py-4">
                            <button
                                type="button"
                                onClick={() => setEditing(null)}
                                className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-600 hover:bg-slate-50"
                            >
                                Cancelar
                            </button>
                            <button
                                type="button"
                                onClick={save}
                                disabled={saving}
                                className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                            >
                                {saving ? 'Guardando...' : 'Guardar'}
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
