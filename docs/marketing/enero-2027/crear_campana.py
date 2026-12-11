"""Plan editorial enero; idempotente, sin publicar ni aprobar automáticamente."""
import json
from pathlib import Path
from database import SessionLocal
from services.social_media import SocialCampaign,SocialPost,PostInput,validate_content,event,now

ROOT=Path(__file__).resolve().parent
CID='taiico-organico-2027-01'
NAME='Taiico · Enero 2027 · Empieza con claridad'
SOURCES={
 'reyes':'https://www.condusef.gob.mx/?idc=2366&idcat=3&p=contenido',
 'enero':'https://revista.condusef.gob.mx/presupuesto/plan-de-vida-financiero/2020/01/no-dejes-para-manana-lo-que-puedes-prever-hoy/',
 'educacion':'https://www.un.org/en/observances/education-day',
 'actualidad':'https://trends.google.com/trending?geo=MX'}
# fecha Facebook / Instagram, título, audiencia, formato, copy, producción, fuente
ITEMS=[
 (1,2,'Un propósito que sí puedes empezar hoy','Familias','Imagen',
 'No necesitas resolver todo en enero. Empieza con una pregunta: ¿qué quiero cuidar mejor este año?\nPuede ser tu familia, tu hogar o un proyecto. Escribe una prioridad y una duda que quieras aclarar. Plauto te acompañará a aprender, paso a paso.',
 'Plauto abre una libreta de 2027. Titular: «Una prioridad. Un primer paso.» Tres iconos: familia, hogar, proyecto. CTA visible: «Sigue aprendiendo con Taiico».', 'enero'),
 (5,6,'Reyes: también se regala tiempo','Familias','Imagen',
 'La ilusión de Reyes también cabe en una tarde juntos. Antes de comprar, define cuánto puedes destinar y piensa en algo que puedan disfrutar en familia.\nUn juego, una historia o una comida compartida también pueden convertirse en un recuerdo.',
 'Plauto junto a una rosca y un juego de mesa, ambiente mexicano cálido. Titular: «Los recuerdos también son un regalo». Evitar asociar compra de seguro con obligación de cuidar a los hijos.', 'reyes'),
 (8,9,'Enero: haz visibles tus compromisos','Familias','Video 25 s',
 '¿Todo parece llegar al mismo tiempo en enero? Antes de tomar decisiones, reúne tus fechas y compromisos en un solo calendario.\nIncluye los pagos que ya conoces y las dudas que necesitas consultar. Si tienes una póliza, revisa también su vigencia y condiciones de pago.',
 '0–3 s: Plauto rodeado de papeles, «¿Todo llega en enero?». 3–10 s: los papeles se ordenan en calendario. 10–18 s: fechas, compromisos, dudas. 18–25 s: «Empieza por verlo claro. Sigue a Taiico». Texto en pantalla, subtítulos si hay voz. Alternativa PNG con tres tarjetas.', 'enero'),
 (11,12,'¿Ser agente está en tus planes?','Agentes','Video 25 s',
 'Si estás explorando una nueva actividad profesional, empieza con preguntas: ¿qué preparación necesito?, ¿cómo es el trabajo diario?, ¿qué acompañamiento ofrece una promotoría?\nConocer el modelo y sus requisitos te ayuda a decidir con información. Ser agente también implica escuchar, aprender y dar seguimiento.',
 '0–3 s: «¿Nueva etapa profesional?». 3–17 s: Plauto abre tres puertas: preparación, trabajo diario, acompañamiento. 17–25 s: libreta y CTA seguir. No prometer ingresos, contratación ni oportunidades garantizadas. Alternativa PNG tres puertas.', ''),
 (14,15,'Un precio no cuenta toda la historia','Familias','Imagen · flexible',
 'Dos opciones pueden parecer iguales hasta que haces preguntas. Al revisar un seguro, pide que te expliquen qué cubre, qué excluye y qué pagos podrían corresponderte.\nLas condiciones cambian según el producto y la aseguradora. Entenderlas es parte de comparar.',
 'Plauto compara dos tarjetas sin marcas ni precios inventados. Titular: «Compara más que el precio». Tres etiquetas: coberturas, exclusiones, pagos. Espacio flexible A: revisar actualidad 11 enero; mantener esta alternativa si no hay noticia pertinente verificada.', ''),
 (17,18,'Agentes: una pregunta antes de explicar','Agentes','Imagen',
 'Antes de explicar un producto, prueba esta pregunta: «¿Qué te gustaría entender mejor?».\nEscucha sin interrumpir, explica con un ejemplo sencillo y comprueba si quedó alguna duda. Una conversación clara empieza por conocer a la persona.',
 'Plauto conversa con una persona adulta, ambas a la misma altura. Globo: «¿Qué te gustaría entender mejor?». Tres verbos: escuchar, explicar, comprobar. Sin datos de clientes reales.', ''),
 (20,21,'Tu carpeta de protección, a la mano','Familias','Video 25 s · flexible',
 'Cuando necesitas consultar tu seguro, ayuda saber dónde encontrar la información. Ubica tu póliza, su vigencia y los canales oficiales de atención de tu aseguradora.\nGuarda esos datos en un lugar seguro. Evita compartir documentos personales en comentarios públicos.',
 '0–3 s: «¿Dónde quedó tu póliza?». 3–17 s: Plauto organiza carpeta, calendario y contacto oficial. 17–25 s: «Ten tus datos a la mano. Sigue a Taiico». Documentos ficticios sin números ni datos personales. Espacio flexible B: revisar actualidad 17 enero; posible ángulo prevención de engaños solo con fuente vigente. Alternativa PNG carpeta.', ''),
 (24,24,'Aprender también es saber preguntar','Comunidad y agentes','Imagen',
 'En el Día Internacional de la Educación, celebramos algo sencillo: poder decir «no lo entiendo todavía».\nPedir otra explicación no es una molestia. Es una forma de aprender. En Taiico queremos conversar sobre protección con palabras claras.',
 'Plauto junto a una pizarra con «Preguntar también es aprender». 24 enero en ambas redes para conservar la efeméride. Sin usar un lema oficial de 2027 no confirmado.', 'educacion'),
 (27,28,'Agentes: seguimiento con permiso','Agentes','Video 25 s',
 'Dar seguimiento también es respetar el tiempo de la otra persona. Antes de volver a escribir, acuerda el canal, el momento y el motivo del contacto.\nUna frase útil: «¿Cuándo te vendría bien retomar esta duda?». Acompañar no significa insistir sin límite.',
 '0–3 s: notificaciones que se detienen, «¿Seguimiento o insistencia?». 3–18 s: Plauto elige canal, momento, motivo. 18–25 s: pregunta útil y CTA seguir. Conversación ficticia. Alternativa PNG tres acuerdos.', ''),
 (30,31,'Un aprendizaje para llevarte a febrero','Comunidad','Imagen',
 'Antes de cerrar enero, haz una pausa: ¿qué pregunta sobre protección pudiste aclarar y cuál te gustaría entender mejor?\nEste espacio crece con dudas reales. Puedes proponer un tema en comentarios, sin compartir datos de tu póliza ni información personal.',
 'Plauto guarda una tarjeta «Lo que aprendí» y abre otra «Mi siguiente pregunta». Cierre de serie, calendario enero→febrero. CTA principal seguir; comentario como invitación secundaria.', '')]
