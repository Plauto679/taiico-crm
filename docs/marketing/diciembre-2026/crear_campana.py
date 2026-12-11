"""Crea borradores idempotentes; no publica ni programa en Metricool."""
import json
from pathlib import Path
from database import SessionLocal
from services.social_media import SocialCampaign,SocialPost,PostInput,validate_content,event,now
CID='taiico-organico-2026-12'
sources={
 'fiestas':'https://www.gob.mx/inpi/articulos/fiestas-de-invierno-en-las-comunidades-indigenas-la-celebracion-de-la-virgen-de-guadalupe',
 'posadas':'https://www.gob.mx/conanp/es/articulos/las-posadas-tradicion-navidena?idiom=es',
 'inclusion':'https://www.un.org/en/observances/day-of-persons-with-disabilities/',
 'aguinaldo':'https://www.gob.mx/profeco/prensa/profeco-emite-algunos-consejos-para-administrar-el-aguinaldo',
 'tendencias':'https://trends.google.com/trending?geo=MX'}
# día, tema, formato, audiencia, copy base, guía visual, fuente, flexible
items=[
(1,'Tres preguntas para empezar diciembre','Video','Clientes',
 'Antes de elegir un seguro, empieza con tres preguntas: ¿qué quiero proteger?, ¿qué cubre y qué no?, ¿cuánto tendría que pagar?\nPlauto te acompaña a entenderlo paso a paso. Las condiciones dependen de cada póliza.',
 'Adaptar piloto local de 31 s. Escenas: gancho / familia-salud-patrimonio / coberturas y exclusiones / prima y, cuando apliquen, deducible y coaseguro / seguir. Plauto original, azul Taiico, texto grande y voz provisional por revisar.', '',''),
(3,'Una buena conversación también es accesible','Carrusel','Comunidad y agentes',
 'Entender también es poder preguntar. En el Día Internacional de las Personas con Discapacidad, recordamos que una buena conversación empieza por escuchar cómo prefiere comunicarse cada persona.\nLenguaje claro, tiempo para preguntar y formatos accesibles: pequeñas acciones que hacen espacio para más personas.',
 '5 láminas: entender sin barreras / preguntar preferencias / explicar sin tecnicismos / subtitular y ofrecer texto / escuchar. Evitar estereotipos, lástima o promesas de cobertura. Plauto como acompañante.',sources['inclusion'],''),
(8,'Diciembre sin compras en automático','Video','Clientes',
 'Diciembre trae regalos, reuniones y muchos mensajes de compra. Antes de decir que sí a todo, haz una pausa: ¿lo necesito?, ¿lo había contemplado?, ¿qué compromisos vienen después?\nPlauto te invita a celebrar con intención.',
 '25 s: Plauto frente a regalos / tres preguntas en tarjetas / calendario de enero / seguir. Espacio flexible 1: sustituir el enfoque solo si hay tendencia mexicana pertinente y verificada; esta versión estacional es la alternativa.',sources['aguinaldo'],'Validar actualidad 48–72 h antes; no es una tendencia confirmada.'),
(12,'Diciembre nos reúne: planea tus traslados','Carrusel','Clientes',
 'En estas fechas, muchas personas en México se reúnen con sus seres queridos o participan en tradiciones. Si vas a trasladarte, planea con tiempo tu ruta, tus pausas y los contactos que necesitas tener a la mano.\nSi cuentas con seguro de auto, revisa su vigencia y cómo solicitar asistencia. Los servicios dependen de tu póliza.',
 '5 láminas: llegar con calma / ruta / pausas / contactos y vigencia / seguir. Referencia contextual al 12 de diciembre, respetuosa e inclusiva; no usar símbolos religiosos como argumento de venta.',sources['fiestas'],''),
(16,'Posadas: lo mejor es compartir','Video','Comunidad',
 'Empiezan las posadas. Entre ponche, luces y encuentros, también hay espacio para cuidarnos: acordar cómo volver a casa y estar atentos a quienes nos acompañan.\n¿Cuál es tu tradición favorita de estas fechas?',
 '20–25 s: Plauto con taza de ponche / papel picado azul y blanco / amigos acordando regreso / seguir. Movimiento de objetos y cambios de plano; tono cálido, sin dramatizar riesgos.',sources['posadas'],''),
(19,'Agentes: un mensaje que sí acompaña','Carrusel','Agentes y aspirantes',
 'Un buen seguimiento no siempre empieza con una oferta. A veces empieza con una pregunta: «¿Hay algo que no haya quedado claro?».\nEscucha la respuesta, respeta los tiempos y acuerda el siguiente paso. Acompañar también es saber cuándo dar espacio.',
 '5 láminas: acompañar / preguntar / escuchar / acordar / seguir. Espacio flexible 2: actualidad relevante para agentes, con fuente y fecha verificadas; alternativa vigente si no hay tema adecuado.',sources['tendencias'],'Revisar tendencia 48–72 h antes. No publicar noticias no verificadas.'),
(24,'Lo más valioso de estas fiestas','Imagen','Comunidad',
 'Entre tantos planes y regalos, hoy queremos celebrar el tiempo compartido.\nDe parte de Taiico y Plauto, deseamos que estas fiestas te encuentren acompañado, a tu manera y con quienes quieres. Gracias por ser parte de esta comunidad.',
 'Ilustración cálida: Plauto junto a una mesa con lugares diversos, luces discretas; azul corporativo, blanco y acentos del personaje. Mensaje: «Lo más valioso es compartir». Navidad sin presión comercial.',sources['fiestas'],''),
(28,'Inocentes: no te quedes con el titular','Video','Clientes',
 'Hoy es Día de los Santos Inocentes. Con tus seguros, mejor preguntar que quedarte con una frase llamativa.\nSi lees «cubre todo», pide que te expliquen coberturas, límites y exclusiones. Entender las condiciones es parte de decidir.',
 '25 s: titular «¿Cubre todo?» con interrogación visible / Plauto despliega cobertura, límite y exclusión / seguir. No simular noticia falsa ni siniestro. Humor suave sobre leer el titular.',sources['fiestas'],''),
(30,'Tres aprendizajes que te llevas como agente','Carrusel','Agentes y aspirantes',
 'Antes de cerrar el año, anota tres cosas: una pregunta que aprendiste a escuchar, una explicación que hiciste más clara y un hábito que quieres mejorar.\nCrecer como agente también se construye con estas pequeñas revisiones.',
 '5 láminas: libreta de cierre / escuchar / explicar / mejorar / seguir. Plauto con libreta, ejemplos concretos y espacio visual para que el lector se identifique. Sin promesas de ingresos ni leads.', '', ''),
(31,'Tu vida cambia: empieza por una pregunta','Video','Clientes y comunidad',
 'Antes de escribir tus propósitos, hazte una pregunta: ¿qué es lo más importante que quiero cuidar en 2027?\nPuede ser tu familia, tu salud, tu hogar o un proyecto. Que el nuevo año nos encuentre con más preguntas claras y decisiones informadas.\n¡Feliz Año Nuevo de parte de Taiico y Plauto!',
 '25–30 s: calendario 2026→2027 / familia, hogar, proyecto / Plauto saluda / seguir. Cierre optimista y sobrio, texto legible, sin destellos rápidos.',sources['fiestas'],'')]
