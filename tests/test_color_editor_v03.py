"""v0.3: auditable virtual/real samples and color-plane geometry."""
import copy
import json
import numpy as np
import cv2
from flamefront.models import SegConfig, Geometry
from flamefront.color_samples import (
    add_sample,remove_sample,sync_samples,map_coords,map_to_bgr,
    nearest_sample,bgr_to_hsv,suggest_rgb_from_positive_samples)
from flamefront.visualization import rg_distribution,hsv_distribution


def ann():return {'schema_version':1,'anchors':{},'excluded_intervals':[], 'color_pick_locations':[]}


def test_real_pixel_sample_stored_as_bgr_and_frame():
    s=SegConfig();a=ann()
    sample=add_sample(s,a,'positive',[20,123,231],'video_pixel',12,42,51)
    assert s.positive_colors_bgr==[[20,123,231]]
    assert (sample['frame_index'],sample['x_px'],sample['y_px'])==(12,42,51)
    assert sample['sample_id']
    assert bgr_to_hsv([20,123,231])==cv2.cvtColor(np.uint8([[[20,123,231]]]),cv2.COLOR_BGR2HSV)[0,0].tolist()


def test_virtual_hsv_roundtrip_and_no_fake_video_coordinates():
    s=SegConfig();a=ann()
    bgr=map_to_bgr('hsv',230,150,third=211)
    assert bgr is not None
    item=add_sample(s,a,'positive',bgr,'hsv_map')
    assert item['frame_index'] is None and item['x_px'] is None
    x,y=map_coords('hsv',bgr)
    assert abs(x-230)<=3 and abs(y-150)<=3


def test_virtual_rg_roundtrip_and_blue_parameter():
    color=map_to_bgr('rg',340,165,third=17)
    assert color[0]==17
    x,y=map_coords('rg',color)
    assert abs(x-340)<=2 and abs(y-165)<=2


def test_click_outside_color_plot_does_not_create_value():
    for mode in ('hsv','rg'):
        assert map_to_bgr(mode,0,0) is None
        assert map_to_bgr(mode,720,355) is None


def test_selective_deletion_preserves_duplicate_colors_and_other_group():
    s=SegConfig();a=ann()
    i1=add_sample(s,a,'positive',[0,55,200],'hsv_map')
    i2=add_sample(s,a,'background',[0,55,200],'video_pixel',3,25,80)
    i3=add_sample(s,a,'positive',[0,55,200],'rg_map')
    assert remove_sample(s,a,i3['sample_id'])
    assert s.positive_colors_bgr==[[0,55,200]]
    assert s.background_colors_bgr==[[0,55,200]]
    assert not remove_sample(s,a,i3['sample_id'])
    assert remove_sample(s,a,i1['sample_id'])
    assert a['color_pick_locations'][0]['sample_id']==i2['sample_id']


def test_right_click_nearest_sample():
    s=SegConfig();a=ann()
    a1=add_sample(s,a,'positive',[45,165,240],'video_pixel',2,90,40)
    add_sample(s,a,'background',[255,5,1],'rg_map')
    x,y=map_coords('hsv',a1['bgr'])
    assert nearest_sample(s,a,'hsv',x+2,y+3)==a1['sample_id']
    assert nearest_sample(s,a,'hsv',0,0) is None


def test_legacy_migration_preserves_color_order_and_old_locations():
    s=SegConfig(positive_colors_bgr=[[10,20,30],[10,20,30]],background_colors_bgr=[[30,20,10]])
    a=ann();a['color_pick_locations']=[{'kind':'positive','frame_index':4,'x_px':60,'y_px':70,'bgr':[10,20,30]},
                                      {'kind':'background','frame_index':5,'x_px':50,'y_px':40,'bgr':[30,20,10]},
                                      {'kind':'positive','frame_index':7,'x_px':90,'y_px':91,'bgr':[10,20,30]}]
    result=sync_samples(s,a)
    assert [x['kind'] for x in result]==['positive','positive','background']
    assert [x['frame_index'] for x in result]==[4,7,5]
    original=[x['sample_id'] for x in result]
    assert original==[x['sample_id'] for x in sync_samples(s,a)]
    assert all(original)


def test_legacy_mismatched_data_not_spoofed_as_measured():
    s=SegConfig(positive_colors_bgr=[[3,22,140]])
    a=ann();a['color_pick_locations']=[{'kind':'positive','frame_index':27,'x_px':100,'y_px':200,'bgr':[9,9,9]}]
    result=sync_samples(s,a)
    assert result[0]['source']=='legacy_unlocated'
    assert result[0]['frame_index'] is None


def test_rgb_suggestion_does_not_modify_hsv_or_use_negative_as_positive():
    s=SegConfig()
    s.positive_colors_bgr=[[20,90,180],[15,100,220]]
    s.background_colors_bgr=[[255,255,255]]
    before=(s.h_lo,s.h_hi,s.s_lo,s.v_lo)
    suggest_rgb_from_positive_samples(s)
    assert (s.h_lo,s.h_hi,s.s_lo,s.v_lo)==before
    assert s.r_lo<=180 and s.g_lo<=90 and s.b_hi>=20


def test_maps_render_same_size_for_unset_geometry():
    frame=np.zeros((120,260,3),dtype=np.uint8)
    frame[40:70,80:120]=(20,110,220)
    s=SegConfig();g=Geometry()
    hsv=hsv_distribution(frame,s,g);rg=rg_distribution(frame,s,g)
    assert hsv.shape==rg.shape==(355,720,3)
    assert not np.array_equal(hsv,rg)


def test_render_virtual_positive_and_negative_on_two_maps():
    frame=np.zeros((100,240,3),dtype=np.uint8)
    s=SegConfig(positive_colors_bgr=[[0,100,255]],background_colors_bgr=[[220,120,0]])
    g=Geometry()
    assert hsv_distribution(frame,s,g).shape==(355,720,3)
    assert rg_distribution(frame,s,g).shape==(355,720,3)
