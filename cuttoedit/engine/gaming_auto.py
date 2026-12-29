"""Standalone Gaming Memes workflow. All times in the edit list use the camera clock."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import uuid

import cv2
import numpy as np
import soundfile as sf

from cuttoedit import env
from cuttoedit.engine.gaming_director import detect

FPS = 30
MODEL = "gtcrn_simple.onnx"
DIGEST = "e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534"


def decode(path, *options, start=0, length=None):
    args = [env.ffmpeg(), "-v", "error", "-ss", str(start), "-i", str(path)]
    if length is not None:
        args += ["-t", str(length)]
    return subprocess.check_output(args + list(options) + ["-"])


def audio(path, rate, **opts):
    return np.frombuffer(decode(path, "-vn", "-ar", str(rate), "-ac", "1", "-f", "f32le", **opts), "<f4")


def align(game, camera, rate=2000):
    """Vote across separate windows so a single matching sound cannot set sync."""
    n = 1 << (len(game)+len(camera)-1).bit_length()
    def phase(x):
        z = np.fft.rfft(x, n)
        return z / (abs(z)+.001)
    base = phase(game)
    votes = []
    size = min(75*rate, len(camera)//3)
    for start in np.linspace(0, len(camera)-size, 6, dtype=int):
        corr = abs(np.fft.irfft(base*phase(camera[start:start+size]).conj(), n))
        k = int(corr.argmax())
        if corr[k] > max(1e-8, 12*corr.std()):
            votes.append((start-(k if k < len(game) else k-n))/rate)
    clusters = [[t for t in votes if abs(t-x)<.08] for x in votes]
    best = max(clusters, key=len, default=[])
    if len(best)<2:
        raise ValueError("No consistent shared audio. Provide offset in seconds, positive if camera started first.")
    return round(float(np.median(best)), 4)


def scan(game, camera, offset=None):
    total = min(env.duration(camera), 7200)
    if offset is None:
        offset = align(audio(game, 2000, length=7200), audio(camera, 2000, length=total))
    start = max(0, offset)
    length = min(total-start, env.duration(game)+offset-start)
    if length < 6:
        raise ValueError("Need at least six seconds of overlapping footage")
    # Decode low-resolution samples of both players. Keep the high-resolution source for rendering.
    raw = decode(game, "-an", "-vf", "fps=20,scale=64:36:flags=fast_bilinear,format=gray",
                 "-f", "rawvideo", start=start-offset, length=length)
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64)
    voice = audio(camera, 2000, start=start, length=length)
    count = min(len(frames), len(voice)//100)
    rms = np.sqrt((voice[:count*100].reshape(-1,100)**2).mean(1))
    events = {}
    for name, x, w in [('left',0,32),('right',32,32),('full',0,64)]:
        panel = frames[:count, 3:33, x:x+w]
        light = panel.mean((1,2))
        motion = np.r_[0., np.abs(np.diff(panel[:,::3,::3].astype(np.int16),axis=0)).mean((1,2))]
        # A global fade is only a low-confidence candidate. A live opposite panel is stronger evidence.
        other = frames[:count,:,32 if x==0 else 0:64 if x==0 else 32].mean((1,2))
        hits, _ = detect(light, other if w==32 else np.full(count,100.), motion, rms)
        events[name] = hits
    return dict(offset=offset, start=start, length=length, events=events), frames, rms



def profile(reference):
    """Measure composition, fail treatment, pace and match only installed music."""
    if not reference:
        return dict(seconds=50, track=None, wasted=4.0, full_end=True, music_share=.55)
    length = min(env.duration(reference), 180)
    raw = decode(reference, "-an", "-vf", "fps=5,scale=108:192:flags=area,format=bgr24",
                 "-f", "rawvideo", length=length)
    f = np.frombuffer(raw, np.uint8).reshape(-1,192,108,3)
    grey = np.ptp(f[:,96:],axis=3)
    b,g,r = f[:,:90].transpose(3,0,1,2)
    marks = np.flatnonzero(((r>145)&(b<85)&(g<85)).mean((1,2))>.025)
    wasted = next((round(int(k)/5,2) for k in marks if grey[k].mean()<12), None)
    split = np.abs(np.diff(f.astype(np.int16),axis=1)).mean((2,3))
    seam = int(split.mean(0)[72:106].argmax()+73)
    full = np.median(split[-10:,seam-1]) < .52*np.median(split[:,seam-1])
    a = audio(reference, 1000, length=length)
    windows = [a[i:i+1800] for i in range(0,len(a)-1799,2000)]
    best, track, first = 0, None, None
    for path in sorted((env.GAMING/"music").glob("*.mp3")):
        y = audio(path,1000)
        n = 1 << (len(y)+1800).bit_length()
        spectrum = np.fft.rfft(y,n)
        matches = []
        for i, x in enumerate(windows):
            corr = np.fft.irfft(spectrum*np.fft.rfft(x,n).conj(),n)
            k = int(corr[:len(y)-len(x)+1].argmax())
            score = corr[k]/max(1e-6,np.linalg.norm(x)*np.linalg.norm(y[k:k+len(x)]))
            if score > .39:
                matches.append((2*i,k/1000))
        if len(matches)>best and len(matches)>=2:
            best,track,first=len(matches),path.stem,matches[0]
    return dict(seconds=round(length,2),track=track,wasted=wasted,full_end=bool(full),
                seam=round(seam/192,3),music_share=round(best/max(1,len(windows)),2) if best else .55,
                music_start=first, reference=Path(reference).stem)


def choose(info, frames, rms, style):
    """Rank chains of repeated attempts. Avoid inventing a death or win for continuous play."""
    groups = []
    for side, hits in info["events"].items():
        for hit in hits:
            if not groups or groups[-1][0]!=side or hit["t"]-groups[-1][1][-1]["t"]>15:
                groups.append((side, []))
            groups[-1][1].append(hit)
    candidates = [(s,h) for s,h in groups if len(h)>=2]
    duration = info["length"]
    goal = min(duration, max(12., min(65., style["seconds"])))
    if not candidates:
        energy = np.sqrt(rms)
        width = min(len(energy),round(goal*20))
        sums = np.cumsum(np.r_[0.,energy])
        start = int(np.argmax(sums[width:]-sums[:-width]))/20
        return dict(side="full",start=start,end=min(duration,start+goal),hits=[],win=None)
    side,hits = max(candidates,key=lambda x:(len(x[1]),sum(h["score"] for h in x[1])))
    last = hits[-1]["end"]
    active = frames[:len(rms),:,{"left":slice(0,32),"right":slice(32,64),"full":slice(None)}[side]]
    light = active.mean((1,2))
    rises = []
    for i in range(round((last+2)*20), min(len(light)-40,round((last+36)*20))):
        rise = float(np.median(light[i:i+26])-np.median(light[i-17:i]))
        if rise>22 and np.min(light[i+6:i+32])>26:
            rises.append((rise,i/20))
    win = max(rises)[1] if rises else None
    end = min(duration,(win+1.75 if win else last+3))
    start = max(0.,hits[0]["t"]-4)
    return dict(side=side,start=start,end=end,hits=hits,win=win)



def clean(samples):
    import sherpa_onnx as sh
    model = env.MODELS/MODEL
    if not model.exists():
        import urllib.request
        model.parent.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/"+MODEL
        with urllib.request.urlopen(url,timeout=40) as resp:
            data = resp.read(2000000)
        if hashlib.sha256(data).hexdigest()!=DIGEST:
            raise ValueError("Unexpected speech model download")
        model.write_bytes(data)
    if hashlib.sha256(model.read_bytes()).hexdigest()!=DIGEST:
        raise ValueError("Speech model checksum mismatch")
    cfg = sh.OfflineSpeechDenoiserConfig()
    cfg.model.gtcrn.model = str(model)
    den = sh.OfflineSpeechDenoiser(cfg)
    result = np.asarray(den.run(samples,16000).samples)
    n = min(len(samples), len(result))
    return (result[:n]+samples[:n]*.05).astype(np.float32)


def hook_words(samples):
    import sherpa_onnx as sh
    p = env.PARAKEET_DIR
    if not (p/"tokens.txt").exists():
        return []
    rec = sh.OfflineRecognizer.from_transducer(**{k:str(p/(k+".int8.onnx")) for k in ("encoder","decoder","joiner")},
        tokens=str(p/"tokens.txt"), model_type="nemo_transducer", num_threads=3)
    stream = rec.create_stream()
    stream.accept_waveform(16000, samples)
    rec.decode_stream(stream)
    words = []
    for token, t in zip(stream.result.tokens,stream.result.timestamps):
        if token.startswith(("▁"," ")) or not words:
            words.append([round(float(t),2),token.lstrip("▁ ")])
        else:
            words[-1][1]+=token
    return words



def repeated(words):
    """Use only a repeated phrase, never invent a line from a noisy transcript."""
    import re
    tokens = [re.sub(r"[^a-z0-9']","",w.lower()) for _,w in words]
    for i in range(len(tokens)-2):
        part = tokens[i:i+3]
        if len(set(part))<3 or not all(part) or part[0] in ("and","the","so","but"):
            continue
        for j in range(i+3,len(tokens)-2):
            if tokens[j:j+3]==part and words[j][0]-words[i][0]<6:
                return words[i][0], " ".join(part).upper()
    return None


def timeline(story, info, style, phrase):
    """Schedule only backed source intervals. A card has no camera timestamp."""
    rows = []
    length = info["length"]
    def add(role, a, b, **meta):
        a,b=max(0,a),min(length,b)
        count = int((b-a)*FPS+.0001)
        if count>=6:
            rows.append(dict(role=role,source=round(a,4),frames=count,**meta))
    hits=story["hits"]
    if not hits:
        add("teamwork",story["start"],story["end"])
        return rows
    first=hits[0]["t"]
    teaser = style["wasted"] is not None and style["wasted"]<6
    if teaser:
        if phrase:
            add("hook",phrase[0],phrase[0]+1.86,title=phrase[1])
        add("teaser",first-1.24,first+2.65,impact=1.24)
        if first>12:
            start = max(0, (phrase[0] if phrase else first-5)-7.6)
            add("rewind",start,min(first-2,start+7.6))
        if phrase:
            add("quote",phrase[0],min(first-2,phrase[0]+3.4),title=phrase[1])
    # Include the first attempt, the strongest reaction and spaced retries.
    count = min(len(hits), max(2,min(4,int(style["seconds"]/14))))
    indices = set(np.linspace(0,len(hits)-1,count,dtype=int))
    best = max(range(len(hits)),key=lambda i:hits[i]["score"])
    if best not in indices:
        indices.remove(min(indices,key=lambda k:abs(k-best)))
        indices.add(best)
    for number,i in enumerate(sorted(indices),1):
        h=hits[i]
        a=max(0,h["t"]-2.0)
        b=min(h["t"]+4.3,hits[i+1]["t"]-2 if i+1<len(hits) else length)
        if story["win"]: b=min(b,story["win"]-1)
        add("attempt",a,b,number=number,impact=round(h["t"]-a,3),
            blackout=round(h["end"]-h["t"],3),wasted=bool(not teaser and i==best and style["wasted"] is not None))
    if len(hits)>=3 and story["win"] and style["seconds"]>30:
        rows.append(dict(role="later",frames=60))
    if story["win"]:
        a=max(rows[-1].get("source",0),story["win"]-10.5,hits[-1]["end"]+2.4)
        if a<story["win"]:
            add("finish",a,story["end"],impact=round(story["win"]-a,3))
    return rows


def prepare(game, camera, references, offset=None):
    info, frames, rms = scan(game,camera,offset)
    styles = [profile(ref) for ref in references] or [profile(None)]
    story = choose(info,frames,rms,styles[0])
    if story["hits"]:
        style = min(styles,key=lambda x:(x["wasted"] is None,abs(x["seconds"]-(26+5*len(story["hits"])))))
    else:
        style = max(styles,key=lambda x:x["music_share"])
        story = choose(info,frames,rms,style)
    phrase=None
    if story["hits"]:
        start=max(0.,story["hits"][0]["t"]-34)
        sample=audio(camera,16000,start=round(info["start"]+start,2),length=34)
        found=repeated(hook_words(clean(sample)))
        if found:
            phrase=(max(0.,start+found[0]-.46),found[1])
    rows=timeline(story,info,style,phrase)
    return dict(offset=info["offset"],camera_start=info["start"],style=style,profiles=styles,
                story=story,segments=rows,seconds=round(sum(r["frames"] for r in rows)/FPS,3),
                review="Fades and brightness changes are cues. Confirm the selected attempts and ending.")


def mix(camera, plan, folder):
    rate=48000
    out=np.zeros((sum(r["frames"] for r in plan["segments"])*1600,2),np.float32)
    style=plan["style"]
    track=style["track"] or ("chak-lein-de" if plan["story"]["hits"] else "patty-no-theme")
    catalog=json.loads((env.GAMING/"music/songs.json").read_text(encoding="utf8"))
    cues=next(c["cue_points"] for c in catalog if c["file"]==track)
    def stereo(path):
        return np.frombuffer(decode(path,"-ac","2","-ar",str(rate),"-f","f32le"),"<f4").reshape(-1,2)
    song=stereo(env.GAMING/"music"/(track+".mp3"))
    def put(samples,t,seconds,level,at=0,fade=.045):
        a=round(rate*t)
        b=round(rate*max(0,at))
        z=samples[b:b+min(round(seconds*rate),len(out)-a)]
        if not len(z):return
        gain=10**(level/20)/max(.004,float(np.mean(z*z)**.5))
        axis=np.arange(len(z))/rate
        ramp=np.clip(np.minimum(axis/.012,(len(z)/rate-axis)/fade),0,1)
        out[a:a+len(z)]+=z*(gain*ramp)[:,None]
    def fx(name,t,seconds,db=-18):
        put(stereo(env.sfx_path("meme-"+name)),t,seconds,db)
    def bed(t,dur,db,pos):
        if dur<=0:return
        if pos+dur>len(song)/rate:pos=0
        put(song,t,dur,db,pos,.08)
    elapsed=0
    for row in plan["segments"]:
        t=elapsed/FPS
        elapsed+=row["frames"]
        d=row["frames"]/FPS
        role=row["role"]
        if role=="later":
            fx("card-a-few-moments-later-full-screen",t,d,-16)
            continue
        if role!="teaser":
            x=audio(camera,16000,start=plan["camera_start"]+row["source"],length=d)
            voice=clean(x)
            # Restore the sample rate using FFmpeg's band-limited resampler.
            sf.write(folder/"voice.wav",voice,16000,subtype="FLOAT")
            put(stereo(folder/"voice.wav"),t,d,-18 if role!="rewind" else -25,fade=.12)
        if role in ("attempt","teaser"):
            h=row["impact"]
            big=role=="teaser" or row["wasted"]
            if role=="teaser":fx("whoosh",t,h)
            elif row["number"]>1 or style["music_share"]>.62:
                bed(t,h,-19, cues[0]["second"]+row["number"]*3)
            name="gta-wasted-short" if big else ["bonk","quack","vine-boom","lego-die"][(row["number"]-1)%4]
            fx(name,t+h,min(2.7,d-h),-17)
            row["cue"]=name
        elif role=="rewind":
            fx("rewind",t,.8)
            bed(t+.8,d-.8,-15,cues[0]["second"])
        elif role=="finish":
            hit=row["impact"]
            pos=max(0,cues[-1]["second"]-hit)
            bed(t,hit,-23,pos)
            bed(t+hit,d-hit,-17,pos+hit)
            fx("party-popper",t+hit,.6)
        elif role=="teamwork":
            bed(t,d,-16 if style["music_share"]>.8 else -20,(style.get("music_start") or (0,0))[1])
        elif role=="quote":
            bed(t,d,-23,cues[0]["second"]+7)
    sf.write(folder/"mix.wav",out,rate,subtype="FLOAT")
    (folder/"voice.wav").unlink(missing_ok=True)
    plan["song"]=track



def crop(frame, cx, cy, fraction, width, height):
    h,w=frame.shape[:2]
    cw=max(2,round(min(w,h*width/height)*fraction))
    ch=round(cw*height/width)
    x=max(0,min(w-cw,round(cx*w-cw/2)))
    y=max(0,min(h-ch,round(cy*h-ch/2)))
    return cv2.resize(frame[y:y+ch,x:x+cw],(width,height))


def faces(reader, detector, start, duration):
    if detector is None:return []
    groups=[]
    for t in (start+.15,start+duration*.48,start+duration*.88):
        reader.set(cv2.CAP_PROP_POS_MSEC,t*1000)
        ok,im=reader.read()
        if not ok:continue
        h,w=im.shape[:2]
        size=(round(720*w/h),720)
        detector.setInputSize(size)
        boxes=detector.detect(cv2.resize(im,size))[1]
        if boxes is not None:
            groups.append(sorted([((x+w/2)/size[0],(y+h/2)/720,w/size[0],h/720)
                                  for x,y,w,h in boxes[:2,:4]]))
    if not groups:return []
    count=max(map(len,groups))
    return np.median([g for g in groups if len(g)==count],axis=0).tolist()


def reaction_crop(cam, boxes, fullscreen=False):
    """Keep the second player fully in frame or exclude them from the close-up."""
    x,y,w,h=boxes[-1]
    height=1920 if fullscreen else 1020
    aspect=cam.shape[0]/cam.shape[1]
    available=min(1.,aspect*1080/height)
    width=min(available,max(.50,w*3.5,h*aspect*1080/height*2.6))
    if len(boxes)>1:
        left=boxes[-2]
        edge=left[0]+left[2]*.86
        if edge < x-w*.9 and 1-edge >= w*2.4:
            width=min(width,1-edge)
            x=max(x,edge+width/2)
        else:
            width=available
            x=(left[0]+x)/2
    return crop(cam,x,y+(.08 if fullscreen else .035),width/available,1080,height)


def sticker(frame, image, cx, cy, width):
    h=round(width*image.shape[0]/image.shape[1])
    x,y=max(0,min(1080-width,cx-width//2)),max(0,min(1920-h,cy-h//2))
    image=cv2.resize(image,(width,h))
    alpha=image[:,:,3:4].astype(np.float32)/255
    view=frame[y:y+h,x:x+width]
    view[:]=view*(1-alpha)+image[:,:,:3]*alpha


def title(frame, words, elapsed, hook=False):
    tokens=words.split()
    font=cv2.FONT_HERSHEY_DUPLEX
    scale=2.15 if hook else 1.56
    dims=lambda:[cv2.getTextSize(t,font,scale,3)[0][0]+42 for t in tokens]
    while sum(dims())>960:scale*=.92
    x=(1080-sum(dims()))//2
    y=732 if hook else 900
    for i,(word,w) in enumerate(zip(tokens,dims())):
        if hook and elapsed<i*.26:break
        r=13
        white=(255,255,255)
        right=x+w-(8 if hook else 0)
        for a in [x+r,right-r]:
            for b in [y-34,y+34]:cv2.circle(frame,(a,b),r,white,-1,16)
        cv2.rectangle(frame,(x+r,y-47),(right-r,y+47),white,-1)
        cv2.rectangle(frame,(x,y-34),(right,y+34),white,-1)
        color=(42,56,226) if hook or words.startswith("Attempt") else (82,157,0)
        cv2.putText(frame,word,(x+16,y+round(scale*10)),font,scale,color if i==len(tokens)-1 else (19,16,14),3,16)
        x+=w


def render(game, camera, plan, folder):
    assets=env.GAMING/"memes"
    wasted=cv2.imread(str(assets/"wasted.png"),-1)
    cat=cv2.imread(str(assets/"dancing-cat.webp"),-1)
    detector=cv2.FaceDetectorYN.create(str(env.FACE_MODEL),"",(405,720),.55) if env.FACE_MODEL.exists() else None
    rng=np.random.default_rng(1)
    dots=rng.random((150,4))
    destination=folder/"preview.mp4"
    cmd=[env.ffmpeg(),"-v","error","-y","-f","rawvideo","-s","1080x1920","-pix_fmt","bgr24","-r","30",
         "-i","-","-i",str(folder/"mix.wav"),"-af","highpass=f=68,alimiter=limit=0.82:level=false:latency=true",
         "-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p","-c:a","aac","-b:a","224k",
         "-movflags","+faststart",str(destination)]
    enc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    side=plan["story"]["side"]
    try:
        for row in plan["segments"]:
            role=row["role"]
            if role=="later":
                card=cv2.VideoCapture(str(assets/"card-a-few-moments-later-full-screen.mp4"))
                for _ in range(row["frames"]):
                    ok,frame=card.read()
                    if not ok:raise ValueError("Incomplete time card")
                    enc.stdin.write(frame.tobytes())
                card.release()
                continue
            length=row["frames"]/FPS
            start=row["source"]+plan["camera_start"]
            for path,t,name in [(game,start-plan["offset"],"game"),(camera,start,"cam")]:
                # Normalize variable-rate phone footage and rotation before matching clocks.
                subprocess.run([env.ffmpeg(),"-v","error","-y","-ss",str(max(0,t)),"-i",str(path),
                    "-t",str(length+.15),"-an","-vf","fps=30,scale='min(1600,iw)':-2,setsar=1",
                    "-c:v","libx264","-preset","ultrafast","-crf","15",str(folder/(name+".mp4"))],check=True)
            c=cv2.VideoCapture(str(folder/"cam.mp4"))
            g=cv2.VideoCapture(str(folder/"game.mp4"))
            boxes=faces(c,detector,0,length)
            row["faces"]=len(boxes)
            c.set(cv2.CAP_PROP_POS_FRAMES,0)
            cy=np.mean([b[1] for b in boxes]) if boxes else .5
            cx=np.mean([b[0] for b in boxes]) if boxes else .5
            history=[]
            h=row.get("impact",0)
            missed=role in ("teaser","attempt")
            for i in range(row["frames"]):
                t=i/FPS
                ok,cam=c.read()
                good,raw=g.read()
                if not ok or not good:raise ValueError("Source ended before scheduled frame")
                F=np.empty((1920,1080,3),np.uint8)
                dual=side!="full" and role in ("hook","quote","rewind")
                if dual:
                    for j,x in enumerate((.25,.75)):
                        F[:900,j*540:(j+1)*540]=crop(raw,x,.5,1,540,900)
                else:
                    source=raw if side=="full" else np.hsplit(raw,2)[int(side=="right")]
                    F[:900]=crop(source,.5,.5,1,1080,900)
                if missed and h-.88<=t<h-.12:
                    history.append(F[:900].copy())
                if missed and h<=t<h+row.get("blackout",2.65) and history:
                    k=int((t-h)/row.get("blackout",2.65)*len(history))
                    F[:900]=history[min(k,len(history)-1)]
                focus=boxes[-1] if boxes else None
                solo=focus and (role=="teaser" or (missed and h<=t<h+2.15) or (role=="finish" and t>=h-.6))
                if solo:
                    F[900:]=reaction_crop(cam,boxes)
                else:
                    F[900:]=crop(cam,cx,cy+.085,1.,1080,1020)
                if missed and t>=h and row["cue"]=="gta-wasted-short":
                    F=cv2.cvtColor(cv2.cvtColor(F,cv2.COLOR_BGR2GRAY),cv2.COLOR_GRAY2BGR)
                    sticker(F,wasted,540,523,820)
                    if t-h<.18:F=cv2.convertScaleAbs(F,alpha=.5+t-h,beta=200*(1-(t-h)/.18))
                if role in ("quote","hook"):title(F,row["title"],t,True)
                if role=="rewind" and t<1.65:title(F,"A little EARLIER...",t)
                if role=="attempt" and t<1.55:title(F,"Attempt "+str(row["number"]),t)
                if role=="attempt" and row["number"]==2 and t>h+1:
                    k=int((t-h-1)*12)%60
                    x,y=k%6*432,k//6*400
                    sticker(F,cat[y:y+400,x:x+432],897,600,295)
                if role=="finish" and t>=h:
                    if focus and plan["style"]["full_end"]:
                        F=reaction_crop(cam,boxes,True)
                    for x,y,v,k in dots:
                        px,py=int(x*1080),int((y+(t-h)*(.28+v*.29))%1*1920)
                        if py<350 or py>1000 or abs(px-540)>370:
                            cv2.circle(F,(px,py),4,(int(255*k),int(255*v),245),-1)
                enc.stdin.write(F.tobytes())
            c.release()
            g.release()
    finally:
        enc.stdin.close()
        status=enc.wait()
        for name in ("game.mp4","cam.mp4"):
            (folder/name).unlink(missing_ok=True)
    if status or abs(env.duration(destination)-plan["seconds"])>.1:
        raise ValueError("Preview failed duration check")
    return destination



def run(game, camera, references=(), offset=None, out=None):
    """Produce a private review cut and decision list in a fresh project directory."""
    if not all(Path(p).is_file() for p in [game,camera,*references]):
        raise ValueError("Provide local video files")
    folder=(Path(out) if out else env.PROJECTS)/("gaming-"+uuid.uuid4().hex[:10])
    folder.mkdir(parents=True)
    plan=prepare(game,camera,references,offset)
    mix(camera,plan,folder)
    video=render(game,camera,plan,folder)
    report=folder/"decisions.json"
    report.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    (folder/"mix.wav").unlink(missing_ok=True)
    return dict(preview=str(video),decisions=str(report),duration=plan["seconds"],
                reference=plan["style"].get("reference"),song=plan["song"],
                review=plan["review"],status="awaiting review")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",type=Path)
    parser.add_argument("camera",type=Path)
    parser.add_argument("--reference",action="append",default=[],type=Path)
    parser.add_argument("--offset",type=float)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.game,args.camera,args.reference,args.offset,args.out),indent=2))


if __name__=="__main__":
    main()


