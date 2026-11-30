"""Modelos y reglas de validez. JSON guarda valores físicos explícitos, nunca supuestos implícitos."""
from __future__ import annotations
from dataclasses import dataclass, asdict, field
from typing import Literal

@dataclass
class SegConfig:
    mode: Literal['rgb','hsv','hybrid']='hybrid'
    h_lo: int=0
    h_hi: int=35    # H OpenCV: 0..179
    s_lo: int=65
    v_lo: int=95
    r_lo: int=165
    g_lo: int=70
    b_hi: int=220
    attach_white: bool=True
    white_v_lo: int=228
    white_s_hi: int=85
    white_attach_radius: int=11
    opening: int=1   # 1 = no apertura; 3/5 opcional
    closing: int=1
    min_component_area_px: int=18
    background_lab_tolerance: float=0.0 # 0 = desactivado
    background_colors_bgr: list[list[int]]=field(default_factory=list)
    positive_colors_bgr: list[list[int]]=field(default_factory=list)

@dataclass
class Geometry:
    roi_xywh: list[int] | None=None
    axis_y_px: int | None=None
    band_half_px: int=12
    ruler_x_px: list[float] | None=None
    ruler_cm: list[float]=field(default_factory=lambda:[10.,20.])
    direction: Literal['left','right']='right'
    frame_width: int | None=None
    frame_height: int | None=None

    def px_per_cm(self):
        if not self.ruler_x_px or len(self.ruler_x_px)!=2: return None
        dx=abs(self.ruler_x_px[1]-self.ruler_x_px[0]);dc=abs(self.ruler_cm[1]-self.ruler_cm[0])
        return dx/dc if dx>1e-6 and dc>1e-9 else None

@dataclass
class TrackConfig:
    gate_px: float=35.0
    max_gap_frames: int=7
    speed_history_frames: int=8
    min_component_area_px: int=18
    front_quantile: float=.03 # extreme fraction of component, more robust than max pixel
    candidate_cap: int=20
    ambiguity_gap_px: float=12.0
    boundary_margin_px: int=5

@dataclass
class ProjectConfig:
    schema_version: int=1
    segmentation: SegConfig=field(default_factory=SegConfig)
    geometry: Geometry=field(default_factory=Geometry)
    tracking: TrackConfig=field(default_factory=TrackConfig)
    keyframes: list[int]=field(default_factory=list)

    def to_dict(self): return asdict(self)
    @classmethod
    def from_dict(cls, d):
        if int(d.get('schema_version',-1))!=1:
            raise ValueError('schema_version incompatible: no convertir silenciosamente')
        return cls(schema_version=1,segmentation=SegConfig(**d.get('segmentation',{})),
                   geometry=Geometry(**d.get('geometry',{})),
                   tracking=TrackConfig(**d.get('tracking',{})),
                   keyframes=[int(x) for x in d.get('keyframes',[])])

    def validate(self, calibrated=False):
        s,g,t=self.segmentation,self.geometry,self.tracking
        for value,limit,name in [(s.h_lo,179,'h_lo'),(s.h_hi,179,'h_hi'),(s.s_lo,255,'s_lo'),
                                 (s.v_lo,255,'v_lo'),(s.r_lo,255,'r_lo'),(s.g_lo,255,'g_lo'),
                                 (s.b_hi,255,'b_hi'),(s.white_v_lo,255,'white_v_lo'),
                                 (s.white_s_hi,255,'white_s_hi')]:
            if not 0<=value<=limit:raise ValueError(f'{name} fuera de rango')
        if s.mode not in ('rgb','hsv','hybrid'):raise ValueError('modo desconocido')
        if s.opening not in (1,3,5,7) or s.closing not in (1,3,5,7):raise ValueError('kernel inválido')
        if s.white_attach_radius<1 or s.white_attach_radius>101:raise ValueError('radio blanco inválido')
        if g.direction not in ('left','right'):raise ValueError('dirección inválida')
        if t.gate_px<=0 or t.max_gap_frames<0 or not 0<t.front_quantile<.25:
            raise ValueError('configuración seguimiento inválida')
        if calibrated and (not g.roi_xywh or g.axis_y_px is None or not g.px_per_cm()):
            raise ValueError('Falta ROI, eje o escala válida; análisis métrico bloqueado')
        if g.roi_xywh:
            x,y,w,h=g.roi_xywh
            if min(x,y)<0 or min(w,h)<=0: raise ValueError('ROI inválida')
            if g.frame_width and x+w>g.frame_width:raise ValueError('ROI excede ancho')
            if g.frame_height and y+h>g.frame_height:raise ValueError('ROI excede alto')
            if g.axis_y_px is not None and not y<=g.axis_y_px<y+h:raise ValueError('Eje fuera de ROI')
        if g.band_half_px<1:raise ValueError('semiancho inválido')
        if g.ruler_x_px and len(g.ruler_x_px)!=2:raise ValueError('regla requiere dos marcas')
        return True
