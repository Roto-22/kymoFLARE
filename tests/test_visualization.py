"""Pruebas de la nueva interacción: misma coordenada x, recorte y muestras.
No requieren PySide6 (la GUI se valida en Ubuntu).
"""
import numpy as np
import cv2
from flamefront.models import SegConfig,Geometry
from flamefront.visualization import (band_view,compare_rgb_hsv_band,
    hsv_distribution,sample_swatches,add_sample_markers)


def model():
    f=np.zeros((160,370,3),np.uint8)
    f[:]=(25,30,40)
    cv2.rectangle(f,(70,62),(140,83),(5,160,245),-1)
    cv2.rectangle(f,(240,62),(280,83),(240,240,240),-1)
    g=Geometry(roi_xywh=[40,40,300,80],axis_y_px=70,band_half_px=16,
               frame_width=370,frame_height=160)
    return f,g,SegConfig()


def test_band_preserves_same_x():
    img,g,c=model()
    strip,rect=compare_rgb_hsv_band(img,c,g)
    assert rect==(40,54,300,33)
    assert strip.shape[1]==300  # never left-right halves
    assert strip.shape[0]>=2*110
    # La posición x de la llama se conserva en ambas filas
    rowh=strip.shape[0]//2
    assert np.mean(strip[28:rowh,30:90]) != np.mean(strip[28:rowh,0:30])


def test_without_calibration_uses_middle_band():
    f=np.zeros((100,200,3),np.uint8)
    g=Geometry(frame_width=200,frame_height=100)
    assert band_view(f,g)[0]==0
    assert band_view(f,g)[2]==200


def test_hue_map_color_picks_and_limits():
    img,g,c=model()
    c.positive_colors_bgr=[[6,150,240],[20,210,245]]
    c.background_colors_bgr=[[30,30,30]]
    h=hsv_distribution(img,c,g)
    sw=sample_swatches(c)
    assert h.shape==(355,720,3)
    assert sw.shape==(128,720,3)
    assert np.count_nonzero(h)>0


def test_sample_marker_only_when_frame_matches():
    img,g,c=model(); sample=[dict(kind='positive',frame_index=5,x_px=95,y_px=70,bgr=[5,160,245])]
    assert np.array_equal(add_sample_markers(img,sample,4),img)
    assert not np.array_equal(add_sample_markers(img,sample,5),img)


def test_rgb_hsv_view_changes_with_params():
    img,g,c=model()
    b,_=compare_rgb_hsv_band(img,c,g)
    c.h_lo=45;c.h_hi=75
    a,_=compare_rgb_hsv_band(img,c,g)
    assert not np.array_equal(a,b)


def test_no_image_mutation():
    img,g,c=model(); prior=img.copy()
    compare_rgb_hsv_band(img,c,g)
    hsv_distribution(img,c,g)
    assert np.array_equal(img,prior)


def test_hue_wrapping():
    img,g,c=model()
    c.h_lo=172;c.h_hi=8
    assert hsv_distribution(img,c,g).shape==(355,720,3)


def test_small_frame_does_not_crash():
    img=np.zeros((24,36,3),np.uint8)
    g=Geometry()
    out,rect=compare_rgb_hsv_band(img,SegConfig(),g)
    assert out.shape[1]==36