OBJECTIVE='Aumentar seguidores relevantes en México y familiaridad con Taiico antes de activar captación comercial. 10 temas y 20 publicaciones orgánicas (10 Facebook + 10 Instagram); 6 imágenes y 4 videos propuestos por red. Plauto y paleta Taiico. Sin pauta, compras ni nuevos servicios de pago. Producción pendiente y aprobación obligatoria; no son programaciones.'
POLICY={
 'cta':'Seguir a Taiico por un beneficio concreto. Sin landing comercial en esta fase ni botones falsos dentro del arte.',
 'actualidad':'Google Trends México consultado 9 diciembre 2026: búsquedas actuales sobre inflación y estafa son pistas de seguimiento, no tendencias de enero ni evidencia de tendencias en Instagram. Validar país, fecha y fuente primaria 48–72 h antes de cerrar los espacios 14/15 y 20/21. No usar tragedias, polémicas ni noticias sin verificar. Todo cambio exige revisión; no alterar piezas aprobadas automáticamente.',
 'produccion':'Plauto de public/plauto/plauto.png, azules #1D2F3E #283E63 #34587C #5996D1 y blanco. Imágenes con titular breve y contraste alto. Videos verticales 9:16, 20–30 s, una idea, gancho inicial, 4 escenas, movimiento de objetos y cierre seguir. Recursos propios, sin música comprada; no dar por gratuita una licencia sin verificarla.',
 'video_gate':'El envío actual documentado del CRM es de imágenes. Antes de aprobar videos verificar almacenamiento, vista previa y envío REEL en Metricool. Si no está habilitado, producir el PNG alternativo y revisarlo; nunca enviar un video como POST de imagen.',
 'deadlines':[{'fecha':'2026-12-18','entrega':'Artes/MP4/PNG alternativos para piezas 1–15 enero; copy y fuentes revisados.'},{'fecha':'2026-12-22','entrega':'Revisión de Alberto/Katia del primer bloque; correcciones antes del 28.'},{'fecha':'2026-12-28','entrega':'Programar únicamente primer bloque marcado Listo; guardar IDs y respuestas.'},{'fecha':'2027-01-08','entrega':'Artes del 17–31; revisar aprendizaje de primeros siete días.'},{'fecha':'2027-01-11','entrega':'Validar espacio flexible A y revisar segundo bloque.'},{'fecha':'2027-01-17','entrega':'Validar espacio flexible B antes de aprobación.'}],
 'measurement':'Línea base al 31 diciembre por red. Revisar a 3 y 7 días alcance, interacciones/alcance, guardados y compartidos; retención y visitas al perfil solo si la fuente los ofrece. Seguidores netos semanales y de cierre. No atribuir seguidores o ventas a una pieza sin datos. Comparar formatos a igual antigüedad. Referencia exploratoria: Facebook agentes 12 noviembre, alcance 64 en copia Metricool de 9 diciembre; muestra pequeña, no pronóstico. No hay evidencia todavía de que video supere imagen para Taiico.',
 'targets':'Metas de operación: 20/20 entregas aprobadas, cero duplicados, artes terminados antes de aprobación. Hipótesis de crecimiento: terminar enero con más seguidores netos en cada red que al 31 diciembre; ajustar objetivo numérico al conocer línea base, sin garantía.'}

