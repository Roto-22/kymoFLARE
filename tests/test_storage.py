import json
import pytest
from flamefront.storage import Project,sha256,atomic_json
from flamefront.models import ProjectConfig
from scripts.generar_demo import make_demo

def make_project(tmp_path):
    f=make_demo(tmp_path/'original.mp4',n=25)
    return Project.create(tmp_path/'project',f)

def test_external_source_can_disconnect_without_losing_run_index(tmp_path):
    p=make_project(tmp_path)
    (tmp_path/'original.mp4').unlink()
    assert not p.video_available()
    with pytest.raises(FileNotFoundError): p.verify_input()
    assert p.verify_runs()['status']=='PASS'

def test_video_mutation_detected(tmp_path):
    p=make_project(tmp_path)
    with open(p.video,'ab') as f:f.write(b'tampered')
    with pytest.raises(IOError):p.verify_input()

def test_schema_incompatible():
    with pytest.raises(ValueError):ProjectConfig.from_dict({'schema_version':99})

def test_annotation_audit(tmp_path):
    p=make_project(tmp_path)
    d=p.annotations();d['anchors']['3']={'type':'anchor','x_px':50}
    p.save_annotations(d,'test_anchor')
    assert p.annotations()['anchors']['3']['x_px']==50
    assert 'annotation_updated' in (p.root/'annotations'/'events.jsonl').read_text()

def test_reject_overwrite(tmp_path):
    make_project(tmp_path)
    with pytest.raises(FileExistsError):Project.create(tmp_path/'project',tmp_path/'original.mp4')
