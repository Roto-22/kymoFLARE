"""Campañas portables: agrupación de proyectos existentes SIN alterar datos científicos.

Los proyectos siguen siendo unidades autónomas con un vídeo y corridas inmutables.
El índice de campaña contiene únicamente referencias relativas y nombres de muestra.
"""
from __future__ import annotations
import copy
import re
import shutil
import unicodedata
import uuid
from pathlib import Path
from .storage import Project, atomic_json, sha256, utc

SCHEMA = 2


def slug(label: str) -> str:
    name = unicodedata.normalize('NFKD', str(label)).encode('ascii', 'ignore').decode('ascii')
    name = re.sub(r'[^a-zA-Z0-9_-]+', '_', name).strip('._-').lower()
    return (name[:45] or 'sin_nombre')


def _contained(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts or not rel.parts:
        raise ValueError('Ruta de caso inválida en campaña')
    absolute = (root / rel).resolve()
    if not absolute.is_relative_to(root.resolve()):
        raise ValueError('Ruta de caso sale de campaña')
    return absolute


class Campaign:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        path = self.root / 'campaign.json'
        if not path.is_file():
            raise FileNotFoundError(f'No existe campaign.json en {self.root}')
        import json
        self.index = json.loads(path.read_text(encoding='utf8'))
        version = self.index.get('schema_version')
        if version not in (1, SCHEMA):
            raise ValueError(f'Esquema de campaña incompatible: {version}')
        if version == 1:
            self._migrate_legacy_index()
        self.index.setdefault('trash', [])
        self.index.setdefault('updated_utc', self.index.get('created_utc', utc()))
        for specimen in self.index.get('specimens', []):
            for case in specimen.get('cases', []):
                _contained(self.root, case['relative_project'])

    @classmethod
    def create(cls, root, label: str):
        root = Path(root).expanduser().resolve()
        if root.exists() and any(root.iterdir()):
            raise FileExistsError('La carpeta de campaña debe estar vacía')
        root.mkdir(parents=True, exist_ok=True)
        (root / 'projects').mkdir(exist_ok=True)
        atomic_json(root / 'campaign.json', {
            'schema_version': SCHEMA, 'campaign_id': str(uuid.uuid4()),
            'title': str(label).strip()[:160], 'created_utc': utc(), 'specimens': [],
            'notes': 'Cada ensayo conserva sus datos y el SHA-256 del video ORIGINAL enlazado; no se duplican videos.',
            'trash': [], 'updated_utc': utc(), 'schema_notes': 'Esquema 2, corridas históricas conservadas.'
        })
        return cls(root)

    def _save(self):
        self.index['updated_utc'] = utc()
        atomic_json(self.root / 'campaign.json', self.index)

    def _migrate_legacy_index(self):
        """Migración solo de índice: copias de respaldo, sin tocar runs ni vídeos."""
        original = self.root / 'campaign.json'
        # La lectura y validación de paths ya ocurrió; ahora comprobar estructura.
        if not isinstance(self.index.get('specimens'), list):
            raise ValueError('Campaña v1 sin lista de muestras')
        for specimen in self.index['specimens']:
            if not isinstance(specimen.get('cases'), list):
                raise ValueError('Muestra histórica mal formada')
            for case in specimen['cases']:
                _contained(self.root, case['relative_project'])
        backup_dir = self.root / '.migrations'
        backup_dir.mkdir(parents=True, exist_ok=True)
        digest = sha256(original)
        backup = backup_dir / f'campaign_v1_{digest[:16]}.json'
        if not backup.exists():
            shutil.copy2(original, backup)
        if sha256(original) != sha256(backup):
            raise IOError('La copia de seguridad de campaña no coincide')
        self.index['schema_version'] = SCHEMA
        self.index['trash'] = []
        self.index['updated_utc'] = utc()
        self.index['migration'] = {'from_schema':1,'original_sha256':digest,
                                   'backup':backup.relative_to(self.root).as_posix(),
                                   'migrated_utc':utc(),
                                   'runs_rewritten':False}
        self._save()


    @property
    def samples(self):
        return copy.deepcopy(self.index['specimens'])

    def specimen(self, specimen_id):
        for item in self.index['specimens']:
            if item['specimen_id'] == specimen_id:
                return item
        raise KeyError(f'Muestra desconocida: {specimen_id}')

    def case(self, case_id):
        for sp in self.index['specimens']:
            for case in sp['cases']:
                if case['case_id'] == case_id:
                    return sp, case
        raise KeyError(f'Caso desconocido: {case_id}')

    def project_path(self, case_id):
        _, case = self.case(case_id)
        return _contained(self.root, case['relative_project'])

    def open_project(self, case_id):
        return Project(self.project_path(case_id))

    def add_specimen(self, label: str):
        label = str(label).strip()
        if not label:
            raise ValueError('Introduce nombre de muestra')
        identifier = uuid.uuid4().hex[:10]
        item = {'specimen_id': identifier, 'label': label[:160], 'cases': []}
        self.index['specimens'].append(item)
        self._save()
        return identifier

    def _target(self, sp, case_name):
        name = slug(case_name)
        base = self.root / 'projects' / f"{slug(sp['label'])}_{sp['specimen_id']}"
        target = base / f'{name}_{uuid.uuid4().hex[:8]}'
        return target

    def _register(self, sp, name, target, video_name, origin):
        project=Project(target)
        if project.meta['schema_version']==2 and project.video.is_file():
            meta=dict(project.meta)
            meta['video_source']=Project._external_info(target,project.video)
            atomic_json(target/'project.json',meta)
        Project(target).verify_input()
        item = {
            'case_id': uuid.uuid4().hex[:12],
            'label': str(name).strip()[:160],
            'relative_project': target.relative_to(self.root).as_posix(),
            'source_filename': str(video_name),
            'imported_utc': utc(), 'origin': origin,
        }
        sp['cases'].append(item)
        self._save()
        return item['case_id']

    def add_video(self, specimen_id, video_path, name=None):
        sp = self.specimen(specimen_id)
        video = Path(video_path).expanduser().resolve()
        if not video.is_file(): raise FileNotFoundError(video)
        name = str(name or video.stem).strip()
        if not name: raise ValueError('Nombre de ensayo vacío')
        target = self._target(sp, name)
        tmp = target.with_name('.incoming_' + uuid.uuid4().hex)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            project = Project.create(tmp, video)
            project.verify_input()
            tmp.rename(target)
            return self._register(sp, name, target, video.name, 'video_imported')
        finally:
            if tmp.exists(): shutil.rmtree(tmp)

    def import_project(self, specimen_id, project_root, name=None, source_video=None):
        """Importa resultados SIN video embebido; si legado, requiere fuente externa comprobada."""
        sp=self.specimen(specimen_id)
        source=Project(project_root)
        if source.meta['schema_version']==1:
            if source_video is None:
                raise ValueError('Proyecto antiguo con video embebido: selecciona el original '
                                 'mediante source_video; no se copiará el archivo')
            video=Path(source_video).expanduser().resolve()
        else:
            video=Path(source_video).expanduser().resolve() if source_video else source.video
        if video.is_relative_to(source.root):
            raise ValueError('Selecciona el archivo original EXTERNO al proyecto antiguo, no su copia input/video')
        if not video.is_file() or sha256(video)!=source.meta['video_sha256']:
            raise IOError('No se puede importar: fuente original ausente o hash distinto')
        verification=source.verify_runs()
        if verification['status']!='PASS':
            raise IOError('Resultados anteriores no íntegros: '+str(verification['errors']))
        name=str(name or source.meta.get('source_filename_original',source.root.name)).strip()
        if not name:raise ValueError('Nombre de ensayo vacío')
        target=self._target(sp,Path(name).stem)
        tmp=target.with_name('.incoming_'+uuid.uuid4().hex)
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.is_relative_to(source.root):raise ValueError('No importar proyecto dentro de sí mismo')
        try:
            # El video antiguo en input/ NO se importa; el resto de datos queda intacto.
            shutil.copytree(source.root,tmp,symlinks=False,
                ignore=lambda folder,names: ['input'] if Path(folder).resolve()==source.root and 'input' in names else [])
            new_meta=dict(source.meta)
            new_meta.pop('video_relpath',None)
            new_meta['schema_version']=2
            new_meta['video_source']=Project._external_info(tmp,video)
            from .storage import atomic_json
            atomic_json(tmp/'project.json',new_meta)
            if Project(tmp).verify_input()!=source.meta['video_sha256']:
                raise IOError('SHA-256 de video enlazado distinto')
            assert Project(tmp).verify_runs()['status']=='PASS'
            tmp.rename(target)
            # Reescribir pista relativa después del cambio de ubicación; mantiene absoluto.
            proj=Project(target)
            meta=dict(proj.meta)
            meta['video_source']=Project._external_info(target,video)
            atomic_json(target/'project.json',meta)
            return self._register(sp,name,target,video.name,'project_imported_linked')
        finally:
            if tmp.exists():shutil.rmtree(tmp)

    def case_status(self, case_id):
        p = self.project_path(case_id)
        if not (p/'project.json').is_file(): return 'falta_proyecto'
        try:
            project = Project(p)
            if not project.video_available():return 'sin_video_original'
            complete = project.list_runs()
            if complete:
                # La existencia de una corrida no implica que cubra la configuración
                # actualmente editada. Mostrar explícitamente el estado desactualizado.
                import json
                run_dir = complete[0]['path']
                try:
                    old_cfg=json.loads((run_dir/'config_snapshot.json').read_text(encoding='utf8'))
                    old_ann=json.loads((run_dir/'annotations_snapshot.json').read_text(encoding='utf8'))
                    current_cfg=json.loads((p/'config.json').read_text(encoding='utf8'))
                    current_ann=project.annotations()
                    return 'analizado' if old_cfg==current_cfg and old_ann==current_ann else 'requiere_reanalisis'
                except (OSError,ValueError,KeyError):
                    return 'requiere_reanalisis' 
            if any(x.name.startswith('_incomplete_') for x in (p/'runs').iterdir() if x.is_dir()):
                return 'incompleto'
            try:
                project.config.validate(calibrated=True)
            except ValueError:
                return 'pendiente_calibracion'
            return 'configurado'
        except (ValueError, KeyError, FileNotFoundError, OSError):
            return 'error'

    def copy_configuration(self, source_case_id, target_case_ids, scope='color_tracking'):
        """No copia anotaciones ni corridas; registra procedencia.
        'full' exige mismas dimensiones; incluso así la geometría debe revisarse.
        """
        if scope not in ('color', 'color_tracking', 'full'):
            raise ValueError('Alcance de perfil no reconocido')
        source = self.open_project(source_case_id)
        source_hash = sha256(source.root / 'config.json')
        results = []
        for target_id in list(dict.fromkeys(target_case_ids)):
            if target_id == source_case_id: continue
            target = self.open_project(target_id)
            src, dst = source.config, target.config
            if scope == 'full':
                if (src.geometry.frame_width, src.geometry.frame_height) != (
                    dst.geometry.frame_width, dst.geometry.frame_height):
                    raise ValueError(f'Dimensiones incompatibles para geometría: {target_id}')
            # Atomic validation before updating a target
            candidate = copy.deepcopy(dst)
            candidate.segmentation = copy.deepcopy(src.segmentation)
            if scope in ('color_tracking', 'full'):
                candidate.tracking = copy.deepcopy(src.tracking)
            if scope == 'full':
                candidate.geometry = copy.deepcopy(src.geometry)
            candidate.validate(False)
            # Copia recuperable de parámetros PREVIOS (fuera de corridas selladas).
            history = target.root / 'config_history'
            history.mkdir(exist_ok=True)
            old_hash = sha256(target.root / 'config.json')
            old_path = history / f'antes_perfil_{old_hash[:14]}.json'
            if not old_path.exists():
                shutil.copy2(target.root / 'config.json', old_path)
            target.config = candidate
            target.save_config(f'perfil_compartido:{scope}; origen:{source_case_id}; sha256:{source_hash}')
            target.log('config_profile_copied', {'source_case_id': source_case_id,
                       'source_config_sha256': source_hash, 'scope': scope,
                       'calibration_requires_visual_review': scope == 'full'})
            results.append(target_id)
        return results

    # ------ Gestión reversible: nunca se reescriben runs sellados ------
    def rename_specimen(self, specimen_id, label):
        new_name = str(label).strip()
        if not new_name:
            raise ValueError('El nombre de la muestra no puede estar vacío')
        specimen = self.specimen(specimen_id)
        old = specimen['label']
        specimen['label'] = new_name[:160]
        self._save()
        return {'before':old,'after':specimen['label'],'paths_unchanged':True}

    def rename_case(self, case_id, label):
        new_name = str(label).strip()
        if not new_name:
            raise ValueError('El nombre del ensayo no puede estar vacío')
        _, case = self.case(case_id)
        old = case['label']
        case['label'] = new_name[:160]
        self._save()
        return {'before':old,'after':case['label'],'paths_unchanged':True}

    def archive_specimen(self, specimen_id):
        for idx, sp in enumerate(self.index['specimens']):
            if sp['specimen_id'] != specimen_id:
                continue
            # papelera lógica: permanece en disco y es restaurable.
            payload = copy.deepcopy(sp)
            entry_id=uuid.uuid4().hex
            self.index.setdefault('trash', []).append({
                'trash_id':entry_id,'kind':'specimen','archived_utc':utc(),
                'specimen':payload})
            self.index['specimens'].pop(idx)
            self._save()
            return entry_id
        raise KeyError('No existe la muestra seleccionada')

    def archive_case(self, case_id):
        for sp in self.index['specimens']:
            for idx,case in enumerate(sp['cases']):
                if case['case_id'] != case_id:
                    continue
                entry_id=uuid.uuid4().hex
                self.index.setdefault('trash', []).append({
                    'trash_id':entry_id,'kind':'case','archived_utc':utc(),
                    'specimen_id':sp['specimen_id'],'case':copy.deepcopy(case)})
                sp['cases'].pop(idx)
                self._save()
                return entry_id
        raise KeyError('No existe el ensayo seleccionado')

    def trash_items(self):
        return copy.deepcopy(self.index.get('trash',[]))

    def restore(self, trash_id):
        for i,entry in enumerate(self.index.get('trash',[])):
            if entry['trash_id'] != trash_id:continue
            if entry['kind']=='specimen':
                obj=copy.deepcopy(entry['specimen'])
                if any(sp['specimen_id']==obj['specimen_id'] for sp in self.index['specimens']):
                    raise ValueError('La muestra ya existe: restablecimiento bloqueado')
                for case in obj['cases']:
                    if not _contained(self.root,case['relative_project']).exists():
                        raise FileNotFoundError('No se puede restaurar; proyecto físico ausente')
                self.index['specimens'].append(obj)
            elif entry['kind']=='case':
                sp=self.specimen(entry['specimen_id'])
                obj=copy.deepcopy(entry['case'])
                if any(c['case_id']==obj['case_id'] for c in sp['cases']):
                    raise ValueError('El ensayo ya existe')
                if not _contained(self.root,obj['relative_project']).exists():
                    raise FileNotFoundError('No se puede restaurar; proyecto físico ausente')
                sp['cases'].append(obj)
            else:raise ValueError('Tipo de elemento archivado desconocido')
            self.index['trash'].pop(i)
            self._save()
            return True
        raise KeyError('No hay elemento con ese identificador en papelera')

    def purge_trash(self, trash_id, confirmation):
        """Borrado físico EXPLÍCITO; rechaza rutas referenciadas y symlinks."""
        if confirmation != 'ELIMINAR DEFINITIVAMENTE':
            raise ValueError('Escribe exactamente ELIMINAR DEFINITIVAMENTE')
        entry=next((e for e in self.index.get('trash',[]) if e['trash_id']==trash_id),None)
        if not entry:raise KeyError('Elemento no encontrado en papelera')
        cases=(entry['specimen']['cases'] if entry['kind']=='specimen' else [entry['case']])
        other_entries=[]
        for sp in self.index['specimens']:other_entries.extend(sp['cases'])
        for e in self.index['trash']:
            if e['trash_id'] == trash_id:continue
            other_entries.extend(e['specimen']['cases'] if e['kind']=='specimen' else [e['case']])
        active_paths={str(_contained(self.root,c['relative_project'])) for c in other_entries}
        deletion=[]
        for c in cases:
            path=_contained(self.root,c['relative_project'])
            allowed=(self.root/'projects').resolve()
            if not path.is_relative_to(allowed) or path==allowed:
                raise ValueError('Ruta de borrado fuera de projects/')
            if str(path) in active_paths:
                raise ValueError('Proyecto aún referenciado en otro registro')
            if path.is_symlink() or any(child.is_symlink() for child in path.rglob('*')):
                raise ValueError('Proyecto contiene enlaces simbólicos')
            deletion.append(path)
        # Evita quitar registros si una eliminación falla: la papelera sigue conteniendo metadata.
        for path in deletion:
            if path.exists():shutil.rmtree(path)
        self.index['trash']=[e for e in self.index['trash'] if e['trash_id']!=trash_id]
        self._save()
        return len(deletion)
