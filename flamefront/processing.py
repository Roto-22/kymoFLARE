"""Análisis secuencial, exportación y reporte separado de la inferencia física."""
from __future__ import annotations
import csv,json,math,os,shutil,traceback
from pathlib import Path
import numpy as np
import cv2
from .segmentation import color_mask,components,tracking_rect,overlay
from .tracking import track_series
from .video import VideoSource
from .storage import Project,atomic_json,sha256,utc
from . import __version__


def write_csv(path,rows,fieldnames=None):
    rows=list(rows)
    if fieldnames is None:fieldnames=list(rows[0]) if rows else []
    with open(path,'w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fieldnames,extrasaction='ignore');w.writeheader();w.writerows(rows)


def process_project(project:Project,progress=None,cancel=None,make_plots=True,run_label=None):
    """Nunca sobrescribe una ejecución anterior. No rellena gaps; no optimiza pendientes."""
    project.config.validate(calibrated=True)
    project.verify_input()
    out,final=project.new_run_path()
    try:
        conf=project.config
        ann=project.annotations()
        atomic_json(out/'config_snapshot.json',conf.to_dict())
        atomic_json(out/'annotations_snapshot.json',ann)
        npframes=[];all_candidates=[];crows=[];timestamps=[]
        kv=[];km=[]
        with VideoSource(project.video) as video:
            if video.width!=conf.geometry.frame_width or video.height!=conf.geometry.frame_height:
                raise ValueError('Resolución del video difiere de calibración')
            fps=video.fps;nx=conf.geometry.roi_xywh[2]
            tr=tracking_rect(conf.geometry,(video.height,video.width))
            x0,y0,w,h=tr
            for i,frame in video.iter_frames():
                if cancel is not None and cancel():raise InterruptedError('Procesamiento cancelado sin publicar ejecución')
                mask=color_mask(frame,conf.segmentation)
                # Recortar segmentación a ROI geométrica para evitar que el fondo produzca candidatos
                cs=components(mask,conf.geometry,conf.tracking)
                all_candidates.append(cs)
                for idx,q in enumerate(cs):
                    crows.append({'frame':i,'time_s':i/fps,'candidate_id_per_frame':idx+1,
                                  **{k:v for k,v in q.items() if k!='bbox'},
                                  'bbox_xywh':json.dumps(q['bbox'])})
                strip=cv2.cvtColor(frame[y0:y0+h,x0:x0+w],cv2.COLOR_BGR2HSV)
                kv.append(np.percentile(strip[:,:,2],90,axis=0).astype('uint8'))
                km.append(np.mean(mask[y0:y0+h,x0:x0+w]>0,axis=0).astype('float32'))
                if progress is not None and (i%10==0 or i+1==video.frames):progress(i+1,video.frames)
            n=len(all_candidates)
            if n==0:raise ValueError('Video sin fotogramas')
        rows=track_series(all_candidates,fps,conf.geometry,conf.tracking,
                          overrides=ann.get('anchors',{}),exclusions=ann.get('excluded_intervals',[]))
        scale=conf.geometry.px_per_cm();sx=1 if conf.geometry.direction=='right' else -1
        ref_x=conf.geometry.ruler_x_px[0];start=None
        for row in rows:
            x=row['x_tracked_px']
            ok=math.isfinite(x)
            row['x_cm_rel_to_ruler_mark_1']=sx*(x-ref_x)/scale if ok else math.nan
            if ok and start is None:start=x
            row['advance_cm_from_first_accepted']=sx*(x-start)/scale if ok else math.nan
            row['calibration_px_per_cm']=scale
            row['accepted_for_position']=bool(ok)
            row['track_semantics']='optical_brightness_proxy_not_chemical_reaction_front'
        write_csv(out/'measurements.csv',rows)
        # Diagnósticos por segmento: discontinuidades visibles sin combinar trayectorias.
        segment_rows=[]
        segments=sorted(set(r['segment_id'] for r in rows if r['segment_id'] is not None))
        for sid in segments:
            sub=[r for r in rows if r['segment_id']==sid]
            tt=[r['time_s'] for r in sub]
            xs=[r['x_tracked_px'] for r in sub]
            span=tt[-1]-tt[0] if len(tt)>1 else 0.0
            amplitude=float(max(xs)-min(xs)) if xs else 0.0
            segment_rows.append({'segment_id':sid,'n_positions':len(sub),
                'time_start_s':min(tt),'time_end_s':max(tt),'duration_s':span,
                'pixel_span_px':amplitude,
                'n_ambiguous':sum(r['ambiguous'] for r in sub),
                'flag_short_segment':bool(span<0.5),
                'flag_near_stationary':bool(span>=.5 and amplitude<10),
                'warning':'Segmento óptico: revisar imagen antes de asociar con frente físico'})
        write_csv(out/'segments_review.csv',segment_rows,fieldnames=['segment_id','n_positions',
            'time_start_s','time_end_s','duration_s','pixel_span_px','n_ambiguous',
            'flag_short_segment','flag_near_stationary','warning'])
        write_csv(out/'candidates.csv' ,crows,fieldnames=['frame','time_s','candidate_id_per_frame',
                            'x_px','area_px2','cx_px','cy_px','bbox_xywh'])
        np.savez_compressed(out/'kymogram_data.npz',intensity_p90=np.asarray(kv),
                            mask_fraction=np.asarray(km),fps_nominal=fps,
                            crop_x0=x0,crop_y0=y0,roi_width=w,roi_height=h)
        count_ok=sum(row['accepted_for_position'] for row in rows)
        status_counts={}
        for row in rows:status_counts[row['status']]=status_counts.get(row['status'],0)+1
        summary={'run_label':str(run_label or '')[:100],'app_version':__version__,'run_utc':utc(), 'video_sha256':project.meta['video_sha256'],
                 'n_frames_decoded':n,'fps_nominal':fps,'timestamp_basis':'index/fps_nominal',
                 'n_positions_accepted':count_ok,'fraction_accepted':count_ok/n,
                 'n_manual_anchors':sum(x['manual_anchor'] for x in rows),
                 'n_segments':len(set(x['segment_id'] for x in rows if x['segment_id'] is not None)),
                 'n_ambiguous':sum(x['ambiguous'] for x in rows),
                 'status_counts':status_counts,'px_per_cm':scale,
                 'qualifier':'Posición de frente ÓPTICO; no implica cinética intrínseca, ni causalidad de saltos.',
                 'warning':'Las pendientes basales NO se eligen en el detector. Revisión visual requerida.'}
        atomic_json(out/'summary.json',summary)
        if make_plots:plot_run(out,rows,np.asarray(kv),np.asarray(km),x0,fps,scale,conf,project.video)
        # Manifest SHA-256 de todos los resultados (excepto el propio manifest).
        atomic_json(out/'manifest.json',{'schema_version':1,'video_sha256':project.meta['video_sha256'],
                  'files_sha256':{p.name:sha256(p) for p in sorted(out.iterdir()) if p.is_file() and p.name!='manifest.json'},
                  'created_utc':utc(),'program_version':__version__,
                  'source_python_sha256':{p.name:sha256(p) for p in sorted(Path(__file__).parent.glob('*.py'))}})
        # Solo una vez completamente finalizada se publica ejecución en runs/
        os.rename(out,final)
        project.log('run_completed',{'run_id':final.name,'accepted':count_ok,'n_frames':n})
        return final,summary
    except Exception as e:
        atomic_json(out/'FAILED.json',{'error_type':type(e).__name__,'error':str(e),
                    'traceback':traceback.format_exc(),'time_utc':utc()})
        project.log('run_failed',{'incomplete_dir':out.name,'type':type(e).__name__,'message':str(e)})
        raise


def plot_run(out,rows,brightness,mask_fraction,x0,fps,scale,conf,video_path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    t=np.asarray([r['time_s'] for r in rows]);pos=np.asarray([r['x_cm_rel_to_ruler_mark_1'] for r in rows])
    largest=np.asarray([r['x_largest_px'] for r in rows],dtype=float)
    segid=np.asarray([r['segment_id'] if r['segment_id'] is not None else -1 for r in rows])
    fig,ax=plt.subplots(figsize=(11,4.4))
    for sid in sorted(set(segid)):
        if sid<0:continue
        mask=(segid==sid)&np.isfinite(pos)
        ax.scatter(t[mask],pos[mask],s=9,label=f'Segmento {sid}: {mask.sum()} puntos')
    ax.set(xlabel='Tiempo video (s; índice/fps)',ylabel='Posición relativa a marca 1 (cm)',
           title='Frente óptico — segmentos NO conectados')
    ax.grid(alpha=.3);ax.legend(ncol=2,fontsize=8);fig.tight_layout();fig.savefig(out/'trajectory.png',dpi=160);plt.close(fig)
    fig,axs=plt.subplots(2,1,figsize=(12,7),sharex=True)
    extent=[x0,x0+brightness.shape[1],max(0,len(rows)-1)/fps,0]
    axs[0].imshow(brightness,aspect='auto',extent=extent,cmap='inferno',interpolation='nearest')
    axs[0].set(ylabel='Tiempo (s)',title='Kymograma: percentil 90 de valor (V/HSV), banda de seguimiento')
    axs[1].imshow(mask_fraction,aspect='auto',extent=extent,cmap='gray_r',vmin=0,vmax=1,interpolation='nearest')
    axs[1].set(xlabel='Posición horizontal imagen (px)',ylabel='Tiempo (s)',title='Fracción de la banda segmentada como llama')
    xx=np.asarray([r['x_tracked_px'] for r in rows]);
    for sid in sorted(set(segid)):
        if sid<0:continue
        mask=(segid==sid)&np.isfinite(xx)
        for ax in axs:ax.plot(xx[mask],t[mask],'.',ms=2,label=f'Seg. {sid}')
    for ax in axs:ax.legend(loc='lower right',fontsize=7,ncol=2)
    fig.tight_layout();fig.savefig(out/'kymogram.png',dpi=150);plt.close(fig)
    # Sanidad visual contra la captura: 8 fotogramas equidistantes y trayectoria superpuesta
    from PIL import Image
    with VideoSource(video_path) as video:
        ids=np.unique(np.linspace(0,max(0,len(rows)-1),8).astype(int))
        previews=[]
        for idx in ids:
            frame=video.frame(int(idx));mask=color_mask(frame,conf.segmentation)
            xs=rows[int(idx)]['x_tracked_px']
            item=overlay(frame,mask,conf.geometry,selected_x=xs if np.isfinite(xs) else None,preview=False)
            cv2.putText(item,f'{idx/fps:.2f} s | {rows[int(idx)]["status"]}',(10,24),
                        cv2.FONT_HERSHEY_SIMPLEX,.60,(255,255,255),2)
            previews.append(Image.fromarray(cv2.cvtColor(item,cv2.COLOR_BGR2RGB)))
        columns=2;rw=previews[0].width;rh=previews[0].height
        board=Image.new('RGB',(columns*rw,((len(previews)+1)//2)*rh),'#ffffff')
        for k,img in enumerate(previews):board.paste(img,((k%columns)*rw,(k//columns)*rh))
        board.save(out/'visual_control.jpg',quality=86)
