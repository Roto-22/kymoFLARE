#!/usr/bin/env python3
"""Migración optativa de proyectos legados a referencias externas.

Modo por defecto: INFORME (sin modificaciones). Nunca borra fuentes originales.
Modo --apply: actualiza project.json previa copia hash.
Modo --remove-embedded: libera el vídeo incrustado sólo si SHA externo coincide
 y con confirmación textual adicional.
"""
from __future__ import annotations
import argparse, json, sys
from collections import defaultdict
from pathlib import Path
from flamefront.storage import Project, sha256

EXT={'.mp4','.mov','.mkv','.avi','.m4v'}

def catalog(root):
    pool=defaultdict(list)
    for p in Path(root).expanduser().resolve().rglob('*'):
        if not p.is_file() or p.suffix.lower() not in EXT:continue
        try:pool[p.stat().st_size].append(p)
        except OSError:continue
    return pool

def inspect(workspace, source_root, apply=False,remove_embedded=False):
    workspace=Path(workspace).expanduser().resolve()
    sources=catalog(source_root)
    rows=[]
    for index in sorted(workspace.rglob('project.json')):
        # Solo proyectos de campañas y otros proyectos completos, nunca carpetas backups.
        if any(x.startswith('.') for x in index.relative_to(workspace).parts):continue
        p=Project(index.parent)
        if p.meta['schema_version']==2:
            rows.append({'project':str(p.root),'status':'ya_enlazado','video_online':p.video_available()})
            continue
        embedded=p.video
        if not embedded.is_file():
            rows.append({'project':str(p.root),'status':'sin_copia_interna','hash':p.meta['video_sha256']})
            continue
        size=embedded.stat().st_size
        candidates=sources.get(size,[])
        name=p.meta.get('source_filename_original','').lower()
        candidates=sorted(candidates,key=lambda c:(c.name.lower()!=name,len(str(c)),str(c)))
        selected=[]
        for candidate in candidates:
            if candidate.is_relative_to(p.root):continue
            if sha256(candidate)==p.meta['video_sha256']:
                selected.append(candidate)
        if not selected:
            rows.append({'project':str(p.root),'status':'sin_original_verificado',
                         'video_name':name,'embedded_size':size})
            continue
        chosen=selected[0]
        row={'project':str(p.root),'status':'apto_para_enlazar',
             'source_path':str(chosen),'source_candidates_same_hash':len(selected),
             'embedded_size':size,'embedded_will_be_removed':bool(remove_embedded)}
        if apply:
            p.bind_external(chosen,remove_embedded=remove_embedded)
            assert p.verify_input()==p.meta['video_sha256']
            assert p.verify_runs()['status']=='PASS'
            row['status']='enlazado_y_verificado'
        rows.append(row)
    return rows

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',required=True,help='Carpeta con proyectos anteriores')
    parser.add_argument('--video-root',required=True,help='Carpeta ORIGINAL de videos sin modificar')
    parser.add_argument('--apply',action='store_true',help='Reenlazar índices (sin borrar videos)')
    parser.add_argument('--remove-embedded',action='store_true',help='Eliminar copias locales verificadas')
    parser.add_argument('--confirm-remove',default='')
    args=parser.parse_args()
    if args.remove_embedded and (not args.apply or args.confirm_remove!='LIBERAR_COPIAS'):
        parser.error('Para liberar copias escribe --apply --remove-embedded --confirm-remove LIBERAR_COPIAS')
    result=inspect(args.workspace,args.video_root,args.apply,args.remove_embedded)
    print(json.dumps({'mode':'APLICADO' if args.apply else 'SIMULACION',
                      'videos_originales_modificados':False,'results':result},ensure_ascii=False,indent=2))
    return 0
if __name__=='__main__':sys.exit(main())