objective='Crecer en seguidores relevantes en México con contenido orgánico, útil y cercano. Plauto y kit Taiico. 10 temas × Facebook e Instagram = 20 publicaciones máximas; 5 videos, 4 carruseles y 1 imagen por red. Fechas propuestas en hora CDMX. Efemérides verificadas y dos espacios flexibles de actualidad; no confundir estacionalidad con tendencia. CTA principal: seguir a Taiico. Sin pauta, compras ni nuevos servicios de pago. Producción y revisión pendientes; no son programaciones.'
created=0
with SessionLocal() as db:
 if not db.get(SocialCampaign,CID):
  db.add(SocialCampaign(id=CID,name='Taiico · Diciembre 2026 · Celebra, cuida y conecta',objective=objective,created_at=now()));db.flush()
 for day,title,fmt,audience,base,brief,source,flex in items:
  for network in ('facebook','instagram'):
   pid=f'{CID}-{day:02d}-{network}'
   if db.get(SocialPost,pid): continue
   cta='Sigue a Taiico para conocer ideas sobre asesoría y desarrollo como agente.' if audience=='Agentes y aspirantes' else 'Sigue a Taiico para entender tu protección, paso a paso.'
   if day==24: cta='Acompáñanos también el próximo año: sigue a Taiico.'
   if network=='instagram':cta+=' Toca nuestro nombre y pulsa «Seguir» en el perfil.'
   copy=base+'\n\n'+cta+'\n#Taiico #Plauto '+('#AgentesDeSeguros' if audience=='Agentes y aspirantes' else '#DiciembreConTaiico')
   notes=f'FORMATO PROPUESTO: {fmt}. AUDIENCIA: {audience}. OBJETIVO: seguidores.\nPRODUCCIÓN PENDIENTE: {brief}\nFUENTE: {source or "Contenido educativo propio; validar guion antes de producir."}\nACTUALIDAD: {flex or "Efeméride/tema estacional; no presentado como trending topic."}\nFECHA PROPUESTA: {day:02d}/12/2026 12:00 America/Mexico_City = 19:00 Europe/Madrid. Ajustar con resultados, no asumir mejor horario.\nCONTROL: estado revisión, sin arte final ni entrega; no marcar Listo hasta revisar copy y archivo exportado. Video requiere soporte de formato Reel y métricas correspondiente antes de enviar. Subtítulos, contraste y zona segura. No comprar música ni servicios.\nMEDICIÓN: comparar a 3 y 7 días alcance, interacciones, compartidos, guardados y visitas al perfil/retención si están disponibles; seguidores netos por red, sin atribución causal inventada.\nBLOG FUTURO: ampliar este tema con fuentes; no anunciar artículo aún inexistente.'
   inp=PostInput(title=title,channel=network,copy=copy,status='revision',planned_at=f'2026-12-{day:02d}T12:00:00-06:00',notes=notes)
   validate_content(db,inp)
   p=SocialPost(id=pid,campaign_id=CID,revision=1,publication_url='',updated_at=now(),**inp.model_dump());db.add(p);db.flush();event(db,p,'alberto.alfaro@taiico.com','borrador editorial diciembre creado; producción y aprobación pendientes');created+=1
 db.commit()
 posts=db.query(SocialPost).filter_by(campaign_id=CID).all()
 print(json.dumps({'created':created,'total':len(posts),'states':sorted(set(p.status for p in posts))}))
Path('docs/marketing/diciembre-2026/plan.json').write_text(json.dumps({'campaign_id':CID,'objective':objective,'sources':sources,'topics':[dict(day=i[0],title=i[1],format=i[2],audience=i[3],brief=i[5],flexible=i[7]) for i in items]},ensure_ascii=False,indent=2))
