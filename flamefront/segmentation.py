"""RGB, HSV y combinación cromática+núcleos blancos anclados. Funciones puras para auditar."""
from __future__ import annotations
import cv2
import numpy as np
from functools import lru_cache
from .models import SegConfig, Geometry, TrackConfig


@lru_cache(maxsize=96)
def _background_lab(colors):
    """Referencias inmutables: no repetir cvtColor por cuadro. Cambios en clics invalidan clave."""
    if not colors:return np.empty((0,3),dtype=np.int16)
    raw=np.asarray(colors,dtype=np.uint8).reshape(-1,1,3)
    return cv2.cvtColor(raw,cv2.COLOR_BGR2LAB).reshape(-1,3).astype(np.int16)


def _exclude_background_lab(bgr,base,colors,tolerance):
    """Distancia Lab euclidiana exacta, solo sobre pixeles candidatos RGB/HSV.

    Evita arrays temporales H*W*3 por cada muestra del cuentagotas y sqrt de
    toda la imagen. Compara distancias al cuadrado en int32 para evitar overflow.
    Mismos umbrales que v0.3: se rechaza si distancia <= tolerance.
    """
    if tolerance<=0 or not colors or not np.any(base):return base
    idx=np.flatnonzero(base)
    lab=cv2.cvtColor(bgr,cv2.COLOR_BGR2LAB).reshape(-1,3)[idx].astype(np.int16)
    refs=_background_lab(tuple(tuple(int(v) for v in color) for color in colors))
    allowed=np.ones(len(idx),dtype=bool)
    radius2=float(tolerance)**2
    for ref in refs:
        if not np.any(allowed):break
        remaining=np.flatnonzero(allowed)
        diff=(lab[remaining]-ref).astype(np.int32)
        d2=np.einsum('ij,ij->i',diff,diff,optimize=False)
        allowed[remaining[d2<=radius2]]=False
    base=base.copy()
    base.reshape(-1)[idx[~allowed]]=False
    return base


def color_mask(bgr:np.ndarray, p:SegConfig):
    b,g,r=cv2.split(bgr)
    rgb=(r>=p.r_lo)&(g>=p.g_lo)&(b<=p.b_hi)
    hsv=cv2.cvtColor(bgr,cv2.COLOR_BGR2HSV)
    h,s,v=cv2.split(hsv)
    if p.h_lo<=p.h_hi: hmask=(h>=p.h_lo)&(h<=p.h_hi)
    else: hmask=(h>=p.h_lo)|(h<=p.h_hi) # cruzar rojo hue 0
    chroma=hmask&(s>=p.s_lo)&(v>=p.v_lo)
    if p.mode=='rgb': base=rgb
    elif p.mode=='hsv':base=chroma
    else:
        base=chroma | (rgb&(v>=p.v_lo)&(s>=max(20,p.s_lo//2)))
        if p.attach_white:
            # Solamente blancos próximos a una región cromática identificada.
            white=(v>=p.white_v_lo)&(s<=p.white_s_hi)
            k=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*p.white_attach_radius+1,)*2)
            near=cv2.dilate((chroma.astype('uint8')*255),k)>0
            base=base|(white&near)
    if p.background_colors_bgr and p.background_lab_tolerance>0:
        base=_exclude_background_lab(bgr,base,p.background_colors_bgr,p.background_lab_tolerance)
    u=(base.astype(np.uint8)*255)
    if p.opening>1:
        k=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(p.opening,p.opening))
        u=cv2.morphologyEx(u,cv2.MORPH_OPEN,k)
    if p.closing>1:
        k=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(p.closing,p.closing))
        u=cv2.morphologyEx(u,cv2.MORPH_CLOSE,k)
    return u


def tracking_rect(g: Geometry, shape=None):
    if g.roi_xywh is None or g.axis_y_px is None:raise ValueError('Primero seleccione ROI y eje')
    x,y,w,h=map(int,g.roi_xywh);a=int(g.axis_y_px)
    ya=max(y,a-int(g.band_half_px));yb=min(y+h,a+int(g.band_half_px)+1)
    if shape is not None:
        H,W=shape[:2];x=max(0,min(x,W-1));w=min(w,W-x);ya=max(0,ya);yb=min(H,yb)
    if yb<=ya or w<=0:raise ValueError('Banda fuera de ROI')
    return x,ya,w,yb-ya


