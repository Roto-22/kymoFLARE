"""Seguimiento por segmentos con continuidad temporal y sin puentes inventados.

Un segmento nuevo es una *hipótesis óptica* independiente, NO una prueba de que
corresponda al frente anterior. Cada reinicio queda indicado para revisión.
"""
from __future__ import annotations
import math
from collections import deque
import numpy as np
from .models import Geometry,TrackConfig


def track_series(all_components:list[list[dict]],fps:float,g:Geometry,t:TrackConfig,
                 overrides:dict|None=None,exclusions:list|None=None):
    overrides={int(k):v for k,v in (overrides or {}).items()}
    exclusions=exclusions or []
    if fps<=0:raise ValueError('FPS debe ser positivo')
    sign=1 if g.direction=='right' else -1
    history=deque(maxlen=max(2,t.speed_history_frames))
    rows=[];last_i=None;segment=0
    def seed_in_future(i,cs):
        # Confirmación retrospectiva limitada (5 fotogramas futuros), sin mirar la pendiente global.
        future=all_components[i+1:i+7]
        candidates=[]
        for q in cs:
            if q['area_px2']<max(t.min_component_area_px*1.5,30):continue
            matches=0
            for j,f in enumerate(future,1):
                if any(abs(u['x_px']-q['x_px'])<=t.gate_px*max(1.5,j*.7) and
                       u['area_px2']>=t.min_component_area_px for u in f):matches+=1
            if matches>=3:candidates.append((q,matches))
        if not candidates:return None
        # Componentes confirmados: prioriza proximidad al origen del encendido.
        return min(candidates,key=lambda z:(sign*z[0]['x_px'],-z[1],-z[0]['area_px2']))[0]

    for i,cs in enumerate(all_components):
        naive=max(cs,key=lambda q:q['area_px2'])['x_px'] if cs else math.nan
        override=overrides.get(i)
        excluded=any(int(a)<=i<=int(b) for a,b in exclusions)
        x=math.nan;chosen=None;reason='sin_componente';ambiguous=False
        if excluded or (isinstance(override,dict) and override.get('type')=='exclude'):
            reason='censurado_por_operador';history.clear();last_i=None
        elif isinstance(override,dict) and override.get('type')=='anchor':
            x=float(override['x_px']);reason='ancla_manual';segment+=1
            history.clear();history.append((i,x));last_i=i
        else:
            if last_i is not None and i-last_i>t.max_gap_frames:
                # No conectamos el siguiente foco al último segmento.
                history.clear();last_i=None
            if last_i is None:
                choice=seed_in_future(i,cs) if cs else None
                if choice is not None:
                    chosen=choice;x=float(choice['x_px']);segment+=1
                    reason='inicio_segmento_no_verificado' if segment==1 else 'reinicio_segmento_no_unido'
                    history.clear();history.append((i,x));last_i=i
                else:reason='sin_semilla_persistente' if cs else 'sin_componente'
            elif not cs:reason='sin_componente'
            else:
                gap=i-last_i;pred=history[-1][1]
                if len(history)>=3:
                    ti=np.asarray([j for j,_ in history],dtype=float)
                    xx=np.asarray([z for _,z in history])
                    v=float(np.median(np.diff(xx)/np.maximum(np.diff(ti),1)))
                    pred+=float(np.clip(v*gap,-t.gate_px*.45,t.gate_px*.45))
                gate=t.gate_px*(1+min(gap-1,3)*.15)
                eligible=[q for q in cs if abs(q['x_px']-pred)<=gate]
                if not eligible:reason='salto_rechazado'
                else:
                    ranked=sorted(eligible,key=lambda q:abs(q['x_px']-pred)/gate-.05*np.log1p(q['area_px2']))
                    chosen=ranked[0];x=float(chosen['x_px']);reason='seguido'
                    if len(ranked)>1 and abs(ranked[1]['x_px']-pred)-abs(ranked[0]['x_px']-pred)<t.ambiguity_gap_px:
                        ambiguous=True;reason='seguido_ambiguo'
                    history.append((i,x));last_i=i
        if not math.isnan(x) and g.roi_xywh:
            rx,_,rw,_=g.roi_xywh
            if x<rx+t.boundary_margin_px or x>rx+rw-1-t.boundary_margin_px:
                if reason!='ancla_manual':
                    x=math.nan;reason='borde_roi'
                    if history and history[-1][0]==i:history.pop()
                    last_i=history[-1][0] if history else None
        rows.append({'frame':i,'time_s':i/fps,'x_tracked_px':x,
                     'x_largest_px':float(naive),'status':reason,
                     'segment_id':segment if math.isfinite(x) else None,
                     'n_components':len(cs),'manual_anchor':reason=='ancla_manual',
                     'ambiguous':ambiguous,'chosen_area_px2':chosen['area_px2'] if chosen else None})
    return rows
