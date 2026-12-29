from playwright.sync_api import sync_playwright
import sys,base64,subprocess,os,time
from pathlib import Path
from PIL import Image
from io import BytesIO
def run():
 with sync_playwright() as w:
  b=w.chromium.launch(args=['--disable-dev-shm-usage','--allow-file-access-from-files','--renderer-process-limit=1','--num-raster-threads=1','--disable-background-networking'])
  p=b.new_page(viewport=dict(width=1920,height=1080),device_scale_factor=1)
  p.on('pageerror',lambda e:print('ERROR',e))
  p.goto(Path('film/index.html').resolve().as_uri())
  p.evaluate('document.fonts.ready');p.evaluate('Promise.all(Array.from(document.images,i=>i.decode()))')
  client=p.context.new_cdp_session(p)
  def get(t):
   p.evaluate('(t)=>{window.__timelines.main.seek(t,false)}',t)
   return base64.b64decode(client.send('Page.captureScreenshot',{'format':'jpeg','quality':96,'optimizeForSpeed':True})['data'])
  if len(sys.argv)==1:
   Path('test').mkdir(exist_ok=True)
   for t in [5,11.45,22,28,34,39,49,56,60,65,71,74,79,84,90,95,100,103,108,112,116,120,129,135,142,145]:
    im=Image.open(BytesIO(get(t)));im.thumbnail((600,338));im.save('test/%05d.png'%(t*10))
   return
  a,z=map(int,sys.argv[1:]);pr=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','image2pipe','-threads','1','-framerate','30','-vcodec','mjpeg','-i','-','-an','-c:v','h264_nvenc','-threads','1','-preset','p4','-rc','vbr','-cq','15','-b:v','0','-g','60','-movflags','+frag_keyframe+empty_moov+default_base_moof','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',f'part{a}.mp4'],stdin=subprocess.PIPE)
  start=time.time()
  for j in range(a,z):
   if j%12==0 and int(Path("/sys/class/thermal/thermal_zone7/temp").read_text())>=85000:time.sleep(2)
   if j%60==0:
    while int(Path("/sys/class/thermal/thermal_zone7/temp").read_text())>81000 or int(open('/proc/meminfo').read().split("MemAvailable:")[1].split()[0]) < 3000000 or int(subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu','--format=csv,noheader,nounits']).strip())>=79:time.sleep(5)
   t=j/30
   still=any(l<t<h for l,h in [(66.24,68.02),(70.65,72.0),(74.25,75.84),(78.97,81.16),(83.86,86.65),(93.04,95.30),(95.91,96.44),(105.53,105.96),(124.24,124.8),(125.57,126.17),(127,127.6),(128.38,129.75),(133.42,137.73)])
   if j==a or not still:frame=get(t)
   pr.stdin.write(frame)
   if (j-a)%150==0:print(j,round(time.time()-start,1),flush=True)
  pr.stdin.close();assert pr.wait()==0
run()