def components(mask,g:Geometry,t:TrackConfig):
    x,y,w,h=tracking_rect(g,mask.shape)
    strip=mask[y:y+h,x:x+w]
    count,labels,stats,centers=cv2.connectedComponentsWithStats(strip,connectivity=8)
    rows=[]
    for i in range(1,count):
        ax,ay,cw,ch,area=stats[i].tolist()
        if area<max(t.min_component_area_px,1):continue
        ys,xs=np.where(labels[ay:ay+ch,ax:ax+cw]==i)
        if not len(xs):continue
        xs=xs+ax+x
        q=t.front_quantile
        front=float(np.quantile(xs,1-q if g.direction=='right' else q))
        rows.append({'x_px':front,'area_px2':int(area),'cx_px':float(centers[i,0]+x),
                     'cy_px':float(centers[i,1]+y),'bbox':[int(x+ax),int(y+ay),int(cw),int(ch)]})
    return sorted(rows,key=lambda a:a['area_px2'],reverse=True)[:max(1,t.candidate_cap)]


def overlay(frame,mask,g:Geometry,candidates=None,selected_x=None,preview=True):
    out=frame.copy();tint=out.copy();tint[mask>0]=(25,235,45) # green: mask
    out=cv2.addWeighted(out,.70,tint,.30,0)
    if g.roi_xywh:
        x,y,w,h=g.roi_xywh
        cv2.rectangle(out,(x,y),(x+w-1,y+h-1),(250,180,20),2)
        if g.axis_y_px is not None:
            cv2.line(out,(x,g.axis_y_px),(x+w-1,g.axis_y_px),(255,255,0),1)
            x0,yt,ww,hh=tracking_rect(g,frame.shape)
            cv2.rectangle(out,(x0,yt),(x0+ww-1,yt+hh-1),(255,230,40),1)
    for j,q in enumerate(candidates or []):
        x=int(q['x_px']);x=min(max(0,x),out.shape[1]-1)
        yy=int(q['cy_px']); cv2.circle(out,(x,yy),5,(0,0,255),-1)
        cv2.putText(out,str(j+1),(min(x+6,out.shape[1]-25),max(12,yy-7)),cv2.FONT_HERSHEY_SIMPLEX,.43,(255,255,255),1)
    if selected_x is not None and np.isfinite(selected_x):
        x=int(round(selected_x));cv2.line(out,(x,0),(x,out.shape[0]-1),(0,255,0),2)
    if preview:
        cv2.putText(out,'CANDIDATOS LOCALES - no es trayectoria temporal', (8,22),cv2.FONT_HERSHEY_SIMPLEX,.5,(10,10,10),3)
        cv2.putText(out,'CANDIDATOS LOCALES - no es trayectoria temporal', (8,22),cv2.FONT_HERSHEY_SIMPLEX,.5,(235,235,235),1)
    return out


def suggest_from_positive_samples(p:SegConfig):
    """Sugerencia de umbrales amplios. Los negativos no calibran automáticamente, se auditan visualmente."""
    if not p.positive_colors_bgr:raise ValueError('Primero tome muestras positivas')
    bgr=np.asarray(p.positive_colors_bgr,dtype=np.uint8).reshape(-1,1,3)
    hsv=cv2.cvtColor(bgr,cv2.COLOR_BGR2HSV).reshape(-1,3)
    # arco HSV más corto que incluye tonos positivos: rotate around circular median
    h=hsv[:,0].astype(int)
    a=np.sort(h)
    gaps=np.diff(np.r_[a,a[0]+180]);idx=int(np.argmax(gaps))
    lo=int(a[(idx+1)%len(a)]);hi=int(a[idx]);
    # expand near endpoints (safe handling wrap)
    p.h_lo=(lo-7)%180;p.h_hi=(hi+7)%180
    p.s_lo=max(25,int(np.quantile(hsv[:,1],.10))-35)
    p.v_lo=max(45,int(np.quantile(hsv[:,2],.10))-35)
    return p
