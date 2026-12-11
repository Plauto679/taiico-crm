"""Carga enero en revisión con control de revisión; nunca publica ni aprueba."""
import json, uuid, shutil, hashlib
from pathlib import Path
from PIL import Image
from database import SessionLocal
from services.social_media import SocialPost,SocialCampaign,SocialAsset,SocialDelivery,PostInput,validate_content,change,now,ASSETS,serialize
ROOT=Path(__file__).resolve().parent
CID='taiico-organico-2027-01'
FILES={1:'artes/01-primer-paso.png',2:'artes/02-reyes.png',3:'videos/03-compromisos.mp4',4:'videos/04-ser-agente.mp4',5:'artes/05-compara.png',6:'artes/06-escuchar.png',7:'videos/07-carpeta.mp4',8:'artes/08-educacion.png',9:'videos/09-seguimiento.mp4',10:'artes/10-aprendizaje.png'}
def main():
 if (ROOT/'videos-con-voz/carga-crm.json').exists():raise RuntimeError('Importación histórica bloqueada: enero ya tiene versiones narradas; consultar videos-con-voz/carga-crm.json')
 plan=json.loads((ROOT/'plan.json').read_text())
 with SessionLocal() as db:
  posts=db.query(SocialPost).filter_by(campaign_id=CID).all();assert len(posts)==20
  for p in posts:assert p.status=='revision' and not db.get(SocialDelivery,p.id),p.id
  for filename in FILES.values():
   path=ROOT/filename;assert path.is_file() and path.stat().st_size>1000
   if path.suffix=='.png':
    with Image.open(path) as im:im.verify()
   else:
    assert path.read_bytes()[4:8]==b'ftyp'
    with Image.open(path.with_name(path.stem+'-poster.png')) as im:im.verify()
  backup=ROOT/'antes-de-materiales.json'
  if not backup.exists():backup.write_text(json.dumps([serialize(p) for p in posts],ensure_ascii=False,indent=2))
  manifest=[]
  for index,filename in FILES.items():
   path=ROOT/filename;sha=hashlib.sha256(path.read_bytes()).hexdigest()
   aid=str(uuid.uuid5(uuid.NAMESPACE_URL,CID+'/'+sha));video=path.suffix=='.mp4'
   ASSETS.mkdir(parents=True,exist_ok=True)
   if not db.get(SocialAsset,aid):
    shutil.copy2(path,ASSETS/(aid+path.suffix))
    if video:shutil.copy2(path.with_name(path.stem+'-poster.png'),ASSETS/(aid+'.png'))
    db.add(SocialAsset(id=aid,filename='Taiico-enero-'+path.name,created_at=now()));db.flush()
   for net in ('facebook','instagram'):
    p=db.get(SocialPost,f'{CID}-{index:02d}-{net}')
    if p.asset_id!=aid:
     fmt='Video MP4 vertical 720×1280, 25 segundos, 24 fps. Animación local, sin audio; mensaje completo en pantalla.' if video else 'Imagen PNG vertical 4:5. Ilustración con Plauto generada con image_gen integrado.'
     notes=f'MATERIAL PRODUCIDO PARA REVISIÓN: {fmt}\nARCHIVO: {filename}\nCONTROL: revisar copy y material antes de marcar Listo. No aprobado ni enviado a redes. Sin servicios nuevos de pago, APIs facturadas ni música de terceros.\n'
     if video:notes+='ENVÍO: este asset es MP4, la imagen PNG del mismo ID es únicamente su portada. Al aprobar, verificar soporte de REEL y medio MP4 en Metricool; nunca publicar la portada como sustituto.\n'
     if index in (5,7):notes+='ACTUALIDAD: se produjo la alternativa educativa del plan. Cualquier adaptación a noticias requiere fuente verificada y nueva revisión.\n'
     notes+='DIRECCIÓN ORIGINAL: '+plan['topics'][index-1]['production']+'\nPlan y fuentes: docs/marketing/enero-2027/plan.json. Fechas y copy conservados.'
     inp=PostInput(title=p.title,channel=p.channel,copy=p.copy,status='revision',planned_at=p.planned_at,landing_url=p.landing_url,notes=notes,asset_id=aid)
     validate_content(db,inp)
     change(db,p,p.revision,inp.model_dump(),'alberto.alfaro@taiico.com','Material de enero producido y cargado para revisión; sin aprobación ni envío',editable=True)
    manifest.append({'post_id':p.id,'asset_id':aid,'asset_type':'video' if video else 'image','filename':filename,'sha256':sha,'revision':p.revision,'planned_at':p.planned_at,'status':p.status})
  c=db.get(SocialCampaign,CID)
  c.objective='Crecer en seguidores relevantes en México. 20 publicaciones de enero de 2027: 10 Facebook + 10 Instagram, a las 12:00 CDMX. Seis imágenes y cuatro videos de 25 s con Plauto, compartidos entre ambas redes. Materiales y copys cargados en revisión; sin aprobar ni programar. Videos sin audio, con texto en pantalla. Sin pauta, compras ni servicios nuevos de pago. CTA seguir a Taiico; captación comercial en una etapa posterior.'
  db.commit()
  assert db.query(SocialDelivery).filter(SocialDelivery.post_id.in_([p.id for p in posts])).count()==0
  (ROOT/'materiales-crm.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
  plan['production_status']={'date':now(),'images':6,'videos':4,'posts':20,'status':'revision','published':False,'video_audio':'Sin audio; textos en pantalla.'}
  for p in posts:
   item=next(x for x in plan['posts'] if x['id']==p.id);item.update(asset_id=p.asset_id,status=p.status,revision=p.revision)
  plan['objective']=c.objective
  plan['policy']['video_gate']='El CRM reproduce los MP4 y su portada para revisión. La entrega REEL en Metricool debe validarse antes de enviar una pieza aprobada; no sustituir el MP4 por la portada.'
  (ROOT/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
  print(json.dumps({'posts':len(manifest),'images':6,'videos':4,'status':'revision','deliveries':0}))
if __name__=='__main__':main()
