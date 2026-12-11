"""MCP/Plauto adapters reuse the collection log's scoped storage and serialization."""
from uuid import UUID, uuid5
from services import collection_follow_ups as history

NAMESPACE = UUID('b9fc70c4-763c-4b28-83e6-40ddba56bb4a')


def execute_follow_up(name, args, context):
    args = {**args, 'insurer': 'Metlife' if args['insurer'] == 'METLIFE' else args['insurer']}
    if name == 'get_receivable_follow_ups':
        return history.get_follow_ups(profile=context.profile, **args)
    request_id = args.pop('request_id')
    event_id = str(uuid5(NAMESPACE, f'{context.channel}\0{context.profile.username}\0{request_id}'))
    entry = history.append_follow_up(history.FollowUpInput(**args), context.profile,
        event_id=event_id, provenance={'channel': context.channel, 'request_id': request_id})
    return {'saved': True, 'entry': entry, 'request_id': request_id,
            'notice': 'Seguimiento registrado en la bitácora. No se enviaron mensajes ni se modificaron pagos.'}
