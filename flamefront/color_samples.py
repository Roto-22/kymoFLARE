"""Scientific color-sample bookkeeping; GUI independent.

Backward-compatible with v0.1/v0.2: old segmentation BGR lists are canonical;
old annotation positions may lack IDs. Entries added on diagrams are *synthetic*
color-space anchors and are never represented as observed camera pixels.
"""
from __future__ import annotations
import uuid
import cv2
import numpy as np

KINDS=('positive','background')


def bgr_to_hsv(color):
    return [int(v) for v in cv2.cvtColor(np.uint8([[color]]),cv2.COLOR_BGR2HSV)[0,0]]


def bgr_to_rgb(color):
    return [int(color[2]),int(color[1]),int(color[0])]


def hsv_to_bgr(h,s,v):
    return [int(c) for c in cv2.cvtColor(np.uint8([[[int(h),int(s),int(v)]]]),cv2.COLOR_HSV2BGR)[0,0]]


def sample_arrays(seg,kind):
    if kind not in KINDS:raise ValueError('Tipo de muestra desconocido')
    return seg.positive_colors_bgr if kind=='positive' else seg.background_colors_bgr


def sync_samples(seg,ann):
    """Migrate metadata safely; BGR arrays are the source of truth for mask.

    Index order is preserved for old projects. If metadata and arrays disagree,
    generate neutral legacy entries rather than silently mislabel locations.
    """
    old=ann.get('color_pick_locations',[])
    merged=[]
    for kind in KINDS:
        colors=sample_arrays(seg,kind)
        matching=[v for v in old if v.get('kind')==kind]
        for i,color in enumerate(colors):
            color=[int(q) for q in color]
            meta=matching[i] if i<len(matching) and list(matching[i].get('bgr',[]))==color else None
            if meta is None:
                meta={'kind':kind,'bgr':color,'source':'legacy_unlocated','frame_index':None,
                      'x_px':None,'y_px':None}
            else:meta=dict(meta)
            meta['kind']=kind;meta['bgr']=color
            meta.setdefault('source','video_pixel' if meta.get('frame_index') is not None else 'legacy_unlocated')
            meta.setdefault('sample_id',uuid.uuid4().hex[:12])
            merged.append(meta)
    ann['color_pick_locations']=merged
    return merged


def add_sample(seg,ann,kind,bgr,source,frame_index=None,x_px=None,y_px=None):
    if kind not in KINDS:raise ValueError(kind)
    if source not in ('video_pixel','hsv_map','rg_map'):raise ValueError(source)
    bgr=[int(max(0,min(255,c))) for c in bgr]
    if len(bgr)!=3:raise ValueError('BGR precisa tres canales')
    sync_samples(seg,ann)
    sample_arrays(seg,kind).append(bgr)
    item={'sample_id':uuid.uuid4().hex[:12], 'kind':kind,'bgr':bgr,'source':source,
          'frame_index':None if frame_index is None else int(frame_index),
          'x_px':None if x_px is None else int(x_px),'y_px':None if y_px is None else int(y_px)}
    ann['color_pick_locations'].append(item)
    return item


def remove_sample(seg,ann,sample_id):
    entries=sync_samples(seg,ann)
    selected=next((q for q in entries if q['sample_id']==sample_id),None)
    if selected is None:return False
    kind=selected['kind']
    index=[q['sample_id'] for q in entries if q['kind']==kind].index(sample_id)
    sample_arrays(seg,kind).pop(index)
    ann['color_pick_locations']=[q for q in entries if q['sample_id']!=sample_id]
    return True


# Canvas geometry shared with renderers, so click map <-> data remains correct.
MAP_X0=50
MAP_Y0=35

def map_coords(kind,bgr,width=720,height=355):
    pw=max(1,width-76);ph=max(1,height-83)
    if kind=='hsv':
        h,s,_=bgr_to_hsv(bgr);u=h/179;v=(255-s)/255
    elif kind=='rg':
        r,g,_=bgr_to_rgb(bgr);u=r/255;v=(255-g)/255
    else:raise ValueError(kind)
    return round(MAP_X0+u*(pw-1)),round(MAP_Y0+v*(ph-1))


def map_to_bgr(kind,x,y,width=720,height=355,third=220):
    pw=max(1,width-76);ph=max(1,height-83)
    if not (MAP_X0<=x<=MAP_X0+pw-1 and MAP_Y0<=y<=MAP_Y0+ph-1):return None
    u=max(0,min(1,(x-MAP_X0)/(pw-1)))
    v=max(0,min(1,(y-MAP_Y0)/(ph-1)))
    if kind=='hsv':
        return hsv_to_bgr(round(u*179),round((1-v)*255),max(0,min(255,int(third))))
    if kind=='rg':
        return [max(0,min(255,int(third))),round((1-v)*255),round(u*255)]
    raise ValueError(kind)


def nearest_sample(seg,ann,kind,x,y,width=720,height=355,max_distance=15):
    entries=sync_samples(seg,ann)
    vals=[]
    for it in entries:
        xx,yy=map_coords(kind,it['bgr'],width,height)
        d=((xx-x)**2+(yy-y)**2)**.5
        if d<=max_distance:vals.append((d,it['sample_id']))
    return min(vals)[1] if vals else None


def suggest_rgb_from_positive_samples(seg,padding=18):
    """Conservative proposal from observed + samples; never silently applies."""
    colors=seg.positive_colors_bgr
    if not colors:raise ValueError('Primero selecciona colores positivos')
    rgb=np.asarray(colors,dtype=np.int32)[:,::-1]
    seg.r_lo=int(max(0,np.percentile(rgb[:,0],10)-padding))
    seg.g_lo=int(max(0,np.percentile(rgb[:,1],10)-padding))
    seg.b_hi=int(min(255,np.percentile(rgb[:,2],90)+padding))
    return seg
