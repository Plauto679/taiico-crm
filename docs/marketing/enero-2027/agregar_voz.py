"""Versiones narradas con Paulina local, como el piloto. Sin API ni compras."""
import json, math, subprocess, wave
from pathlib import Path
import render_videos as rv

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'videos-con-voz'
OUT.mkdir(exist_ok=True)
def run(args):
 subprocess.run(args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
def main():
 manifest=[]
 for index,video in rv.VIDEOS.items():
  name=video['name'];folder=OUT/name;folder.mkdir(exist_ok=True)
  narration=[];durations=[]
  for i,(title,body,_) in enumerate(video['scenes']):
   speech=title.replace('\n',' ')+'. '+body.replace('\n',' ')
   speech=speech.replace('?.','?').replace('«','').replace('»','')
   aiff=folder/f'voz-{i}.aiff';wav=folder/f'voz-{i}.wav'
   run(['say','-v','Paulina','-r','163','-o',str(aiff),speech])
   run([rv.FF,'-y','-i',str(aiff),'-ar','44100','-ac','1',str(wav)])
   with wave.open(str(wav)) as w:spoken=w.getnframes()/w.getframerate()
   duration=math.ceil(max([3,6,6,6,4][i],spoken+.7)*rv.FPS)/rv.FPS
   durations.append(duration);narration.append({'scene':i,'text':speech,'speech_seconds':spoken,'scene_seconds':duration})
  rv.DURATIONS=durations
  elapsed=0
  for i,duration in enumerate(durations):
   out=folder/f'escena-{i}.mp4'
   with (folder/f'encode-{i}.log').open('wb') as log:
    proc=subprocess.Popen([rv.FF,'-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{rv.W}x{rv.H}','-r',str(rv.FPS),'-i','-','-i',str(folder/f'voz-{i}.wav'),'-af','apad','-t',str(duration),'-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(out)],stdin=subprocess.PIPE,stderr=log)
    for n in range(round(duration*rv.FPS)):proc.stdin.write(rv.frame(video,i,n/rv.FPS,elapsed+n/rv.FPS).tobytes())
    proc.stdin.close();assert proc.wait()==0
   elapsed+=duration
  (folder/'concat.txt').write_text(''.join(f"file 'escena-{i}.mp4'\n" for i in range(5)))
  output=OUT/(name+'-voz-v2.mp4')
  run([rv.FF,'-y','-f','concat','-safe','0','-i',str(folder/'concat.txt'),'-c','copy','-movflags','+faststart',str(output)])
  rv.frame(video,0,2,2).save(output.with_name(output.stem+'-poster.png'))
  manifest.append({'topic':index,'file':output.name,'duration':sum(durations),'width':rv.W,'height':rv.H,'fps':rv.FPS,'voice':'Paulina (es_MX), macOS say, 163 palabras/minuto, igual al piloto','audio':'AAC mono 44.1 kHz, 128 kbps; voz local sin música','scenes':narration,'status':'revision','cost':'Síntesis y render locales; sin API de pago ni nuevas suscripciones.'})
  print(name,round(sum(durations),2),'segundos',flush=True)
 (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
