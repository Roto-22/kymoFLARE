"""Vistas de auditoría, puras y reproducibles (OpenCV, sin dependencia de Qt).

Estas vistas NO modifican la máscara, el rastreador ni los CSV.
La comparación conserva todos los x de la misma banda: dos filas alineadas, mismo fotograma.
"""
from __future__ import annotations
import copy
import cv2
import numpy as np
from .segmentation import color_mask, tracking_rect


def band_view(frame, geometry):
    """Banda sobre el eje del material; sin calibración, muestra zona central completa."""
    height,width=frame.shape[:2]
    try:
        x,y,w,h=tracking_rect(geometry,frame.shape)
    except (ValueError,TypeError):
        a=int(geometry.axis_y_px) if geometry.axis_y_px is not None else height//2
        half=max(10,int(geometry.band_half_px))
        x,y,w,h=0,max(0,a-half),width, min(height,a+half+1)-max(0,a-half)
    return (x,y,w,h)


def compare_rgb_hsv_band(frame, seg, geometry, highlight=True):
    """Devuelve (BGR, rect original). RGB arriba, HSV abajo; cada columna = MISMO x.

    Bandas escaladas solo en Y para legibilidad y etiquetas. Mantener la anchura real evita
    que comparar signifique comparar los dos semiplanos de la imagen.
    """
    x,y,w,h=band_view(frame,geometry)
    crop=frame[y:y+h,x:x+w]
    if crop.size==0: raise ValueError('Banda vacía')
    methods=[]
    for mode in ('rgb','hsv'):
        cfg=copy.deepcopy(seg);cfg.mode=mode
        mask=color_mask(crop,cfg)
        base=crop.copy()
        if highlight:
            tint=np.zeros_like(base);tint[:]=(38,230,75) if mode=='rgb' else (230,155,25)
            a=cv2.addWeighted(base,.58,tint,.42,0)
            base[mask>0]=a[mask>0]
            base[mask==0]=(base[mask==0].astype(np.float32)*.52).astype(np.uint8)
        else:base=cv2.cvtColor(mask,cv2.COLOR_GRAY2BGR)
        target_h=max(110, min(240, h*5))
        enlarged=cv2.resize(base,(w,target_h),interpolation=cv2.INTER_NEAREST)
        header=np.full((27,w,3),(30,34,40),dtype=np.uint8)
        cv2.putText(header,f'{mode.upper()} | {np.count_nonzero(mask)} px | misma x y tiempo',
                    (6,19),cv2.FONT_HERSHEY_SIMPLEX,.49,(245,245,245),1,cv2.LINE_AA)
        methods.append(np.vstack([header,enlarged]))
    return np.vstack(methods),(x,y,w,h)


