"""CLI sin interfaz: reproducibilidad y verificación de archivos."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from .storage import Project
from .processing import process_project
from . import __version__


def main(argv=None):
    p=argparse.ArgumentParser(description=f'kymoFLARE v{__version__} | análisis óptico auditable')
    sub=p.add_subparsers(dest='command',required=True)
    x=sub.add_parser('init',help='Crear proyecto con video externo enlazado y SHA-256, sin copiar el archivo')
    x.add_argument('--video',required=True);x.add_argument('--project',required=True)
    x.add_argument('--import-v3',help='JSON aprobado de la calibración v3')
    x=sub.add_parser('run',help='Analizar en modo sin interfaz con calibración ya verificada')
    x.add_argument('--project',required=True);x.add_argument('--no-plots',action='store_true')
    x.add_argument('--label',default='',help='Etiqueta legible de corrida (sin alterar manifest)')
    x=sub.add_parser('verify',help='Comprobar integridad de video y configuración')
    x.add_argument('--project',required=True)
    x=sub.add_parser('import-v3',help='Importar geometría desde un JSON v3 (NO importa HSV)')
    x.add_argument('--project',required=True);x.add_argument('--config',required=True)
    args=p.parse_args(argv)
    if args.command=='init':
        proj=Project.create(args.project,args.video)
        if args.import_v3:proj.import_v3(args.import_v3)
        print(json.dumps({'project':str(proj.root),'video_sha256':proj.verify_input()},indent=2))
    elif args.command=='run':
        proj=Project(args.project)
        dest,res=process_project(proj,progress=lambda i,n:print(f'\\r{i}/{n} fotogramas',end='',flush=True),
                                  make_plots=not args.no_plots,run_label=args.label)
        if args.label:proj.set_run_label(dest.name,args.label)
        print('\n'+json.dumps({'run':str(dest),'summary':res},ensure_ascii=False,indent=2))
    elif args.command=='verify':
        proj=Project(args.project);proj.config.validate(calibrated=False)
        report=proj.verify_runs()
        if proj.video_available():proj.verify_input()
        print(json.dumps({'status':report['status'],'video_sha256':proj.meta['video_sha256'],
                'video_online':proj.video_available(),
                'px_per_cm':proj.config.geometry.px_per_cm(),'runs':report},ensure_ascii=False,indent=2))
        if report['status']=='FAIL':raise SystemExit(2)
    elif args.command=='import-v3':
        proj=Project(args.project);proj.import_v3(args.config)
        print('Importación geométrica realizada. REVISA HSV antes de analizar.')

if __name__=='__main__':main()
