"""Public schema 2: do not duplicate videos, never carry annotations across cases."""
from pathlib import Path
import pytest
from scripts.generar_demo import make_demo
from flamefront.campaign import Campaign
from flamefront.storage import Project, sha256


def test_campaign_has_portable_index_and_external_videos(tmp_path):
    src=make_demo(tmp_path/'original.mp4',n=24)
    campaign=Campaign.create(tmp_path/'campaign','Demo científica')
    sid=campaign.add_specimen('Material A')
    first=campaign.add_video(sid,src,'Réplica 1')
    second=campaign.add_video(sid,src,'Réplica 2')
    reopened=Campaign(campaign.root)
    assert reopened.index['schema_version']==2
    assert len(reopened.samples)==1
    assert len(reopened.samples[0]['cases'])==2
    for cid in [first,second]:
        proj=reopened.open_project(cid)
        assert proj.verify_input()==sha256(src)
        assert proj.meta['schema_version']==2
        assert not (proj.root/'input').exists()


def test_config_copy_does_not_copy_manual_corrections(tmp_path):
    src=make_demo(tmp_path/'original.mp4',n=24)
    campaign=Campaign.create(tmp_path/'campaign','C')
    sid=campaign.add_specimen('M')
    a=campaign.add_video(sid,src,'a');b=campaign.add_video(sid,src,'b')
    source=campaign.open_project(a)
    override=source.annotations()
    override['excluded_intervals']=[[0.2,0.4]]
    source.save_annotations(override,'test')
    campaign.copy_configuration(a,[b],scope='color_tracking')
    target=campaign.open_project(b)
    assert target.annotations()['excluded_intervals']==[]
    assert target.meta['video_sha256']==sha256(src)
