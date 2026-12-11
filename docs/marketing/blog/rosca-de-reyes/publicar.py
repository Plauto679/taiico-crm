"""Entrada nativa WordPress; guarda IDs antes de continuar, sin reintentos ciegos."""
import json,tomllib,sys
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parent
SLUG='origen-rosca-de-reyes-tradicion-mexico'
cfg=tomllib.loads((Path.home()/'.codex/config.toml').read_text())['mcp_servers']['tu-agente-del-futuro-elementor']
assert cfg['url'].startswith('https://taiico.com/')
s=requests.Session();s.headers.update(cfg['http_headers']);s.headers['User-Agent']='Mozilla/5.0'
API='https://taiico.com/wp-json/wp/v2/'
STATE=ROOT/'wordpress.json';state=json.loads(STATE.read_text()) if STATE.exists() else {'media':{}}
def save():STATE.write_text(json.dumps(state,ensure_ascii=False,indent=2))
def request(method,path,**kwargs):
 r=s.request(method,API+path,timeout=90,**kwargs);r.raise_for_status();return r.json()
def main():
 if len(sys.argv)>1 and sys.argv[1]=='publish':
  p=request('GET',f'posts/{state["post_id"]}?context=edit')
  assert p['slug']==SLUG and p['status'] in ('draft','publish')
  p=request('POST',f'posts/{p["id"]}',json={'status':'publish'})
  state.update(status=p['status'],url=p['link']);save();print(json.dumps(state));return
 if not state.get('post_id'):
  matches=request('GET',f'posts?slug={SLUG}&status=any')
  assert not matches,'Ya existe esta entrada: reconciliar antes de crear.'
 for key,filename,alt in [('hero','portada.png','Ilustración de una rosca de Reyes mexicana con frutas de colores, azúcar y chocolate caliente'),('family','plauto-reyes.png','Plauto comparte la rosca de Reyes con una familia alrededor de la mesa')]:
  if key not in state['media']:
   with (ROOT/filename).open('rb') as f:
    m=request('POST','media',files={'file':('taiico-rosca-reyes-'+key+'.png',f,'image/png')})
   state['media'][key]={'id':m['id'],'url':m['source_url']};save()
   request('POST',f'media/{m["id"]}',json={'alt_text':alt,'title':'Rosca de Reyes · '+('Origen y tradición' if key=='hero' else 'Compartir con Plauto'),'caption':'Ilustración original de Taiico creada con apoyo de IA.'})
 content=(ROOT/'articulo.html').read_text().replace('{{FAMILY_URL}}',state['media']['family']['url'])
 payload={'title':'Origen de la rosca de Reyes: una tradición para compartir','slug':SLUG,'status':'draft','content':content,'excerpt':'Descubre de dónde viene la rosca de Reyes, qué significan sus adornos y por qué en México nos reúne cada 6 de enero. Una historia para compartir con Plauto.','featured_media':state['media']['hero']['id'],'categories':[1],'comment_status':'closed','ping_status':'closed'}
 (ROOT/'wordpress-payload.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2))
 if not state.get('post_id'):
  p=request('POST','posts',json=payload);state.update(post_id=p['id'],status=p['status'],url=p['link']);save()
 else:raise RuntimeError('Borrador ya creado; no sobrescribir sin revisar cambios.')
 print(json.dumps(state))
if __name__=='__main__':main()
