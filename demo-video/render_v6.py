from pathlib import Path
s = (
    Path("gpu.py")
    .read_text()
    .replace("f'part{a}.mp4'", "f'final_v6/{a}.mp4'")
    .replace("'-movflags','+frag_keyframe+empty_moov+default_base_moof',", "")
    .replace("'--num-raster-threads=1',", "'--num-raster-threads=2',")
    .replace("'-threads','1','-framerate'", "'-threads','2','-framerate'")
)
s = s.replace(
    "  start=time.time()",
    """  spans=p.evaluate('''()=>window.__timelines.main.getChildren(true,true,false).map(el=>[el.startTime(),el.endTime()])''')
  start=time.time()""",
)
s = s[: s.index("   still=")] + """   still=not any(l-.035<=t<=h+.042 for l,h in spans)
   if j==a or not still:frame=get(t)
   pr.stdin.write(frame)
   if (j-a)%150==0:print(j,round(time.time()-start,1),flush=True)
  pr.stdin.close();assert pr.wait()==0
run()
"""
exec(s)
