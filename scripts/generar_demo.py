"""Genera secuencia ARTIFICIAL para validar detección sin ensayos reales."""
from pathlib import Path
import cv2,numpy as np

def make_demo(path,n=180,w=640,h=360,fps=30):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fourcc=cv2.VideoWriter_fourcc(*'mp4v');out=cv2.VideoWriter(str(path),fourcc,fps,(w,h))
    if not out.isOpened():raise IOError('VideoWriter falló')
    rng=np.random.default_rng(17)
    for k in range(n):
        frame=np.full((h,w,3),45,dtype=np.uint8)
        frame[:]=(55,70,90)
        cv2.rectangle(frame,(40,170),(590,218),(12,12,12),-1)
        # regla ficticia con marcas separadas 100 px / 10 cm
        cv2.rectangle(frame,(40,263),(590,280),(200,200,200),-1)
        for j,x in enumerate(range(60,561,50)):
            cv2.line(frame,(x,264),(x,264+(11 if j%2==0 else 7)),(0,0,0),2)
        # frente sintético base x=60 + 1.45px/frame
        x=int(60+1.45*k)
        cv2.rectangle(frame,(max(40,x-26),176),(x,211),(0,96,243),-1)
        cv2.circle(frame,(x-9,190),11,(0,180,252),-1)
        cv2.circle(frame,(x-10,191),4,(225,255,255),-1)
        # saltos aislados distantes (deben rechazarse)
        if 50<=k<54 or 100<=k<103:
            cv2.circle(frame,(min(w-30,x+165),189),8,(0,160,255),-1)
        # foco adicional persistente no relacionado con frente (secundario)
        if 125<=k<150:
            cv2.circle(frame,(540,200),12,(0,180,255),-1)
        noise=rng.normal(0,2.0,frame.shape).astype(np.int16)
        frame=np.uint8(np.clip(frame.astype(np.int16)+noise,0,255))
        out.write(frame)
    out.release()
    return path
if __name__=='__main__':
    p=Path(__file__).resolve().parents[1]/'examples'/'demo_sintetico.mp4'
    print(make_demo(p))
