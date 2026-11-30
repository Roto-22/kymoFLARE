"""Exportación tabular reproducible y auditoría del espacio, sin modificar runs sellados.

Las tablas son derivadas e independientes: fuente de verdad permanece en projects/.
"""
from __future__ import annotations
import csv
import json
import shutil
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from .storage import sha256, atomic_json, utc
from .campaign import Campaign

TABLES = {
    'measurements.csv': 'positions.csv',
    'candidates.csv': 'candidates.csv',
    'segments_review.csv': 'segments.csv',
}
IDENTITY=('campaign_id','specimen_id','specimen','case_id','case','run_id','run_label','video_sha256')


def _write_csv(path, fields, rows):
    with open(path,'w',encoding='utf-8',newline='') as fh:
        writer=csv.DictWriter(fh,fieldnames=fields,extrasaction='ignore')
        writer.writeheader()
        for row in rows:writer.writerow(row)


def _concat_csv(out_path, records, input_name):
    """Dos lecturas stream; conservar union de columnas evitando cargar datos en memoria."""
    columns=[];seen=set()
    for item in records:
        source=item['folder']/input_name
        if not source.is_file():continue
        with open(source,newline='',encoding='utf-8') as f:
            reader=csv.reader(f)
            try:header=next(reader)
            except StopIteration:continue
        for k in header:
            if k not in seen and k not in IDENTITY:
                columns.append(k);seen.add(k)
    count=0
    with open(out_path,'w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=list(IDENTITY)+columns,extrasaction='ignore')
        writer.writeheader()
        for item in records:
            source=item['folder']/input_name
            if not source.is_file():continue
            with open(source,newline='',encoding='utf8') as source_file:
                for row in csv.DictReader(source_file):
                    data={k:item.get(k,'') for k in IDENTITY}
                    data.update(row)
                    writer.writerow(data)
                    count+=1
    return count


def dataset_export(campaign:Campaign, destination=None, verify=True):
    """Crea una exportación INMUTABLE E###_*; nunca altera proyectos ni corridas."""
    output_root=Path(destination or campaign.root/'exports').expanduser().resolve()
    if not output_root.is_relative_to(campaign.root):
        # Exportar a otra carpeta es válido; nunca dentro de un run sellado.
        if (campaign.root/'projects').resolve() in output_root.parents:
            raise ValueError('No exportar tablas dentro de projects/')
    if output_root==campaign.root or output_root.is_relative_to((campaign.root/'projects').resolve()):
        raise ValueError('Destino de exportación inválido')
    output_root.mkdir(parents=True,exist_ok=True)
    prior=[p for p in output_root.iterdir() if p.is_dir() and p.name.startswith('E') and p.name[1:4].isdigit()]
    no=max([int(x.name[1:4]) for x in prior],default=0)+1
    tag=f'E{no:03d}_{datetime.now(timezone.utc):%Y%m%d-%H%M%S}_{uuid.uuid4().hex[:5]}'
    stage=output_root/f'.incoming_{tag}'
    final=output_root/tag
    stage.mkdir(exist_ok=False)
    cases=[];runs=[];records=[]
    try:
        for sp in campaign.samples:
            for case in sp['cases']:
                proj=campaign.open_project(case['case_id'])
                if verify:
                    if proj.video_available():proj.verify_input()
                    check=proj.verify_runs()
                    if check['status']!='PASS':
                        raise IOError(f'Corridas inválidas: {sp["label"]} / {case["label"]}: {check["errors"]}')
                source=proj.meta
                status=campaign.case_status(case['case_id'])
                cases.append({'campaign_id':campaign.index['campaign_id'],
                    'specimen_id':sp['specimen_id'],'specimen':sp['label'],
                    'case_id':case['case_id'],'case':case['label'],
                    'status':status,'video_sha256':source['video_sha256'],
                    'video_name':source.get('source_filename_original',''),
                    'video_size_bytes':proj.meta.get('video_metadata',{}).get('video_size_bytes',''),
                    'video_available':proj.video_available(),
                    'video_mode':'external' if proj.meta.get('schema_version')==2 else 'embedded',
                    'project_relpath':proj.root.relative_to(campaign.root).as_posix(),
                    'fps_nominal':source.get('video_metadata',{}).get('fps_nominal',''),
                    'frame_width':source.get('video_metadata',{}).get('frame_width',''),
                    'frame_height':source.get('video_metadata',{}).get('frame_height',''),
                    'n_runs':len(proj.list_runs())})
                for run in proj.list_runs():
                    folder=run['path']
                    summary=json.loads((folder/'summary.json').read_text(encoding='utf8')) if (folder/'summary.json').is_file() else {}
                    label=run['label']
                    row={'campaign_id':campaign.index['campaign_id'],'specimen_id':sp['specimen_id'],
                         'specimen':sp['label'],'case_id':case['case_id'],'case':case['label'],
                         'run_id':run['run_id'],'run_label':label,'video_sha256':source['video_sha256'],
                         'run_relpath':folder.relative_to(campaign.root).as_posix(),
                         'run_utc':summary.get('run_utc',''),
                         'n_frames_decoded':summary.get('n_frames_decoded',''),
                         'n_positions_accepted':summary.get('n_positions_accepted',''),
                         'fraction_accepted':summary.get('fraction_accepted',''),
                         'n_segments':summary.get('n_segments',''),
                         'n_ambiguous':summary.get('n_ambiguous',''),
                         'px_per_cm':summary.get('px_per_cm',''),
                         'qualifier':summary.get('qualifier','')}
                    runs.append(row)
                    records.append(dict(row,folder=folder))
        _write_csv(stage/'cases.csv', list(cases[0]) if cases else ['campaign_id','specimen_id','specimen','case_id','case','status'],cases)
        _write_csv(stage/'runs.csv', list(runs[0]) if runs else list(IDENTITY)+['run_relpath'],runs)
        sizes={}
        for source_name,output_name in TABLES.items():
            sizes[output_name]=_concat_csv(stage/output_name,records,source_name)
        (stage/'README.txt').write_text(
            'kymoFLARE — Exportación tabular de campaña\n'
            'Cada fila conserva identificadores de muestra, ensayo y corrida, SHA-256 del video y parámetros históricos.\n'
            'NO INCLUYE videos ni kymogramas: están en projects/, no duplicados aquí.\n'
            'positions.csv: mediciones ópticas; sin selección automática de velocidad basal.\n'
            'Los tramos sin detección y los segmentos discontinuos no se interpolan.\n'
            'Los valores numéricos NO representan por sí solos una velocidad física validada.\n'
            'Formato CSV UTF-8, decimal punto, delimitador coma.\n',encoding='utf8')
        hashed={f.name:sha256(f) for f in stage.iterdir() if f.is_file()}
        atomic_json(stage/'manifest.json',{'schema_version':1,'export_id':tag,
            'generated_utc':utc(),'campaign_id':campaign.index['campaign_id'],
            'source_campaign_index_sha256':sha256(campaign.root/'campaign.json'),
            'n_cases':len(cases),'n_runs':len(runs),'row_counts':sizes,
            'files_sha256':hashed,'source_runs_modified':False})
        stage.rename(final)
        (output_root/'ULTIMA_EXPORTACION.txt').write_text(tag+'\n',encoding='utf8')
        return final
    except Exception:
        shutil.rmtree(stage,ignore_errors=True)
        raise


def storage_report(campaign:Campaign):
    """Reporta espacio dentro de campaña y fuentes externas SIN contarlas como copias."""
    projects_total=0;embedded_bytes=0;derived_total=0;files_count=0
    videos=defaultdict(list);cases=[];offline=[]
    for sp in campaign.samples:
        for case in sp['cases']:
            path=campaign.project_path(case['case_id'])
            if not path.is_dir():continue
            case_bytes=0;case_video=0
            for f in path.rglob('*'):
                if not f.is_file() or f.is_symlink():continue
                n=f.stat().st_size;files_count+=1;case_bytes+=n
                if f.parent==path/'input':embedded_bytes+=n;case_video+=n
                else:derived_total+=n
            projects_total+=case_bytes
            project=campaign.open_project(case['case_id'])
            if not project.video_available():offline.append({'specimen':sp['label'],'case':case['label']})
            videos[project.meta['video_sha256']].append({'specimen':sp['label'],'case':case['label'],
                'case_id':case['case_id'],'size_bytes':project.meta.get('video_metadata',{}).get('video_size_bytes',0),
                'mode':'linked' if project.meta['schema_version']==2 else 'embedded'})
            cases.append({'specimen':sp['label'],'case':case['label'],'case_id':case['case_id'],
                          'bytes':case_bytes,'embedded_bytes':case_video,
                          'run_count':len(project.list_runs())})
    duplicates=[]
    for hash_,group in videos.items():
        embedded=[v for v in group if v['mode']=='embedded']
        if len(group)>1:
            duplicates.append({'sha256':hash_,'copies':len(group),
                'extra_bytes':sum(v['size_bytes'] for v in embedded[1:]),'cases':group})
    return {'campaign':campaign.index['title'],'active_case_count':len(cases),
            'unique_video_count':len(videos),'video_files':sum(c['embedded_bytes']>0 for c in cases),
            'video_bytes':embedded_bytes,'other_case_bytes':derived_total,
            'active_projects_bytes':projects_total,'file_count':files_count,
            'duplicate_video_bytes':sum(d['extra_bytes'] for d in duplicates),
            'duplicate_groups':duplicates,'cases':sorted(cases,key=lambda c:-c['bytes']),
            'offline_video_references':offline,
            'note':'Video enlazado no cuenta como espacio del proyecto. Las fuentes externas son de solo lectura.'}
