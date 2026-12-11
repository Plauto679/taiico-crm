"""Importa solo las ocho piezas de video, conserva originales y deja revisión."""
import json,uuid,hashlib,shutil
from pathlib import Path
from database import SessionLocal
from services.social_media import SocialPost,SocialCampaign,SocialDelivery,SocialAsset,ASSETS,change,now
ROOT=Path(__file__).resolve().parent
VOICE=ROOT/'videos-con-voz';CID='taiico-organico-2027-01'
def main():
 videos=json.loads((VOICE/'manifest.json').read_text())
 before={p['id']:p for p in json.loads((VOICE/'crm-antes.json').read_text())}
 assets=json.loads((ROOT/'materiales-crm.json').read_text())
 updated=[]
 with SessionLocal() as db:
  for pid,old in before.items():
   p=db.get(SocialPost,pid)
   assert p.status=='revision' and not db.get(SocialDelivery,pid),pid
   assert p.copy==old['copy'] and p.planned_at==old['planned_at'],pid
   assert p.revision==old['revision'] and p.asset_id==old['asset_id'],pid
  for v in videos:
   src=VOICE/v['file'];sha=hashlib.sha256(src.read_bytes()).hexdigest()
   aid=str(uuid.uuid5(uuid.NAMESPACE_URL,CID+'/'+sha))
   if not db.get(SocialAsset,aid):
    shutil.copy2(src,ASSETS/(aid+'.mp4'))
    shutil.copy2(src.with_name(src.stem+'-poster.png'),ASSETS/(aid+'.png'))
    db.add(SocialAsset(id=aid,filename='Taiico-enero-'+src.name,created_at=now()));db.flush()
   for net in ('facebook','instagram'):
    pid=f'{CID}-{v["topic"]:02d}-{net}';p=db.get(SocialPost,pid)
    notes=p.notes.replace('Video MP4 vertical 720×1280, 25 segundos, 24 fps. Animación local, sin audio; mensaje completo en pantalla.',f'Video MP4 vertical 720×1280, {v["duration"]:.1f} segundos, 24 fps. Voz Paulina (es_MX) local, igual al piloto; texto en pantalla y escenas ajustadas a la narración.')
    notes=notes.replace('ARCHIVO: videos/'+src.name.replace('-voz-v2',''),'ARCHIVO: videos-con-voz/'+src.name)
    notes+='\nVERSIÓN CON VOZ: solicitada por Alberto; render y síntesis locales, sin API de pago ni nuevas suscripciones. Versión anterior conservada. Revisar narración y material antes de aprobar.'
    assert len(notes)<=5000
    change(db,p,before[pid]['revision'],{'asset_id':aid,'notes':notes,'status':'revision'},'alberto.alfaro@taiico.com','Voz Paulina añadida por solicitud del usuario; nueva versión en revisión, sin envío',editable=True)
    m=next(x for x in assets if x['post_id']==pid)
    m.update(asset_id=aid,filename='videos-con-voz/'+src.name,sha256=sha,revision=p.revision,duration=v['duration'],audio=v['voice'],status=p.status)
    updated.append(dict(m))
  c=db.get(SocialCampaign,CID)
  c.objective=c.objective.replace('cuatro videos de 25 s','cuatro videos narrados').replace('Videos sin audio, con texto en pantalla.','Videos con voz Paulina local, texto en pantalla y tiempos ajustados a la narración.')
  db.commit()
  objective=c.objective
 (ROOT/'materiales-crm.json').write_text(json.dumps(assets,ensure_ascii=False,indent=2))
 (VOICE/'carga-crm.json').write_text(json.dumps(updated,ensure_ascii=False,indent=2))
 p=ROOT/'plan.json';plan=json.loads(p.read_text());plan['objective']=objective
 plan['production_status'].update(date=now(),video_audio='Voz Paulina local (es_MX), sin música; escenas sincronizadas.')
 for m in updated:
  post=next(x for x in plan['posts'] if x['id']==m['post_id']);post.update(asset_id=m['asset_id'],revision=m['revision'],status='revision')
 p.write_text(json.dumps(plan,ensure_ascii=False,indent=2))
 print(json.dumps({'updated':len(updated),'videos':len(videos),'status':'revision','published':False}))
if __name__=='__main__':main()
