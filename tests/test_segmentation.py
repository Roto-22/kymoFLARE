import cv2,numpy as np,pytest
from flamefront.models import SegConfig,Geometry,TrackConfig,ProjectConfig
from flamefront.segmentation import color_mask,components,tracking_rect,suggest_from_positive_samples

def frame():
    f=np.zeros((100,200,3),np.uint8)
    cv2.rectangle(f,(20,40),(70,60),(0,160,240),-1)
    cv2.circle(f,(50,48),5,(250,250,250),-1)
    cv2.rectangle(f,(125,40),(170,60),(140,140,140),-1)
    return f

def test_hsv_flame_not_gray():
    s=SegConfig(mode='hsv');m=color_mask(frame(),s)
    assert m[42,30]>0 and m[45,150]==0

def test_rgb_mask():
    s=SegConfig(mode='rgb',r_lo=200,g_lo=100,b_hi=170)
    m=color_mask(frame(),s)
    assert m[43,30]>0 and m[45,150]==0

def test_hybrid_white_only_attached():
    f=frame();cv2.circle(f,(185,15),5,(255,255,255),-1)
    s=SegConfig(mode='hybrid');m=color_mask(f,s)
    assert m[48,50]>0 and m[15,185]==0

def test_hue_wraparound_red():
    hsv=np.zeros((20,20,3),np.uint8);hsv[:]=(179,220,230)
    f=cv2.cvtColor(hsv,cv2.COLOR_HSV2BGR)
    m=color_mask(f,SegConfig(mode='hsv',h_lo=172,h_hi=8))
    assert m[10,10]==255

def test_background_color_reject():
    s=SegConfig(mode='hsv',background_colors_bgr=[[0,160,240]],background_lab_tolerance=10)
    m=color_mask(frame(),s);assert m[42,30]==0

def test_components_only_band():
    g=Geometry(roi_xywh=[10,36,160,30],axis_y_px=49,band_half_px=12,direction='right')
    s=SegConfig(mode='hsv');cs=components(color_mask(frame(),s),g,TrackConfig(min_component_area_px=5))
    assert len(cs)>0 and cs[0]['x_px']>60

def test_bad_roi_rejected():
    c=ProjectConfig();c.geometry.roi_xywh=[10,10,500,30];c.geometry.axis_y_px=15
    c.geometry.frame_width=200;c.geometry.frame_height=100
    with pytest.raises(ValueError):c.validate()

def test_missing_scale_rejected():
    c=ProjectConfig();c.geometry.roi_xywh=[10,10,20,20];c.geometry.axis_y_px=15
    with pytest.raises(ValueError):c.validate(calibrated=True)

def test_propose_hue_from_samples():
    p=SegConfig(positive_colors_bgr=[[0,110,240],[0,170,250]])
    suggest_from_positive_samples(p)
    assert p.v_lo<220
