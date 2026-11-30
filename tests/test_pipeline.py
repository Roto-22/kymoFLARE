import cv2,numpy as np,csv,json,math,pytest
from flamefront.storage import Project,sha256
from flamefront.processing import process_project
from scripts.generar_demo import make_demo

def valid_project(tmp_path):
    f=make_demo(tmp_path/'demo.mp4',n=70)
    p=Project.create(tmp_path/'project',f)
    g=p.config.geometry;g.roi_xywh=[40,168,552,58];g.axis_y_px=193;g.band_half_px=20
    g.ruler_x_px=[60,160];g.ruler_cm=[0.,10.];g.direction='right'
    p.save_config('test');return p

def test_end_to_end_exports_and_qc(tmp_path):
    p=valid_project(tmp_path)
    run,s=process_project(p)
    assert run.exists();assert s['n_frames_decoded']==70
    assert (run/'measurements.csv').exists() and (run/'candidates.csv').exists()
    assert (run/'kymogram.png').exists() and (run/'visual_control.jpg').exists()
    with open(run/'measurements.csv') as f:rows=list(csv.DictReader(f))
    assert len(rows)==70
    assert sum(row['accepted_for_position']=='True' for row in rows)>30
    assert (run/'manifest.json').exists()
    assert p.verify_runs()['status']=='PASS'

def test_two_runs_immutable(tmp_path):
    p=valid_project(tmp_path)
    first,_=process_project(p,make_plots=False);h=sha256(first/'measurements.csv')
    second,_=process_project(p,make_plots=False)
    assert first!=second and h==sha256(first/'measurements.csv')

def test_calibration_required_no_results(tmp_path):
    f=make_demo(tmp_path/'raw.mp4',n=20)
    p=Project.create(tmp_path/'p',f)
    with pytest.raises(ValueError):process_project(p,make_plots=False)
    assert not list((p.root/'runs').iterdir())

def test_failed_processing_carries_record(tmp_path):
    p=valid_project(tmp_path)
    with pytest.raises(InterruptedError):process_project(p,cancel=lambda:True)
    failures=list((p.root/'runs').glob('_incomplete_*'))
    assert len(failures)==1 and (failures[0]/'FAILED.json').exists()


def test_output_mutation_detected(tmp_path):
    p=valid_project(tmp_path)
    run,_=process_project(p,make_plots=False)
    assert p.verify_runs()['status']=='PASS'
    with open(run/'measurements.csv','a',encoding='utf8') as f:f.write('tampered\n')
    assert p.verify_runs()['status']=='FAIL'
