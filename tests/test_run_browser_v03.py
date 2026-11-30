"""Historical run compatibility, aliases, immutable audit trails."""
import json
import pytest
from flamefront.storage import Project,sha256
from flamefront.processing import process_project
from scripts.generar_demo import make_demo


def make_project(tmp_path):
    video=make_demo(tmp_path/'clip.mp4',n=24)
    proj=Project.create(tmp_path/'proj',video)
    g=proj.config.geometry
    g.roi_xywh=[0,10,320,150];g.axis_y_px=80
    g.ruler_x_px=[20,120];g.ruler_cm=[0,10]
    proj.save_config()
    return proj


def test_short_run_id_label_and_hash_integrity(tmp_path):
    project=make_project(tmp_path)
    dest,summary=process_project(project,make_plots=False,run_label='Tornillo | HSV revisado')
    assert dest.name.startswith('R001_')
    assert summary['run_label']=='Tornillo | HSV revisado'
    assert project.verify_runs()['status']=='PASS'
    original=sha256(dest/'manifest.json')
    project.set_run_label(dest.name,'Tornillo final — comprobar')
    assert project.verify_runs()['status']=='PASS'
    assert sha256(dest/'manifest.json')==original
    assert project.list_runs()[0]['label']=='Tornillo final — comprobar'
    assert (project.root/'runs_index.json').exists()


def test_previously_named_runs_remain_available(tmp_path):
    p=make_project(tmp_path)
    folder=p.root/'runs'/'2026-11-29T17-19-30+00-00_70f9e8c0'
    folder.mkdir()
    (folder/'summary.json').write_text(json.dumps({'n_positions_accepted':5,'n_frames_decoded':10}),encoding='utf8')
    (folder/'manifest.json').write_text(json.dumps({'video_sha256':p.verify_input(),'files_sha256':{}}),encoding='utf8')
    assert p.list_runs()[0]['run_id']==folder.name
    p.set_run_label(folder.name,'Anterior v0.2')
    assert p.list_runs()[0]['label']=='Anterior v0.2'
    assert p.verify_runs()['status']=='PASS'


def test_run_alias_rejects_missing_run(tmp_path):
    p=make_project(tmp_path)
    with pytest.raises(FileNotFoundError):p.set_run_label('fake','X')


def test_no_silent_overwrite_and_consecutive_run_numbers(tmp_path):
    p=make_project(tmp_path)
    first,_=process_project(p,make_plots=False)
    second,_=process_project(p,make_plots=False)
    assert first.name.startswith('R001_')
    assert second.name.startswith('R002_')
    assert first.exists() and second.exists()
    assert p.verify_runs()['status']=='PASS'