def main():
 created=0
 with SessionLocal() as db:
  if not db.get(SocialCampaign,CID):db.add(SocialCampaign(id=CID,name=NAME,objective=OBJECTIVE,created_at=now()));db.flush()
  for n,(fb,ig,title,audience,fmt,base,brief,source) in enumerate(ITEMS,1):
   for network,day in [('facebook',fb),('instagram',ig)]:
    pid=f'{CID}-{n:02d}-{network}'
    if db.get(SocialPost,pid):continue
    cta='Sigue a Taiico para aprender sobre asesoría y desarrollo como agente.' if audience=='Agentes' else 'Sigue a Taiico para entender tu protección, paso a paso.'
    if network=='instagram':cta+=' Toca nuestro nombre y pulsa «Seguir» en el perfil.'
    copy=base+'\n\n'+cta+'\n#Taiico #Plauto '+('#AgentesDeSeguros' if audience=='Agentes' else '#EmpiezaConClaridad')
    notes=f'FORMATO PROPUESTO: {fmt}. AUDIENCIA: {audience}.\nPRODUCCIÓN PENDIENTE: {brief}\nFUENTE: {SOURCES.get(source,"Contenido editorial propio; validar antes de producir.")}\nFECHA: {day:02d}/01/2027 12:00 CDMX, horario inicial comparable con diciembre, no óptimo demostrado.\nCONTROL: copy propuesto y archivo pendiente. No marcar Listo hasta revisar ambos. {POLICY["video_gate"]}\nACTUALIDAD: {POLICY["actualidad"]}\nOBJETIVO: seguidores; sin pauta ni landing comercial. Plan de producción y medición completo en docs/marketing/enero-2027/plan.json.'
    inp=PostInput(title=title,channel=network,copy=copy,status='revision',planned_at=f'2027-01-{day:02d}T12:00:00-06:00',notes=notes)
    validate_content(db,inp)
    p=SocialPost(id=pid,campaign_id=CID,revision=1,publication_url='',updated_at=now(),**inp.model_dump());db.add(p);db.flush();event(db,p,'alberto.alfaro@taiico.com','plan editorial enero solicitado; producción y aprobación pendientes');created+=1
  db.commit()
  ps=db.query(SocialPost).filter_by(campaign_id=CID).all();assert len(ps)==20
  plan={'campaign_id':CID,'name':NAME,'objective':OBJECTIVE,'researched_at':'2026-12-09','sources':SOURCES,'policy':POLICY,'topics':[dict(index=i,facebook_day=t[0],instagram_day=t[1],title=t[2],audience=t[3],format=t[4],copy_base=t[5],production=t[6]) for i,t in enumerate(ITEMS,1)],'posts':[{'id':p.id,'copy':p.copy,'planned_at':p.planned_at,'channel':p.channel,'status':p.status} for p in ps]}
  (ROOT/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
  print(json.dumps({'created':created,'total':len(ps),'status':sorted({p.status for p in ps}),'assets_pending':sum(not p.asset_id for p in ps)}))
if __name__=='__main__':main()