def hsv_distribution(frame, seg, geometry, width=720, height=355):
    """Mapa H-S del fotograma en la banda. Muestras y límites, sin recalibrar el filtro.

    Eje horizontal H OpenCV 0..179; vertical S 0..255 (superior: alta saturación).
    Por claridad, el color de fondo refleja el histograma logarítmico (no temperatura).
    """
    x,y,w,h=band_view(frame,geometry)
    hsv=cv2.cvtColor(frame[y:y+h,x:x+w],cv2.COLOR_BGR2HSV)
    # histo determinista; normalizar evita que la superficie oscura opaque la llama
    hist=cv2.calcHist([hsv],[0,1],None,[180,128],[0,180,0,256]).T
    hist=np.log1p(hist)
    hist=hist/np.max(hist) if np.max(hist)>0 else hist
    canvas=np.full((height,width,3),(29,34,41),np.uint8)
    x0,y0=50,35;pw=max(1,width-76);ph=max(1,height-83)
    # Histograma H horizontal, S vertical de mayor a menor
    heat=cv2.applyColorMap((hist*255).astype(np.uint8),cv2.COLORMAP_TURBO)
    heat=cv2.flip(heat,0)
    heat=cv2.resize(heat,(pw,ph),interpolation=cv2.INTER_LINEAR)
    canvas[y0:y0+ph,x0:x0+pw]=heat
    def hue_x(hue):return int(round(x0+np.clip(hue,0,179)/179*(pw-1)))
    def sat_y(s):return int(round(y0+(255-np.clip(s,0,255))/255*(ph-1)))
    # sombrear región fuera de intervalos; mantener claramente el umbral
    hi=np.arange(180)
    in_h=((hi>=seg.h_lo)&(hi<=seg.h_hi)) if seg.h_lo<=seg.h_hi else ((hi>=seg.h_lo)|(hi<=seg.h_hi))
    for hue in range(180):
        if not in_h[hue]:
            a,b=hue_x(hue),hue_x(hue+1)
            cv2.rectangle(canvas,(a,y0),(max(a,b),y0+ph-1),(35,35,35),-1)
    sy=sat_y(seg.s_lo)
    band=canvas[sy:y0+ph,x0:x0+pw]
    if band.size:canvas[sy:y0+ph,x0:x0+pw]=(band*.18+np.array([25,25,25])*.82).astype(np.uint8)
    for H in [seg.h_lo,seg.h_hi]:cv2.line(canvas,(hue_x(H),y0),(hue_x(H),y0+ph-1),(100,255,255),2)
    cv2.line(canvas,(x0,sy),(x0+pw-1,sy),(100,255,255),2)
    for group,color,mark in [(seg.positive_colors_bgr,(75,255,105),'+'),
                             (seg.background_colors_bgr,(75,95,255),'x')]:
        if not group:continue
        pts=cv2.cvtColor(np.asarray(group,dtype=np.uint8).reshape(-1,1,3),cv2.COLOR_BGR2HSV).reshape(-1,3)
        for H,S,V in pts:
            xx,yy=hue_x(int(H)),sat_y(int(S))
            cv2.circle(canvas,(xx,yy),6,(0,0,0),2,cv2.LINE_AA)
            if mark=='+':
                cv2.line(canvas,(xx-5,yy),(xx+5,yy),color,2,cv2.LINE_AA)
                cv2.line(canvas,(xx,yy-5),(xx,yy+5),color,2,cv2.LINE_AA)
            else:
                cv2.line(canvas,(xx-5,yy-5),(xx+5,yy+5),color,2,cv2.LINE_AA)
                cv2.line(canvas,(xx-5,yy+5),(xx+5,yy-5),color,2,cv2.LINE_AA)
    cv2.rectangle(canvas,(x0,y0),(x0+pw,y0+ph),(235,235,235),1)
    cv2.putText(canvas,'HUE (H 0..179) ->', (x0+pw//3,height-14),cv2.FONT_HERSHEY_SIMPLEX,.5,(230,230,230),1,cv2.LINE_AA)
    cv2.putText(canvas,'S', (20,y0+ph//2),cv2.FONT_HERSHEY_SIMPLEX,.65,(240,240,240),2)
    cv2.putText(canvas,f'H {seg.h_lo}..{seg.h_hi} | S >= {seg.s_lo} | V >= {seg.v_lo}',
                (x0,21),cv2.FONT_HERSHEY_SIMPLEX,.55,(250,250,250),1,cv2.LINE_AA)
    cv2.putText(canvas,'+ llama   x fondo', (width-192,21),cv2.FONT_HERSHEY_SIMPLEX,.45,(238,238,238),1)
    # Barra de hue puro y límite aproximado de S
    for hue in range(180):
        col=cv2.cvtColor(np.uint8([[[hue,255,255]]]),cv2.COLOR_HSV2BGR)[0,0].tolist()
        cv2.line(canvas,(hue_x(hue),height-38),(hue_x(hue),height-30),tuple(map(int,col)),2)
    return canvas


def add_sample_markers(frame,metadata,frame_idx):
    """Registra visualmente la ubicación original de clics (si existe en annotations)."""
    out=frame.copy()
    for item in metadata:
        if item.get('frame_index') is None:continue
        if int(item.get('frame_index',-1))!=int(frame_idx):continue
        xx,yy=int(item['x_px']),int(item['y_px'])
        color=(75,255,80) if item.get('kind')=='positive' else (60,80,255)
        cv2.drawMarker(out,(xx,yy),color,cv2.MARKER_CROSS,18,2,cv2.LINE_AA)
    return out


def sample_swatches(seg,width=720):
    """Lista corta de colores muestreados con valores HSV/RGB para auditoría visual."""
    groups=[('LLAMA (+)',seg.positive_colors_bgr),('FONDO (-)',seg.background_colors_bgr)]
    canvas=np.full((128,width,3),(31,37,45),np.uint8)
    for row,(name,colors) in enumerate(groups):
        y=8+row*61
        cv2.putText(canvas,f'{name}  n={len(colors)}',(8,y+18),cv2.FONT_HERSHEY_SIMPLEX,.48,(245,245,245),1,cv2.LINE_AA)
        if colors:
            arr=np.asarray(colors[-8:],dtype=np.uint8).reshape(-1,1,3)
            hsv=cv2.cvtColor(arr,cv2.COLOR_BGR2HSV).reshape(-1,3)
            for i,(bgr,q) in enumerate(zip(colors[-8:],hsv)):
                xx=140+i*70
                cv2.rectangle(canvas,(xx,y),(xx+58,y+27),tuple(int(v) for v in bgr),-1)
                cv2.rectangle(canvas,(xx,y),(xx+58,y+27),(210,210,210),1)
                cv2.putText(canvas,f'H{int(q[0])} S{int(q[1])}',(xx,y+42),cv2.FONT_HERSHEY_SIMPLEX,.29,(234,234,234),1)
        else:cv2.putText(canvas,'Sin muestras',(145,y+22),cv2.FONT_HERSHEY_SIMPLEX,.45,(160,170,180),1)
    return canvas


def rg_distribution(frame,seg,geometry,width=720,height=355):
    """R–G plane of real frame pixels, B held as a separate explicit constraint.

    This is deliberately NOT called an RGB color wheel: RGB is 3-D. Values
    originate from BGR uint8 frames; plot projection discards Blue information.
    """
    from .color_samples import map_coords
    x,y,w,h=band_view(frame,geometry)
    rgb=cv2.cvtColor(frame[y:y+h,x:x+w],cv2.COLOR_BGR2RGB)
    r=rgb[:,:,0];g=rgb[:,:,1];b=rgb[:,:,2]
    # Include all pixels in projected histogram; B threshold is overlaid, not hidden.
    hist=cv2.calcHist([r,g],[0,1],None,[128,128],[0,256,0,256]).T
    hist=np.log1p(hist)
    if np.max(hist)>0:hist/=np.max(hist)
    x0,y0=50,35;pw=max(1,width-76);ph=max(1,height-83)
    img=cv2.applyColorMap((hist*255).astype(np.uint8),cv2.COLORMAP_VIRIDIS)
    img=cv2.flip(img,0)
    img=cv2.resize(img,(pw,ph),interpolation=cv2.INTER_LINEAR)
    canvas=np.full((height,width,3),(29,34,41),np.uint8)
    canvas[y0:y0+ph,x0:x0+pw]=img
    # Gray out pixels that fail either threshold R or G to communicate mask
    r_cut=int(round(x0+(seg.r_lo/255)*(pw-1)))
    g_cut=int(round(y0+((255-seg.g_lo)/255)*(ph-1)))
    for sl in ((slice(y0,y0+ph),slice(x0,r_cut)),(slice(g_cut,y0+ph),slice(x0,x0+pw))):
        area=canvas[sl]
        if area.size:canvas[sl]=(area*.18+np.array([25,25,25])*.82).astype(np.uint8)
    cv2.line(canvas,(r_cut,y0),(r_cut,y0+ph-1),(100,255,255),2)
    cv2.line(canvas,(x0,g_cut),(x0+pw-1,g_cut),(100,255,255),2)
    for kind,colors,marker in [('positive',seg.positive_colors_bgr,'+'),
                               ('background',seg.background_colors_bgr,'x')]:
        col=(70,255,90) if kind=='positive' else (70,105,255)
        for idx,bgr in enumerate(colors):
            xx,yy=map_coords('rg',bgr,width,height)
            cv2.circle(canvas,(xx,yy),7,(0,0,0),2,cv2.LINE_AA)
            if marker=='+':
                cv2.line(canvas,(xx-5,yy),(xx+5,yy),col,2,cv2.LINE_AA)
                cv2.line(canvas,(xx,yy-5),(xx,yy+5),col,2,cv2.LINE_AA)
            else:
                cv2.line(canvas,(xx-5,yy-5),(xx+5,yy+5),col,2,cv2.LINE_AA)
                cv2.line(canvas,(xx-5,yy+5),(xx+5,yy-5),col,2,cv2.LINE_AA)
    cv2.rectangle(canvas,(x0,y0),(x0+pw,y0+ph),(235,235,235),1)
    cv2.putText(canvas,'ROJO (R 0..255) ->',(x0+pw//3,height-14),cv2.FONT_HERSHEY_SIMPLEX,.5,(230,230,230),1,cv2.LINE_AA)
    cv2.putText(canvas,'G',(20,y0+ph//2),cv2.FONT_HERSHEY_SIMPLEX,.65,(240,240,240),2)
    cv2.putText(canvas,f'R >= {seg.r_lo} | G >= {seg.g_lo} | B <= {seg.b_hi} (tercer canal)',
                (x0,21),cv2.FONT_HERSHEY_SIMPLEX,.52,(250,250,250),1,cv2.LINE_AA)
    cv2.putText(canvas,'+ llama   x fondo',(width-192,21),cv2.FONT_HERSHEY_SIMPLEX,.45,(238,238,238),1)
    return canvas
