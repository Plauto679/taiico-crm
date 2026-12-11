"""Render local, sin servicios externos. Plauto propio + gráficos originales.

Videos silenciosos con todo el contenido en pantalla, para revisión editorial.
"""
import sys, math, json, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE / '.runtime/video-tools'))
import imageio_ffmpeg
OUT = Path(__file__).resolve().parent / 'videos'
OUT.mkdir(exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
W,H,FPS=720,1280,24
NAVY='#1D2F3E'; BLUE='#283E63'; LIGHT='#A8D7FA'; ORANGE='#F39816'; WHITE='#F8F7F1'
FONT='/System/Library/Fonts/Supplemental/Arial.ttf'
BOLD='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
FONTS={(s,b):ImageFont.truetype(BOLD if b else FONT,s) for s in [16,18,20,24,26,28,30,32,38,40,46,50,54,64] for b in (False,True)}
PLAUTO=Image.open(BASE/'public/plauto/plauto.png').convert('RGBA')
PLAUTO.thumbnail((235,282))
LOGO=Image.open(BASE/'public/logo.png').convert('RGBA');LOGO.thumbnail((64,64))
VIDEOS={
 3: {'name':'03-compromisos','tag':'ENERO, PASO A PASO','scenes':[
 ('¿Todo llega\nal mismo tiempo?','Empieza por verlo claro.','papers'),
 ('Reúne tus fechas','Un calendario para tus\ncompromisos conocidos.','calendar'),
 ('Revisa tu póliza','Ubica su vigencia y las\ncondiciones de pago.','document'),
 ('Anota tus dudas','Consulta lo que aún\nnecesitas aclarar.','question'),
 ('Sigue a Taiico','Entiende tu protección,\npaso a paso.','follow')]},
 4: {'name':'04-ser-agente','tag':'UNA NUEVA ETAPA','scenes':[
 ('¿Ser agente está\nen tus planes?','Empieza con tres preguntas.','doors'),
 ('¿Qué preparación\nnecesito?','Conoce los requisitos\ny la formación.','book'),
 ('¿Cómo es\nel día a día?','Escuchar, aprender\ny dar seguimiento.','conversation'),
 ('¿Qué apoyo\nofrece la promotoría?','Pregunta por su modelo\ny acompañamiento.','doors'),
 ('Sigue a Taiico','Aprende sobre asesoría\ny desarrollo como agente.','follow')]},
 7: {'name':'07-carpeta','tag':'PROTECCIÓN A LA MANO','scenes':[
 ('¿Dónde quedó\ntu póliza?','Organiza tu información.','papers'),
 ('Ubica tu póliza','Guárdala en una\ncarpeta segura.','folder'),
 ('Revisa su vigencia','Ten a la mano\nlas fechas importantes.','calendar'),
 ('Identifica el\ncontacto oficial','Usa los canales de atención\nde tu aseguradora.','phone'),
 ('Sigue a Taiico','Aprende a cuidar\ntu información.','follow')]},
 9: {'name':'09-seguimiento','tag':'CONVERSACIONES CON RESPETO','scenes':[
 ('¿Seguimiento\no insistencia?','Acompañar también\nes respetar.','notifications'),
 ('Acuerda el canal','Pregunta por dónde\nprefiere conversar.','phone'),
 ('Elige el momento','«¿Cuándo te vendría bien\nretomar esta duda?»','clock'),
 ('Aclara el motivo','Retoma lo acordado.\nEvita insistir sin permiso.','conversation'),
 ('Sigue a Taiico','Aprende sobre asesoría\ny desarrollo como agente.','follow')]}
}
DURATIONS=[3,6,6,6,4]
def ease(t):
 t=max(0,min(1,t));return 1-(1-t)**3
def text(d,xy,s,size=30,color=WHITE,bold=False):
 d.multiline_text(xy,s,font=FONTS[size,bold],fill=color,spacing=11)
def icon(d,kind,x,y,t):
 """Original vector motifs, animated inside a 330 × 290 stage."""
 x,y=int(x),int(y);a=ORANGE;ink=BLUE
 def card(cx,cy,w=180,h=195):
  d.rounded_rectangle((cx+7,cy+9,cx+w+7,cy+h+9),20,fill='#152534')
  d.rounded_rectangle((cx,cy,cx+w,cy+h),20,fill=WHITE)
 if kind in ('papers','document','question','book','folder'):
  for j in range(3):
   dx=int((1-ease(t/(.6+j*.2)))*(80-j*50)) if kind=='papers' else 0
   cy=y+30+j*13;cx=x+40+j*17+dx
   card(cx,cy,180,205)
   if j==2:
    d.rounded_rectangle((cx+23,cy+24,cx+105,cy+35),4,fill=a)
    for n in range(4):
     length=int(124*ease((t-.25-n*.18)/.6))
     if length:d.rounded_rectangle((cx+23,cy+64+n*26,cx+23+length,cy+70+n*26),3,fill='#5996D1')
    if kind=='question':text(d,(cx+122,cy+130),'?',50,ink,True)
  if kind=='folder':
   yy=y+150-int(8*math.sin(t))
   d.rounded_rectangle((x+20,yy,x+300,y+280),20,fill='#5996D1')
   d.rounded_rectangle((x+20,yy-22,x+130,yy+22),12,fill='#5996D1')
   d.line((x+145,yy+55,x+170,yy+76,x+220,yy+30),fill=WHITE,width=8)
 elif kind=='calendar':
  card(x+15,y+25,290,250)
  d.rounded_rectangle((x+15,y+25,x+305,y+80),16,fill=a)
  text(d,(x+92,y+36),'ENERO',26,ink,True)
  for row in range(3):
   for col in range(5):
    xx=x+38+col*51;yy=y+105+row*49
    d.rounded_rectangle((xx,yy,xx+32,yy+30),7,fill='#C9DFEF')
  for j in range(min(3,int(t*1.2)+1)):
   xx=x+38+(j+1)*51;yy=y+105+j*49
   d.ellipse((xx-3,yy-4,xx+36,yy+35),outline=ORANGE,width=5)
 elif kind=='doors':
  for j in range(3):
   xx=x+12+j*105;dy=int(60*(1-ease((t-j*.15)/.7)))
   d.rounded_rectangle((xx,y+45+dy,xx+85,y+260+dy),10,fill='#5996D1',outline=LIGHT,width=3)
   d.rectangle((xx+10,y+60+dy,xx+75,y+250+dy),fill=BLUE)
   d.ellipse((xx+59,y+160+dy,xx+68,y+169+dy),fill=a)
   text(d,(xx+26,y+90+dy),str(j+1),40,WHITE,True)
 elif kind in ('phone','notifications'):
  d.rounded_rectangle((x+75,y+10,x+240,y+280),26,fill=WHITE)
  d.rounded_rectangle((x+88,y+35,x+227,y+245),12,fill=BLUE)
  d.ellipse((x+150,y+256,x+167,y+273),fill='#5996D1')
  for j in range(3):
   shift=int(75*(1-ease((t-j*.3)/.6)))
   if kind=='notifications' and t>1.8:shift=-int(300*ease((t-1.8)/.8))
   xx=x+105+shift;yy=y+60+j*53
   d.rounded_rectangle((xx,yy,xx+125,yy+36),8,fill=LIGHT if j%2 else a)
   for n in range(3):d.ellipse((xx+22+n*26,yy+14,xx+28+n*26,yy+20),fill=BLUE)
 elif kind=='clock':
  cx=x+160;cy=y+145
  d.ellipse((cx-118,cy-118,cx+118,cy+118),fill=WHITE,outline=LIGHT,width=7)
  for k in range(12):
   ang=k*math.pi/6
   d.ellipse((cx+94*math.sin(ang)-4,cy-94*math.cos(ang)-4,cx+94*math.sin(ang)+4,cy-94*math.cos(ang)+4),fill=BLUE)
  ang=min(1,t/2)*math.pi*.75
  d.line((cx,cy,cx+70*math.sin(ang),cy-70*math.cos(ang)),fill=ORANGE,width=9)
  d.line((cx,cy,cx-43,cy-35),fill=BLUE,width=9)
 elif kind in ('conversation','follow'):
  for j in range(2):
   xx=x+10+j*63;yy=y+32+j*113+int(35*(1-ease((t-j*.2)/.6)))
   color=WHITE if j==0 else LIGHT
   d.rounded_rectangle((xx,yy,xx+238,yy+88),22,fill=color)
   d.polygon([(xx+30,yy+75),(xx+30,yy+112),(xx+65,yy+75)],fill=color)
   if kind=='follow':text(d,(xx+25,yy+25),'APRENDE' if j==0 else 'CON PLAUTO',24,BLUE,True)
   else:
    for n in range(3):d.ellipse((xx+60+n*44,yy+36,xx+74+n*44,yy+50),fill=BLUE)
def frame(v,scene,t,absolute):
 im=Image.new('RGB',(W,H),NAVY);d=ImageDraw.Draw(im)
 # Slowly moving broad shapes keep depth without distracting from reading.
 d.ellipse((330+int(18*math.sin(absolute*.25)),620,990,1280),fill=BLUE)
 for j in range(5):
  xx=40+j*150;yy=710+(j%2)*90+int(12*math.sin(absolute*.5+j))
  d.line((xx,yy,xx+90,yy+220),fill='#29485F',width=2)
 im.paste(LOGO,(48,90),LOGO);text(d,(130,97),'TAIICO',30,WHITE,True);text(d,(132,136),'LIFE ADVISORS',16,LIGHT)
 text(d,(48,214),v['tag'],18,LIGHT,True)
 title,body,kind=v['scenes'][scene]
 off=int(38*(1-ease(t/.55)))
 # Long title in scene 3 uses 46 rather than 50 to stay inside safe margins.
 size=46 if max(map(len,title.split('\n')))>21 else 50
 text(d,(46,272+off),title,size,WHITE,True)
 d.rounded_rectangle((48,421,122,427),3,fill=ORANGE)
 text(d,(48,465),body,30,LIGHT)
 icon(d,kind,36,660,t)
 p=PLAUTO.rotate(2.5*math.sin(absolute*1.6),resample=Image.Resampling.BICUBIC,expand=True)
 yy=744+int(9*math.sin(absolute*2))
 d.ellipse((400,1030,646,1053),fill='#152534')
 im.paste(p,(400,yy),p)
 # A small orbiting spark provides a visual accent around Plauto.
 sx=535+int(108*math.cos(absolute*.8));sy=720+int(26*math.sin(absolute*.8))
 d.line((sx-6,sy,sx+6,sy),fill=ORANGE,width=3);d.line((sx,sy-6,sx,sy+6),fill=ORANGE,width=3)
 footer='No compartas documentos personales.' if v['name']=='07-carpeta' else 'Claridad para dar el siguiente paso.'
 text(d,(48,1080),footer,20,LIGHT)
 text(d,(48,1120),'PLAUTO  /  ENERO 2027',16,WHITE,True)
 for k in range(5):
  xx=48+k*124;d.rounded_rectangle((xx,1170,xx+108,1175),2,fill='#34587C')
  if k<=scene:
   width=108 if k<scene else max(1,int(108*t/DURATIONS[scene]))
   d.rounded_rectangle((xx,1170,xx+width,1175),2,fill=ORANGE)
 return im
def main():
 manifest=[]
 for idx,v in VIDEOS.items():
  out=OUT/(v['name']+'.mp4')
  proc=subprocess.Popen([FF,'-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
  elapsed=0;shots=[]
  for i,dur in enumerate(DURATIONS):
   for n in range(dur*FPS):proc.stdin.write(frame(v,i,n/FPS,elapsed+n/FPS).tobytes())
   shot=frame(v,i,min(2,dur-.1),elapsed+2);shot.save(OUT/f'{v["name"]}-scene-{i}.jpg');shots.append(shot)
   elapsed+=dur
  proc.stdin.close();assert proc.wait()==0
  shots[0].save(OUT/(v['name']+'-poster.png'))
  board=Image.new('RGB',(5*216,384))
  for i,shot in enumerate(shots):board.paste(shot.resize((216,384)),(i*216,0))
  board.save(OUT/(v['name']+'-storyboard.jpg'))
  manifest.append({'topic':idx,'file':out.name,'duration':sum(DURATIONS),'width':W,'height':H,'fps':FPS,'audio':'Sin audio; todo el contenido está en pantalla.','scenes':v['scenes'],'cost':'Render local, sin API ni servicio de pago.'})
  print(out.name,flush=True)
 (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
