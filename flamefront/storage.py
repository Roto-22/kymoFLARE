"""Proyectos portables, hashes, guardado atómico, revisiones y ejecuciones inmutables."""
from __future__ import annotations
from pathlib import Path
import hashlib,json,shutil,os,uuid,datetime
from .models import ProjectConfig
from . import __version__


def sha256(path,chunk=1<<20):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(chunk),b''):h.update(block)
    return h.hexdigest()

def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')

def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with open(temp,'w',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
            f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()

class Project:
    """Proyecto versionado: esquema 1 (video embebido) o 2 (fuente enlazada).

    Nunca crea caché persistente. El fichero de origen es de solo lectura.
    Una corrida conserva el SHA-256 del video, aun cuando este esté desconectado.
    """
    def __init__(self,root):
        self.root=Path(root).expanduser().resolve()
        if not (self.root/'project.json').is_file():raise FileNotFoundError(f'No existe proyecto {self.root}')
        self.meta=json.loads((self.root/'project.json').read_text(encoding='utf8'))
        if self.meta.get('schema_version') not in (1,2):raise ValueError('Versión de proyecto incompatible')
        self.config=ProjectConfig.from_dict(json.loads((self.root/'config.json').read_text(encoding='utf8')))

    @classmethod
    def create(cls,root,video,copy_video=False):
        """Por defecto enlaza el video externo; copy_video solo para legado/excepción explícita."""
        root=Path(root).expanduser().resolve();video=Path(video).expanduser().resolve()
        if not video.is_file():raise FileNotFoundError(video)
        if root==video.parent or root in video.parents:
            raise ValueError('La carpeta del proyecto no puede contener el video de origen')
        if root.exists() and any(root.iterdir()):raise FileExistsError(f'Carpeta destino no vacía: {root}')
        root.mkdir(parents=True,exist_ok=True)
        for folder in ('annotations','runs'):(root/folder).mkdir(exist_ok=True)
        digest=sha256(video)
        from .video import VideoSource
        with VideoSource(video) as v:
            g=ProjectConfig();g.geometry.frame_width=v.width;g.geometry.frame_height=v.height
            props={'frame_width':v.width,'frame_height':v.height,'frame_count_reported':v.frames,
                   'fps_nominal':v.fps,'timestamp_basis':'frame_index/fps_nominal (CFR supuesto)',
                   'video_size_bytes':video.stat().st_size}
        metadata={'project_id':str(uuid.uuid4()),'app_version_created':__version__,
                  'created_utc':utc(),'video_sha256':digest,'source_filename_original':video.name,
                  'video_metadata':props}
        if copy_video:
            (root/'input').mkdir(exist_ok=True)
            local=root/'input'/('video'+video.suffix.lower())
            shutil.copy2(video,local)
            if sha256(local)!=digest:raise IOError('La copia del video no coincide (SHA-256)')
            metadata.update(schema_version=1,video_relpath=str(local.relative_to(root)))
        else:
            metadata.update(schema_version=2,video_source=cls._external_info(root,video))
        atomic_json(root/'project.json',metadata)
        atomic_json(root/'config.json',g.to_dict())
        atomic_json(root/'annotations'/'overrides.json',{
            'schema_version':1,'anchors':{},'excluded_intervals':[], 'color_pick_locations':[]})
        (root/'annotations'/'events.jsonl').write_text(json.dumps({
            'timestamp_utc':utc(),'action':'project_created','video_sha256':digest,
            'video_mode':'embedded' if copy_video else 'external'},ensure_ascii=False)+'\n',encoding='utf8')
        return cls(root)

    @staticmethod
    def _external_info(root, video):
        video=Path(video).expanduser().resolve();root=Path(root).expanduser().resolve()
        if video==root or video.is_relative_to(root):
            raise ValueError('La fuente externa no puede estar dentro del proyecto')
        return {'mode':'external','absolute_path':str(video),
                'relative_to_project':os.path.relpath(str(video),str(root)),
                'size_bytes':video.stat().st_size}

    def _video_hints(self):
        if self.meta['schema_version']==1:
            rel=Path(self.meta['video_relpath'])
            if rel.is_absolute() or '..' in rel.parts:
                raise ValueError('Ruta embebida fuera del proyecto')
            return [self.root/rel]
        source=self.meta.get('video_source',{})
        if source.get('mode')!='external':raise ValueError('Fuente de video incompatible')
        paths=[]
        rel=source.get('relative_to_project')
        if rel: paths.append((self.root/rel).resolve())
        abs_path=source.get('absolute_path')
        if abs_path and Path(abs_path).is_absolute():paths.append(Path(abs_path).resolve())
        return list(dict.fromkeys(paths))

    @property
    def video(self):
        paths=self._video_hints()
        for path in paths:
            if path.is_file():return path
        if not paths:raise FileNotFoundError('Proyecto sin referencia de video')
        return paths[-1]

    def video_available(self):
        return any(p.is_file() for p in self._video_hints())

    def verify_input(self):
        if not self.video.is_file():
            raise FileNotFoundError('Video original no disponible. Reenlázalo desde el programa; '
                                    'los resultados históricos permanecen accesibles.')
        digest=sha256(self.video)
        if digest!=self.meta['video_sha256']:
            raise IOError('El archivo seleccionado NO coincide con el SHA-256 registrado. '
                          'No se reemplazará la fuente automáticamente.')
        return digest

    def bind_external(self, video, remove_embedded=False):
        """Reenlaza con verificación SHA. Puede convertir un proyecto legado sin copiar datos.

        La eliminación de copia embebida requiere petición explícita y fuente externa distinta.
        """
        src=Path(video).expanduser().resolve()
        if not src.is_file():raise FileNotFoundError(src)
        if src.is_relative_to(self.root):raise ValueError('Selecciona el video original fuera del proyecto')
        if sha256(src)!=self.meta['video_sha256']:
            raise IOError('SHA-256 diferente: selecciona el video original exacto')
        old=self.meta.copy();embedded=None
        if old['schema_version']==1:
            embedded=(self.root/old['video_relpath']).resolve()
            if not embedded.is_relative_to(self.root):raise ValueError('Video embebido fuera del proyecto')
            if embedded.is_file() and sha256(embedded)!=old['video_sha256']:
                raise IOError('Video embebido modificado: migración detenida')
        elif remove_embedded:
            raise ValueError('La fuente ya está enlazada; no hay copia legada por liberar')
        backup=self.root/'.migrations'
        backup.mkdir(exist_ok=True)
        prev=self.root/'project.json'
        digest=sha256(prev)
        copy=backup/f'project_{digest[:16]}.json'
        if not copy.exists():shutil.copy2(prev,copy)
        if sha256(copy)!=digest:raise IOError('Fallo copia de seguridad del índice')
        new=dict(old)
        new.pop('video_relpath',None)
        new['schema_version']=2
        new['video_source']=self._external_info(self.root,src)
        new['source_filename_original']=old.get('source_filename_original',src.name)
        new.setdefault('video_metadata',{})['video_size_bytes']=src.stat().st_size
        atomic_json(prev,new)
        self.meta=new
        self.verify_input()
        self.log('video_relinked',{'new_original_path':str(src),
                                  'legacy_embedded_copy_removed':bool(remove_embedded and embedded and embedded.exists())})
        if remove_embedded and embedded and embedded.is_file():
            if embedded.is_symlink():raise ValueError('No borrar copia enlazada simbólicamente')
            embedded.unlink()
            try:embedded.parent.rmdir()
            except OSError:pass
        return {'video':str(src),'copy_released':bool(remove_embedded and embedded),
                'video_sha256':self.meta['video_sha256']}

    def relink_video(self,video):
        return self.bind_external(video,remove_embedded=False)

    def save_config(self,details='edited_in_gui'):
        self.config.validate(False)
        atomic_json(self.root/'config.json',self.config.to_dict())
        self.log('config_updated',{'details':details})
    def annotations(self):
        return json.loads((self.root/'annotations'/'overrides.json').read_text(encoding='utf8'))
    def save_annotations(self,data,reason):
        if data.get('schema_version')!=1:raise ValueError('Versión anotación inválida')
        atomic_json(self.root/'annotations'/'overrides.json',data)
        self.log('annotation_updated',{'reason':reason})
    def log(self,action,details):
        with open(self.root/'annotations'/'events.jsonl','a',encoding='utf8') as f:
            f.write(json.dumps({'timestamp_utc':utc(),'action':action,**details},ensure_ascii=False)+'\n')
    def verify_runs(self):
        """Verifica corridas aun sin fuente online. No convierte desconexión en corrupción."""
        bad=[];checked=0
        source_available=self.video_available()
        if source_available:
            try:self.verify_input()
            except (OSError,ValueError) as exc:bad.append('Fuente de video modificada: '+str(exc))
        for folder in sorted((self.root/'runs').iterdir()):
            if not folder.is_dir() or folder.name.startswith('_incomplete_'):continue
            manifest=folder/'manifest.json'
            if not manifest.is_file():bad.append(f'{folder.name}: sin manifest');continue
            try:
                m=json.loads(manifest.read_text(encoding='utf8'))
                if m.get('video_sha256')!=self.meta['video_sha256']:
                    bad.append(f'{folder.name}: hash de video referido no coincide')
                for name,expected in m.get('files_sha256',{}).items():
                    child=(folder/name).resolve()
                    if not child.is_relative_to(folder.resolve()) or not child.is_file() or sha256(child)!=expected:
                        bad.append(f'{folder.name}: hash incorrecto {name}')
                checked+=1
            except Exception as e:bad.append(f'{folder.name}: error {e}')
        return {'runs_checked':checked,'errors':bad,'status':'PASS' if not bad else 'FAIL',
                'video_online':source_available,'note':'Corridas históricas verificables sin archivo fuente.'}

    def run_labels(self):
        path=self.root/'runs_index.json'
        if not path.exists():return {}
        payload=json.loads(path.read_text(encoding='utf8'))
        if payload.get('schema_version')!=1:raise ValueError('Índice de etiquetas incompatible')
        return dict(payload.get('labels',{}))

    def set_run_label(self,run_id,label):
        """Aliases stay OUTSIDE the sealed run so labels never invalidate hashes."""
        if not (self.root/'runs'/run_id/'manifest.json').is_file():
            raise FileNotFoundError(f'No existe ejecución terminada: {run_id}')
        label=str(label).strip()[:100]
        names=self.run_labels();names[run_id]=label
        atomic_json(self.root/'runs_index.json',{'schema_version':1,'labels':names})
        self.log('run_label_updated',{'run_id':run_id,'label':label})

    def list_runs(self):
        names=self.run_labels();out=[]
        for folder in sorted((self.root/'runs').iterdir(),reverse=True):
            if not folder.is_dir() or folder.name.startswith('_incomplete_'):continue
            if not (folder/'manifest.json').is_file():continue
            summary={}
            try:summary=json.loads((folder/'summary.json').read_text(encoding='utf8'))
            except Exception:pass
            out.append({'run_id':folder.name,'label':names.get(folder.name) or summary.get('run_label',''),
                        'path':folder,'n_accepted':summary.get('n_positions_accepted'),
                        'n_frames':summary.get('n_frames_decoded'),
                        'n_segments':summary.get('n_segments')})
        return out

    def new_run_path(self):
        existing=[f for f in (self.root/'runs').iterdir() if f.is_dir() and not f.name.startswith('_incomplete_')]
        number=len(existing)+1
        stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
        run_id=f'R{number:03d}_{stamp}_{uuid.uuid4().hex[:6]}'
        tmp=self.root/'runs'/('_incomplete_'+run_id)
        tmp.mkdir(parents=True,exist_ok=False)
        return tmp,self.root/'runs'/run_id

    def import_v3(self,old_json):
        p=Path(old_json);data=json.loads(p.read_text(encoding='utf8'))
        g=self.config.geometry;s=self.config.segmentation
        if 'roi_xywh' in data:g.roi_xywh=[int(v) for v in data['roi_xywh']]
        if 'axis_y_px' in data:g.axis_y_px=int(data['axis_y_px'])
        if 'tracking_band_half_height_px' in data:g.band_half_px=int(data['tracking_band_half_height_px'])
        if 'ruler_x_pixels' in data:g.ruler_x_px=[float(v) for v in data['ruler_x_pixels']]
        if 'ruler_cm' in data:g.ruler_cm=[float(v) for v in data['ruler_cm']]
        if 'direction' in data:g.direction=str(data['direction'])
        if 'red_threshold' in data:s.r_lo=int(data['red_threshold'])
        if 'green_threshold' in data:s.g_lo=int(data['green_threshold'])
        # NO asumir que las máscaras cromáticas se calibraron en v3.
        self.config.validate(False)
        self.save_config('importado_de_v3; HSV NO importado; revisar manualmente')
        self.log('import_v3',{'source_name':p.name,'source_sha256':sha256(p)})
