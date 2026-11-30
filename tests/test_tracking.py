import numpy as np
from flamefront.models import Geometry, TrackConfig
from flamefront.tracking import track_series

def q(x,area=100):return {'x_px':float(x),'area_px2':int(area),'cx_px':float(x),'cy_px':50.,'bbox':[int(x),40,10,10]}

def setup():return Geometry(roi_xywh=[0,0,500,100],axis_y_px=50,band_half_px=12,direction='right'),TrackConfig(gate_px=20,max_gap_frames=4,boundary_margin_px=0)

def test_spark_advanced_rejected():
    g,t=setup();cs=[[q(30+2*i),q(180+2*i,300)] for i in range(30)]
    rows=track_series(cs,30,g,t)
    assert rows[-1]['x_tracked_px']<100
    assert rows[10]['x_largest_px']>180

def test_large_jump_without_near_component_rejected():
    g,t=setup();cs=[[q(30+2*i)] for i in range(5)]+[[q(240)] for _ in range(9)]
    rows=track_series(cs,30,g,t)
    assert np.isnan(rows[5]['x_tracked_px'])
    assert np.isnan(rows[5]['x_tracked_px'])
    assert all(rows[k]['segment_id'] != rows[4]['segment_id'] for k in range(6,len(rows)) if rows[k]['segment_id'] is not None)

def test_manual_anchor_restores_after_gap():
    g,t=setup();cs=[[q(20+2*i)] for i in range(4)]+[[] for _ in range(8)]+[[q(200+2*i)] for i in range(5)]
    rows=track_series(cs,30,g,t,overrides={'12':{'type':'anchor','x_px':200}})
    assert rows[12]['status']=='ancla_manual'
    assert np.isfinite(rows[13]['x_tracked_px'])

def test_exclusion_never_interpolated():
    g,t=setup();cs=[[q(40+2*i)] for i in range(10)]
    rows=track_series(cs,30,g,t,exclusions=[[3,4]])
    assert all(np.isnan(rows[i]['x_tracked_px']) for i in (3,4))
    assert not np.isfinite(rows[5]['x_tracked_px']) or rows[5]['segment_id'] != rows[2]['segment_id']

def test_direction_left_ignition_side():
    g,t=setup();g.direction='left'
    cs=[[q(350-i),q(30+i,200)] for i in range(10)]
    rows=track_series(cs,30,g,t)
    assert rows[1]['x_tracked_px']>300
