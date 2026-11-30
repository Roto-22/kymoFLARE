"""Regresion numerica: Lab optimizado reproduce distancias originales.

Conservar como test de referencia independiente del codigo optimizado.
"""
import numpy as np
import cv2
import pytest
from flamefront.segmentation import _exclude_background_lab, _background_lab


def legacy_exclusion(frame,foreground,colors,tol):
    if not colors or not tol:return foreground
    lab=cv2.cvtColor(frame,cv2.COLOR_BGR2LAB).astype(np.int32)
    raw=np.asarray(colors,dtype=np.uint8).reshape(-1,1,3)
    refs=cv2.cvtColor(raw,cv2.COLOR_BGR2LAB).astype(np.int32).reshape(-1,3)
    out=foreground.copy()
    for ref in refs:
        d=np.sqrt(np.sum((lab-ref)**2,axis=2,dtype=np.int32))
        out &= d>tol
    return out


@pytest.mark.parametrize('nrefs',[0,1,3,8])
@pytest.mark.parametrize('tol',[0,0.5,9.3,18,30,100])
def test_lab_exact_parity(nrefs,tol):
    rng=np.random.default_rng(2026+nrefs)
    frame=rng.integers(0,256,(91,147,3),dtype=np.uint8)
    foreground=rng.random((91,147))>.55
    colors=rng.integers(0,256,(nrefs,3),dtype=np.uint8).tolist()
    original=legacy_exclusion(frame,foreground,colors,tol)
    optimized=_exclude_background_lab(frame,foreground,colors,tol)
    assert np.array_equal(original,optimized)
    assert optimized.dtype==foreground.dtype


def test_background_lab_cache_uses_immutable_key():
    a=((0,0,255),(200,170,10))
    assert _background_lab(a) is _background_lab(a)
    assert np.array_equal(_background_lab(a),_background_lab(tuple(a)))
