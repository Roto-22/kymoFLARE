from pathlib import Path
import shutil, json
import pytest
from flamefront.storage import Project,sha256
from flamefront.campaign import Campaign
from flamefront.dataset import storage_report, dataset_export
from scripts.generar_demo import make_demo

def video(tmp_path):return make_demo(tmp_path/'original.mp4',n=25)

def test_linked_project_no_copy(tmp_path):
    v=video(tmp_path);p=Project.create(tmp_path/'project',v)
    assert p.meta['schema_version']==2
    assert p.video==v
    assert not list((p.root/'input').glob('*')) if (p.root/'input').exists() else True
    assert sha256(v)==p.verify_input()
    assert p.meta['video_sha256']==sha256(v)

def test_disconnection_and_relink(tmp_path):
    v=video(tmp_path);p=Project.create(tmp_path/'proj',v)
    v2=tmp_path/'new_location.mp4';v.rename(v2)
    assert not p.video_available()
    with pytest.raises(FileNotFoundError):p.verify_input()
    assert p.verify_runs()['status']=='PASS'
    p.relink_video(v2)
    assert p.video_available() and p.verify_input()==sha256(v2)

def test_relink_rejects_wrong_sha(tmp_path):
    v=video(tmp_path);p=Project.create(tmp_path/'proj',v)
    wrong=tmp_path/'wrong.mp4';wrong.write_bytes(b'wrong')
    old=sha256(p.root/'project.json')
    with pytest.raises(IOError):p.relink_video(wrong)
    assert sha256(p.root/'project.json')==old

def test_legacy_convert_and_release(tmp_path):
    v=video(tmp_path)
    p=Project.create(tmp_path/'old',v,copy_video=True)
    old=p.video
    assert old.is_file()
    before=sha256(old)
    p.bind_external(v,remove_embedded=True)
    assert p.meta['schema_version']==2
    assert p.verify_input()==before
    assert not old.exists()
    assert v.exists() and sha256(v)==before
    assert list((p.root/'.migrations').glob('project_*.json'))

def test_import_old_requires_original_without_duplicate(tmp_path):
    v=video(tmp_path)
    old=Project.create(tmp_path/'old',v,copy_video=True)
    c=Campaign.create(tmp_path/'camp','Campaña')
    s=c.add_specimen('Tornillo')
    with pytest.raises(ValueError):c.import_project(s,old.root)
    case=c.import_project(s,old.root,source_video=v)
    p=c.open_project(case)
    assert p.meta['schema_version']==2
    assert p.verify_input()==sha256(v)
    assert not any(x.is_file() for x in (p.root/'input').glob('*')) if (p.root/'input').exists() else True
    report=storage_report(c)
    assert report['video_bytes']==0
    assert report['offline_video_references']==[]

def test_campaign_two_cases_share_external_without_copy(tmp_path):
    v=video(tmp_path);c=Campaign.create(tmp_path/'camp','C')
    s=c.add_specimen('Material')
    one=c.add_video(s,v,'01');two=c.add_video(s,v,'02')
    assert c.project_path(one)!=c.project_path(two)
    assert not (c.project_path(one)/'input').exists()
    assert not (c.project_path(two)/'input').exists()
    report=storage_report(c)
    assert report['video_bytes']==0
    assert report['unique_video_count']==1
    assert report['duplicate_video_bytes']==0

def test_migration_cli(tmp_path):
    from scripts.enlazar_fuentes_v06 import inspect
    v=video(tmp_path)
    c=Campaign.create(tmp_path/'camp','C');sid=c.add_specimen('A')
    legacy=Project.create(tmp_path/'legacy',v,copy_video=True)
    dest=c.import_project(sid,legacy.root,source_video=v)
    # test legacy standalone in workspace itself
    rows=inspect(tmp_path/'legacy',tmp_path,apply=False,remove_embedded=False)
    assert any(x['status']=='apto_para_enlazar' for x in rows)
    rows=inspect(tmp_path/'legacy',tmp_path,apply=True,remove_embedded=True)
    assert any(x['status']=='enlazado_y_verificado' for x in rows)
    assert Project(tmp_path/'legacy').verify_input()==sha256(v)

def test_offline_export(tmp_path):
    v=video(tmp_path);c=Campaign.create(tmp_path/'camp','C')
    sid=c.add_specimen('A');cid=c.add_video(sid,v)
    v.rename(tmp_path/'moved.mp4')
    assert c.case_status(cid)=='sin_video_original'
    out=dataset_export(c)
    assert (out/'cases.csv').is_file()
