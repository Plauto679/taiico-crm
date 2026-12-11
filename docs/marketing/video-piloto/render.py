from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import subprocess,sys,math,json
sys.path.insert(0,'.runtime/video-tools')
import imageio_ffmpeg
ROOT=Path('docs/marketing/video-piloto'); FF=imageio_ffmpeg.get_ffmpeg_exe()
W,H=720,1280; FPS=24
font='/System/Library/Fonts/Supplemental/Arial.ttf'; bold='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
scenes=[
 ('ANTES DE ELEGIR','Un seguro.\nTres preguntas.', 'Empieza por entender\nlo que necesitas.', 'Antes de elegir un seguro, hazte tres preguntas.'),
 ('PREGUNTA 01','¿Qué quiero\nproteger?', 'Tu familia. Tu salud.\nTu patrimonio.', 'Primera: ¿qué quiero proteger? Piensa en tu familia, tu salud o tu patrimonio.'),
 ('PREGUNTA 02','¿Qué cubre\ny qué no?', 'Límites · exclusiones\nPeriodos de espera', 'Segunda: ¿qué cubre y qué no? Revisa límites, exclusiones y periodos de espera.'),
 ('PREGUNTA 03','¿Cuánto tendría\nque pagar?', 'Prima y, cuando apliquen,\ndeducible y coaseguro.', 'Tercera: ¿cuánto tendría que pagar? Pregunta por la prima y, cuando apliquen, el deducible y el coaseguro.'),
 ('CON PLAUTO','Entiende tus seguros,\npaso a paso.', 'Sigue a Taiico', 'Soy Plauto. Sigue a Taiico para entender tus seguros, paso a paso.')]
plauto=Image.open('public/plauto/plauto.png').convert('RGBA');plauto.thumbnail((300,350))
logo=Image.open('public/logo.png').convert('RGBA');logo.thumbnail((76,76))
def txt(d,xy,s,size,color='#FFFFFF',heavy=False):
 d.multiline_text(xy,s,font=ImageFont.truetype(bold if heavy else font,size),fill=color,spacing=12)
def frame(i,t,dur):
 im=Image.new('RGB',(W,H),'#1D2F3E');d=ImageDraw.Draw(im)
 # Quiet flat illustration with luminous line accents.
 for j in range(7):
  x=40+j*110; y=760-(j%3)*38
  d.rounded_rectangle((x,y,x+80,1010),radius=10,fill='#283E63')
  for yy in range(y+22,980,32):
   d.line((x+18,yy,x+59,yy),fill='#34587C',width=3)
 d.ellipse((270,650,770,1150),fill='#34587C')
 for r in (180,215,250):
  d.arc((440-r,900-r,440+r,900+r),190+t*8,300+t*8,fill='#5996D1',width=2)
 im.paste(logo,(54,73),logo)
 txt(d,(148,83),'TAIICO',29,heavy=True);txt(d,(148,120),'LIFE ADVISORS',13,'#A6C6E5')
 label,title,body,_=scenes[i]
 offset=int(24*(1-min(1,t/.6))**3)
 txt(d,(54,226+offset),label,19,'#8CC4F3',True)
 txt(d,(50,285+offset),title,51,heavy=True)
 d.rounded_rectangle((54,453,114,459),radius=3,fill='#5996D1')
 txt(d,(54,493),body,30,'#DEEBF7',i==4)
 # Plauto stays recognizable; a gentle floating movement.
 y=698+int(7*math.sin(t*2))
 d.ellipse((292,1045,603,1070),fill='#283E63')
 im.paste(plauto,(294,y),plauto)
 # Visual motif changes with each question.
 x,cy=160,835
 d.ellipse((x-65,cy-65,x+65,cy+65),fill='#1D2F3E',outline='#5996D1',width=3)
 if i==1:
  d.line([(x-35,cy),(x,cy-30),(x+35,cy),(x+35,cy+37),(x-35,cy+37),(x-35,cy)],fill='white',width=4)
 elif i==2:
  d.rounded_rectangle((x-26,cy-36,x+26,cy+36),radius=5,outline='white',width=3)
  d.line([(x-15,cy),(x-4,cy+12),(x+17,cy-14)],fill='#8CC4F3',width=5)
 elif i==3: txt(d,(x-19,cy-32),'$',53,'#FFFFFF',True)
 else: txt(d,(x-17,cy-28),'?' if i==0 else '+',48,heavy=True)
 txt(d,(54,1108),'Condiciones y coberturas según póliza.',18,'#B6C9DB')
 for k in range(5):
  xx=54+k*124
  d.rounded_rectangle((xx,1164,xx+110,1169),radius=2,fill='#34587C')
  if k<i: d.rounded_rectangle((xx,1164,xx+110,1169),radius=2,fill='#8CC4F3')
  if k==i: d.rounded_rectangle((xx,1164,xx+max(1,int(110*t/dur)),1169),radius=2,fill='#8CC4F3')
 return im
lengths=[]
for i,s in enumerate(scenes):
 a=ROOT/f'voice-{i}.aiff';w=ROOT/f'voice-{i}.wav'
 subprocess.run(['say','-v','Paulina','-r','163','-o',str(a),s[3]],check=True)
 subprocess.run([FF,'-y','-i',str(a),'-ar','44100',str(w)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
 import wave
 with wave.open(str(w)) as f: dur=f.getnframes()/f.getframerate()+.65
 dur=math.ceil(dur*FPS)/FPS;lengths.append(dur)
 out=ROOT/f'scene-{i}.mp4'
 p=subprocess.Popen([FF,'-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-','-i',str(w),'-af','apad','-t',str(dur),'-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(out)],stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
 for n in range(round(dur*FPS)): p.stdin.write(frame(i,n/FPS,dur).tobytes())
 p.stdin.close();assert p.wait()==0
 frame(i,2,dur).save(ROOT/f'preview-{i}.jpg')
(ROOT/'concat.txt').write_text(''.join(f"file 'scene-{i}.mp4'\n" for i in range(5)))
subprocess.run([FF,'-y','-f','concat','-safe','0','-i',str(ROOT/'concat.txt'),'-c','copy','-movflags','+faststart',str(ROOT/'Taiico-Plauto-piloto-v1.mp4')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
board=Image.new('RGB',(5*288,512))
for i in range(5): board.paste(Image.open(ROOT/f'preview-{i}.jpg').resize((288,512)),(i*288,0))
board.save(ROOT/'storyboard.jpg')
(ROOT/'guion.json').write_text(json.dumps({'scenes':scenes,'durations':lengths,'status':'Borrador para revisión; no publicar','voice':'Paulina de macOS; provisional'},ensure_ascii=False,indent=2))
print('Duration',sum(lengths),'seconds')
