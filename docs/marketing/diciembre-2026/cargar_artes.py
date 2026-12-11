"""Carga los diez artes revisados y redistribuye veinte piezas, sin publicar."""
import json
import shutil
import uuid
from pathlib import Path
from PIL import Image
from database import SessionLocal
from services.social_media import SocialPost, SocialAsset, SocialDelivery, SocialCampaign, PostInput, validate_content, change, now, ASSETS, serialize

ROOT = Path(__file__).resolve().parent
CID = 'taiico-organico-2026-12'
# Tema original, archivo, día Facebook, día Instagram.
SCHEDULE = [(1,'01-tres-preguntas.png',6,7),(3,'02-escuchar.png',10,11),
 (8,'03-compras.png',8,9),(12,'04-traslados.png',12,13),
 (16,'05-posadas.png',16,17),(19,'06-agentes.png',19,20),
 (24,'07-fiestas.png',24,25),(28,'08-condiciones.png',26,28),
 (30,'09-aprendizajes.png',27,29),(31,'10-nuevo-ano.png',30,31)]

def main():
 with SessionLocal() as db:
  posts=db.query(SocialPost).filter_by(campaign_id=CID).all()
  assert len(posts)==20
  for p in posts:
   assert p.status=='revision' and db.get(SocialDelivery,p.id) is None, p.id
  for _,filename,_,_ in SCHEDULE:
   with Image.open(ROOT/'artes'/filename) as im:
    im.verify()
   assert (ROOT/'artes'/filename).stat().st_size<10*1024*1024
  backup=ROOT/'antes-de-cargar-artes.json'
  if not backup.exists():backup.write_text(json.dumps([serialize(p) for p in posts],ensure_ascii=False,indent=2))
  manifest=[]
  for original_day,filename,fb,ig in SCHEDULE:
   aid=str(uuid.uuid5(uuid.NAMESPACE_URL,CID+'/artes-v1/'+filename))
   ASSETS.mkdir(exist_ok=True,parents=True)
   if not db.get(SocialAsset,aid):
    shutil.copy2(ROOT/'artes'/filename,ASSETS/f'{aid}.png')
    db.add(SocialAsset(id=aid,filename='Taiico-diciembre-'+filename,created_at=now()));db.flush()
   for channel,day in [('facebook',fb),('instagram',ig)]:
    p=db.get(SocialPost,f'{CID}-{original_day:02d}-{channel}')
    copy=p.copy
    if original_day==3:
     copy=copy.replace('En el Día Internacional de las Personas con Discapacidad, recordamos que una buena conversación empieza por escuchar cómo prefiere comunicarse cada persona.','Una buena conversación empieza por escuchar cómo prefiere comunicarse cada persona.')
    if original_day==16 and day!=16:copy=copy.replace('Empiezan las posadas.','Estamos en temporada de posadas.')
    if original_day==28 and day!=28:copy=copy.replace('Hoy es Día de los Santos Inocentes. ','')
    planned=f'2026-12-{day:02d}T12:00:00-06:00'
    notes=(f'FORMATO FINAL: imagen única PNG. Arte: {filename}. Personaje: Plauto. Objetivo: seguidores.\n'
      f'FECHA PROPUESTA: {day:02d}/12/2026, 12:00 America/Mexico_City (UTC-06:00).\n'
      'Actualización solicitada el 6 de diciembre: se sustituye la propuesta de video/carrusel por un arte estático completo para revisión. '
      'Copy ajustado únicamente donde la nueva fecha lo requiere. Veinte publicaciones en veinte días distintos entre el 6 y el 31; diez temas adaptados a ambas redes.\n'
      'CONTROL: imagen y copy pendientes de aprobación del usuario. Estado revisión; no hay envío ni programación en Metricool. '
      'El calendario expresa fechas previstas, no confirma publicación. Sin pauta ni compras.\n'
      'ACTUALIDAD: contenido educativo y estacional, sin afirmar tendencias no verificadas.\n'
      'MEDICIÓN: alcance e interacciones por pieza y seguidores por red; no atribuir ventas ni crecimiento sin evidencia.')
    inp=PostInput(title=p.title,channel=channel,copy=copy,status='revision',planned_at=planned,landing_url=p.landing_url,notes=notes,asset_id=aid)
    validate_content(db,inp)
    change(db,p,p.revision,inp.model_dump(),'alberto.alfaro@taiico.com','Artes de diciembre cargados y fecha redistribuida por solicitud del usuario; pendiente de aprobación',editable=True)
    manifest.append({'id':p.id,'title':p.title,'channel':channel,'planned_at':planned,'asset_id':aid,'file':filename,'revision':p.revision})
  campaign=db.get(SocialCampaign,CID)
  campaign.objective='Crecer en seguidores relevantes en México. 20 publicaciones orgánicas en 20 días distintos del 6 al 31 de diciembre de 2026, 12:00 CDMX. Diez artes estáticos con Plauto, compartidos entre Facebook e Instagram. Sin pauta ni compras. Artes y copys cargados, pendientes de aprobación del usuario; no programados en Metricool.'
  db.commit()
  assert len(set(x['planned_at'] for x in manifest))==20
  (ROOT/'calendario-con-artes.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
  print(json.dumps({'updated':len(manifest),'images':10,'days':20,'status':'revision'},ensure_ascii=False))

if __name__=='__main__':main()
