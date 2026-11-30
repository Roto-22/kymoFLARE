"""Editor de máscara y seguimiento óptico (PySide6).

No ejecuta código al importarse; solo main() inicia la interfaz.
La revisión muestra candidatos del fotograma, no una trayectoria anticipada.
"""
from __future__ import annotations
import os,sys,math,json,copy,webbrowser,time
from pathlib import Path
import cv2,numpy as np
from PySide6.QtCore import Qt,Signal,QThread,QTimer,QUrl,QRectF,QLocale,QSize,QPointF
from PySide6.QtGui import QPixmap,QImage,QDesktopServices,QPainter,QColor,QBrush,QIcon,QPolygonF,QShortcut,QKeySequence
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QHBoxLayout,QVBoxLayout,
    QGridLayout,QFormLayout,QGroupBox,QPushButton,QSpinBox,QDoubleSpinBox,QComboBox,
    QCheckBox,QSlider,QScrollArea,QFileDialog,QInputDialog,QMessageBox,QProgressBar,
    QSplitter,QTextEdit,QStackedWidget,QTabWidget,QTreeWidget,QTreeWidgetItem,QLineEdit,QAbstractItemView,QAbstractButton,QToolButton,QDockWidget,QSizePolicy,QStyle,QDialog,QDialogButtonBox,QListWidget,QListWidgetItem)
from .models import SegConfig
from .video import VideoSource
from .storage import Project
from .campaign import Campaign
from .dataset import dataset_export, storage_report
from .segmentation import color_mask,components,overlay,suggest_from_positive_samples
from .processing import process_project
from .visualization import compare_rgb_hsv_band,hsv_distribution,sample_swatches,add_sample_markers,rg_distribution
from .color_samples import (sync_samples,add_sample,remove_sample,nearest_sample,
    map_to_bgr,bgr_to_rgb,bgr_to_hsv,suggest_rgb_from_positive_samples)

def kymoflare_workspace():
    """Directorio de campañas de la instalación actual; no usa rutas históricas."""
    root = Path(os.environ.get('KYMOFLARE_HOME', str(Path.home() / 'kymoFLARE'))).expanduser()
    return str(root / 'workspace')


class ScrollSafeSpinBox(QSpinBox):
    """La rueda desplaza el panel, no altera accidentalmente la calibración."""
    def wheelEvent(self,event):event.ignore()

class ScrollSafeDoubleSpinBox(QDoubleSpinBox):
    def wheelEvent(self,event):event.ignore()

class ScrollSafeComboBox(QComboBox):
    def wheelEvent(self,event):event.ignore()

class ScrollSafeSlider(QSlider):
    def wheelEvent(self,event):event.ignore()

class ImagePanel(QLabel):
    """Vista ampliable dentro de la misma ventana. El clic retorna píxel del video.

    Rueda: zoom alrededor del cursor. Botón central + arrastrar: desplazamiento.
    La correspondencia geométrica está expresada en coordenadas fuente, sin depender
    del tamaño visible ni del modo de ampliación de la ventana.
    """
    clicked=Signal(int,int)
    rightClicked=Signal(int,int)
    hovered=Signal(int,int)
    zoomChanged=Signal(int)
    def __init__(self,placeholder):
        super().__init__(placeholder)
        self._placeholder=placeholder
        self.setMinimumSize(180,150)
        self.setStyleSheet('background:#20272d; color:#e3e8ed; border:1px solid #5e6870;')
        self._orig=None;self._source_rect=None;self.zoom=1.;self.pan_x=0.;self.pan_y=0.
        self._drag_origin=None;self.setMouseTracking(True)
    def show_bgr(self,img,source_rect=None):
        rgb=cv2.cvtColor(img,cv2.COLOR_BGR2RGB)
        h,w=rgb.shape[:2]
        q=QImage(rgb.data,w,h,3*w,QImage.Format_RGB888).copy()
        self._orig=QPixmap.fromImage(q)
        self._source_rect=source_rect or (0,0,w,h)
        self.update()
    def geometry_img(self):
        if self._orig is None:return None
        w,h=self._orig.width(),self._orig.height()
        if w<=0 or h<=0:return None
        scale=min(self.width()/w,self.height()/h)*self.zoom
        return ((self.width()-w*scale)/2+self.pan_x,
                (self.height()-h*scale)/2+self.pan_y,scale)
    def pixel_at(self,pos):
        geo=self.geometry_img()
        if geo is None:return None
        dx,dy,scale=geo
        u=(pos.x()-dx)/scale;v=(pos.y()-dy)/scale
        if not 0<=u<self._orig.width() or not 0<=v<self._orig.height():return None
        x0,y0,w,h=self._source_rect
        return (int(x0+u/self._orig.width()*w),int(y0+v/self._orig.height()*h))
    def set_zoom(self,value):
        self.zoom=max(1.,min(8.,float(value)))
        if self.zoom<=1.:self.pan_x=self.pan_y=0.
        self.update()
    def reset_view(self):self.zoom=1.;self.pan_x=self.pan_y=0.;self.update()
    def paintEvent(self,event):
        # draw image ourselves so clicks remain correct after zoom/pan
        if self._orig is None:
            super().paintEvent(event);return
        painter=QPainter(self)
        painter.fillRect(self.rect(),QColor('#20272d'))
        geo=self.geometry_img()
        if geo:
            x,y,z=geo
            painter.setRenderHint(QPainter.SmoothPixmapTransform,True)
            painter.drawPixmap(QRectF(x,y,self._orig.width()*z,self._orig.height()*z),self._orig,
                               QRectF(0,0,self._orig.width(),self._orig.height()))
        painter.end()
    def wheelEvent(self,event):
        if self._orig is None:return super().wheelEvent(event)
        before=self.geometry_img();cursor=event.position()
        if before is None:return
        x,y,s=before
        uu=(cursor.x()-x)/s;vv=(cursor.y()-y)/s
        delta=event.angleDelta().y()
        if not delta:return
        factor=1.2 if delta>0 else 1/1.2
        self.zoom=max(1.,min(8.,self.zoom*factor))
        news=min(self.width()/self._orig.width(),self.height()/self._orig.height())*self.zoom
        self.pan_x=cursor.x()-uu*news-(self.width()-self._orig.width()*news)/2
        self.pan_y=cursor.y()-vv*news-(self.height()-self._orig.height()*news)/2
        if self.zoom==1.:self.pan_x=self.pan_y=0.
        self.update();self.zoomChanged.emit(int(round(self.zoom*100)));event.accept()
    def mousePressEvent(self,event):
        if event.button()==Qt.MiddleButton:
            self._drag_origin=(float(event.position().x()),float(event.position().y()),self.pan_x,self.pan_y)
            event.accept();return
        if event.button()==Qt.LeftButton:
            pt=self.pixel_at(event.position())
            if pt is not None:self.clicked.emit(*pt)
            event.accept();return
        if event.button()==Qt.RightButton:
            pt=self.pixel_at(event.position())
            if pt is not None:self.rightClicked.emit(*pt)
            event.accept();return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        point=self.pixel_at(event.position())
        if point is not None:self.hovered.emit(*point)
        if self._drag_origin is None:return super().mouseMoveEvent(event)
        x,y,px,py=self._drag_origin
        self.pan_x=px+event.position().x()-x
        self.pan_y=py+event.position().y()-y
        self.update();event.accept()
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MiddleButton:self._drag_origin=None;event.accept();return
        super().mouseReleaseEvent(event)

class Worker(QThread):
    progress=Signal(int,int)
    succeeded=Signal(str,object)
    failed=Signal(str)
    def __init__(self,project,run_label=''):
        super().__init__();self.project_root=str(project.root);self.abort=False
        self.run_label=str(run_label)[:100]
    def run(self):
        try:
            dest,summary=process_project(Project(self.project_root),progress=lambda i,n:self.progress.emit(i,n),
                                 cancel=lambda:self.abort,run_label=self.run_label)
            self.succeeded.emit(str(dest),summary)
        except Exception as e:self.failed.emit(f'{type(e).__name__}: {e}')

def media_icon(kind: str) -> QIcon:
    """Iconos vectoriales consistentes: |◀◀, ◀◀, |◀, ◀, ▶/‖, ▶|, ▶▶, ▶▶|."""
    pm=QPixmap(64,64);pm.fill(Qt.transparent);pm.setDevicePixelRatio(2)
    painter=QPainter(pm);painter.setRenderHint(QPainter.Antialiasing,True)
    painter.setPen(Qt.NoPen);painter.setBrush(QColor('#23526a'))
    def tri(x,direction):
        p=QPolygonF([QPointF(x-4,10),QPointF(x-4,22),QPointF(x+5,16)]) if direction=='right' else \
            QPolygonF([QPointF(x+4,10),QPointF(x+4,22),QPointF(x-5,16)])
        painter.drawPolygon(p)
    if kind=='begin':
        painter.drawRect(3,9,2,14);tri(12,'left');tri(21,'left')
    elif kind=='back10':tri(11,'left');tri(21,'left')
    elif kind=='stepback':painter.drawRect(6,9,2,14);tri(17,'left')
    elif kind=='reverse':tri(16,'left')
    elif kind=='play':tri(16,'right')
    elif kind=='pause':painter.drawRect(10,10,4,12);painter.drawRect(18,10,4,12)
    elif kind=='stepnext':tri(15,'right');painter.drawRect(25,9,2,14)
    elif kind=='next10':tri(11,'right');tri(21,'right')
    elif kind=='end':tri(10,'right');tri(19,'right');painter.drawRect(27,9,2,14)
    painter.end()
    return QIcon(pm)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('kymoFLARE 0.1-beta — Optical front analysis')
        self.resize(1460,870)
        self.project=None;self.video=None;self.frame_idx=0;self.frame_bgr=None
        self.pick_mode=None;self.picked=[];self.cache={};self.worker=None;self.updating=False
        self.last_run=None;self._view_frames={};self._pick_visuals=[];self._kf_signature=None
        self.play_direction=1;self.playback_speed=1.0;self._shortcuts=[];self.busy=False
        self.campaign=None;self.current_case_id=None
        self._preview_signature=None;self._last_maps_at=0.;self._last_maps_frame=None
        self.timer=QTimer(self);self.timer.timeout.connect(self.step_forward)
        self.debounce=QTimer(self);self.debounce.setSingleShot(True);self.debounce.timeout.connect(self.refresh)
        self.auto_save=QTimer(self);self.auto_save.setSingleShot(True);self.auto_save.timeout.connect(self.save_settings)
        self.tree_refresh_timer=QTimer(self);self.tree_refresh_timer.setSingleShot(True)
        self.tree_refresh_timer.timeout.connect(self.refresh_campaign_tree)
        self.construct()
        self.setup_shortcuts()
    def construct(self):
        root=QWidget();self.setCentralWidget(root);outer=QVBoxLayout(root)
        toolbar=QHBoxLayout();outer.addLayout(toolbar)
        for text_,fn_ in [('Nueva campaña',self.new_campaign),('Abrir campaña',self.open_campaign)]:
            btn_=QPushButton(text_);btn_.clicked.connect(fn_);toolbar.addWidget(btn_)
        explorer_button=QPushButton('☰ Explorador')
        explorer_button.setToolTip('Volver a mostrar el explorador de campaña aunque se haya cerrado')
        explorer_button.clicked.connect(lambda:self.campaign_dock.show())
        toolbar.addWidget(explorer_button)

        for name,fn in [('Nuevo proyecto',self.new_project),('Abrir proyecto',self.open_project),
                        ('Importar calibración v3',self.import_v3),('Guardar configuración',self.save_settings),
                        ('Abrir carpeta de proyecto',self.open_project_folder)]:
            b=QPushButton(name);b.clicked.connect(fn);toolbar.addWidget(b)
            if not hasattr(self,'project_actions'):self.project_actions=[]
            self.project_actions.append(b)
        help_button=QPushButton('Atajos / Ayuda (F1)')
        help_button.clicked.connect(self.show_shortcuts)
        toolbar.addWidget(help_button)
        toolbar.addStretch()
        self.path_label=QLabel('Sin proyecto');self.path_label.setMaximumWidth(235);self.path_label.setToolTip('Ruta del proyecto actual');toolbar.addWidget(self.path_label)
        splitter=QSplitter(Qt.Horizontal);outer.addWidget(splitter,1)
        right=QWidget();r=QVBoxLayout(right);splitter.addWidget(right)
        viewsbar=QHBoxLayout();r.addLayout(viewsbar)
        viewsbar.addWidget(QLabel('Vista principal:'))
        self.view_choice=ScrollSafeComboBox();self.view_choice.addItems([
            'Cuatro paneles','Original ampliada','Candidatos de banda ampliados',
            'Comparación RGB/HSV ampliada','Máscara activa ampliada'])
        self.view_choice.currentIndexChanged.connect(self.change_view)
        viewsbar.addWidget(self.view_choice,1)
        viewsbar.addWidget(QLabel('Zoom:'))
        self.zoom_slider=ScrollSafeSlider(Qt.Horizontal);self.zoom_slider.setRange(100,800)
        self.zoom_slider.setValue(100);self.zoom_slider.setMaximumWidth(175)
        self.zoom_slider.valueChanged.connect(self.change_zoom)
        viewsbar.addWidget(self.zoom_slider)
        self.zoom_reset=QPushButton('Ajustar vista');self.zoom_reset.clicked.connect(self.reset_zoom)
        viewsbar.addWidget(self.zoom_reset)
        self.views=QStackedWidget();r.addWidget(self.views,3)
        gridwrap=QWidget();grid=QGridLayout(gridwrap);self.views.addWidget(gridwrap)
        self.original=ImagePanel('VIDEO ORIGINAL — clic para calibrar');self.original.clicked.connect(self.image_clicked)
        self.mask_panel=ImagePanel('MÁSCARA ACTUAL')
        self.overlay_panel=ImagePanel('DETECCIÓN: banda, candidatos, ROI');self.overlay_panel.clicked.connect(self.image_clicked)
        self.rgb_panel=ImagePanel('COMPARACIÓN RGB / HSV SOBRE LA MISMA BANDA')
        for widget,title,row,col in [(self.original,'Original (clic aquí)',0,0),
                                    (self.mask_panel,'Máscara activa',0,1),
                                    (self.overlay_panel,'Candidatos y banda',1,0),
                                    (self.rgb_panel,'RGB arriba / HSV abajo, misma coordenada x',1,1)]:
            box=QGroupBox(title);b=QVBoxLayout(box);b.addWidget(widget);grid.addWidget(box,row,col)
        bigbox=QWidget();biglayout=QVBoxLayout(bigbox)
        self.big_image=ImagePanel('VISTA AMPLIADA — rueda=zoom; botón central=desplazar')
        self.big_image.clicked.connect(self.big_image_clicked)
        self.big_image.zoomChanged.connect(self.zoom_slider.setValue)
        self.original.zoomChanged.connect(lambda v:self.zoom_slider.setValue(v) if self.view_choice.currentIndex()==0 else None)
        self.big_image.setMinimumHeight(350);biglayout.addWidget(self.big_image)
        self.views.addWidget(bigbox)
        # La línea de tiempo tiene su propia fila y recibe el espacio horizontal.
        seek=QHBoxLayout();seek.setContentsMargins(0,0,0,0);r.addLayout(seek)
        seek.addWidget(QLabel('Tiempo'))
        self.slider=ScrollSafeSlider(Qt.Horizontal);self.slider.setToolTip('Arrastrar para avanzar; teclado J/K/L o flechas')
        self.slider.valueChanged.connect(self.set_frame);seek.addWidget(self.slider,1)
        self.frame_label=QLabel('—');self.frame_label.setMinimumWidth(155);seek.addWidget(self.frame_label)
        transport=QHBoxLayout();transport.setContentsMargins(0,0,0,0);transport.setSpacing(3);r.addLayout(transport)
        def compact(icon_kind,tooltip,fn):
            button=QToolButton()
            button.setIcon(media_icon(icon_kind))
            button.setIconSize(QSize(26,26))
            button.setToolTip(tooltip)
            button.setAccessibleName(tooltip)
            button.setFixedWidth(35)
            button.setMinimumHeight(32)
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(fn)
            transport.addWidget(button)
            return button
        self.to_begin=compact('begin','Inicio (Home)',lambda:self.set_frame(0))
        compact('back10','Retroceder 10 cuadros (Mayús+←)',lambda:self.set_frame(self.frame_idx-10))
        compact('stepback','Fotograma anterior (←)',lambda:self.set_frame(self.frame_idx-1))
        self.reverse=compact('reverse','Reproducir en reversa (J)',self.toggle_reverse)
        self.play=compact('play','Reproducir/pausar (Espacio o L)',self.toggle_play)
        compact('stepnext','Fotograma siguiente (→)',lambda:self.set_frame(self.frame_idx+1))
        compact('next10','Avanzar 10 cuadros (Mayús+→)',lambda:self.set_frame(self.frame_idx+10))
        self.to_end=compact('end','Final (End)',self.go_end)
        self.speed=ScrollSafeComboBox();self.speed.addItems(['0.25×','0.5×','1×','2×','4×']);self.speed.setCurrentText('1×')
        self.speed.currentIndexChanged.connect(self.change_speed)
        self.speed.setToolTip('Velocidad de reproducción; no modifica los fps de los datos')
        transport.addWidget(self.speed)
        self.loop=QCheckBox('Bucle');self.loop.setChecked(False);transport.addWidget(self.loop)
        transport.addStretch(1)
        self.stats=QLabel('Abra un proyecto para comenzar.');r.addWidget(self.stats)
        keybox=QGroupBox('Cuatro fotogramas de verificación — se actualizan con los umbrales')
        kk=QGridLayout(keybox);r.addWidget(keybox,1)
        self.key_panels=[]
        for i in range(4):
            lbl=QLabel(f'Fotograma {i+1}');kk.addWidget(lbl,0,i)
            panel=ImagePanel('—');panel.setMinimumSize(120,120);kk.addWidget(panel,1,i)
            self.key_panels.append((lbl,panel))
        kb=QHBoxLayout();r.addLayout(kb)
        for label,func in [('Añadir fotograma de control',self.add_keyframe),
                           ('Repartir 4 por duración',self.reset_keyframes),
                           ('Revisar resultados recientes',self.open_last_run)]:
            b=QPushButton(label);b.clicked.connect(func);kb.addWidget(b)
        self.pick_banner=QLabel('● CLICS EN VIDEO EN MODO NAVEGACIÓN NO MODIFICAN DATOS')
        self.pick_banner.setWordWrap(True);self.pick_banner.setMinimumHeight(36)
        r.addWidget(self.pick_banner);self.set_pick_banner(None)
        self.message=QTextEdit();self.message.setReadOnly(True);self.message.setMaximumHeight(90)
        self.message.setPlainText('kymoFLARE: abre una campaña y selecciona un video desde el explorador.')
        r.addWidget(self.message)
        # Las pestañas eliminan la columna vertical interminable de v0.3.
        self.config_tabs=QTabWidget();self.config_tabs.setDocumentMode(True)
        self.config_tabs.setMinimumWidth(290);splitter.addWidget(self.config_tabs)
        self.tab_layouts={}
        for key,title in [('geometry','Geometría'),('color','Color'),('tracking','Seguimiento'),('runs','Ejecuciones')]:
            scroll=QScrollArea();scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            body=QWidget();col=QVBoxLayout(body);col.setContentsMargins(7,7,7,7);col.setSpacing(7)
            scroll.setWidget(body);self.config_tabs.addTab(scroll,title)
            self.tab_layouts[key]=col
        splitter.setChildrenCollapsible(False);splitter.setSizes([1070,365])
        def group(name,which):
            g=QGroupBox(name);f=QFormLayout(g)
            f.setRowWrapPolicy(QFormLayout.WrapLongRows)
            f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            f.setContentsMargins(7,11,7,7);f.setVerticalSpacing(6)
            self.tab_layouts[which].addWidget(g);return f
        pickgroup=group('Modo de interacción','geometry')
        self.cancel_pick_btn=QPushButton('Cancelar selección activa (Esc)')
        self.cancel_pick_btn.clicked.connect(self.cancel_pick)
        pickgroup.addRow(self.cancel_pick_btn)
        geo=group('Calibración geométrica','geometry')
        self.roi_button=QPushButton('Seleccionar ROI: dos esquinas');self.roi_button.clicked.connect(lambda:self.pick('roi'))
        geo.addRow(self.roi_button)
        self.axis_button=QPushButton('Seleccionar eje del material: un clic');self.axis_button.clicked.connect(lambda:self.pick('axis'))
        geo.addRow(self.axis_button)
        self.ruler_button=QPushButton('Seleccionar 2 marcas de regla');self.ruler_button.clicked.connect(lambda:self.pick('ruler'))
        geo.addRow(self.ruler_button)
        self.mark1=self.dspin(10,0,1e5,2);self.mark2=self.dspin(20,0,1e5,2)
        geo.addRow('Marca 1 (cm)',self.mark1);geo.addRow('Marca 2 (cm)',self.mark2)
        self.direction=ScrollSafeComboBox();self.direction.addItems(['right','left']);geo.addRow('Propagación',self.direction)
        self.band=self.spin(12,1,150);geo.addRow('Semiancho banda (px)',self.band)
        self.calibration=QLabel('Sin calibración');self.calibration.setWordWrap(True);geo.addRow(self.calibration)
        seg=group('Segmentación interactiva','color')
        self.mode=ScrollSafeComboBox();self.mode.addItems(['hybrid','hsv','rgb']);seg.addRow('Método activo',self.mode)
        self.hlo=self.spin(0,0,179);self.hhi=self.spin(35,0,179)
        self.slo=self.spin(65,0,255);self.vlo=self.spin(95,0,255)
        for name,obj in [('H mínimo (0–179)',self.hlo),('H máximo (0–179)',self.hhi),
                        ('S mínimo',self.slo),('V mínimo',self.vlo)]:seg.addRow(name,self.slider_pair(obj))
        self.rlo=self.spin(165,0,255);self.glo=self.spin(70,0,255);self.bhi=self.spin(220,0,255)
        for name,obj in [('R mínimo',self.rlo),('G mínimo',self.glo),('B máximo',self.bhi)]:seg.addRow(name,self.slider_pair(obj))
        self.attachwhite=QCheckBox('Incluir núcleo blanco solo junto a región cromática');self.attachwhite.setChecked(True)
        seg.addRow(self.attachwhite)
        self.whitev=self.spin(228,0,255);self.whites=self.spin(85,0,255)
        self.radius=self.spin(11,1,41)
        seg.addRow('V para blanco',self.slider_pair(self.whitev));seg.addRow('S máximo blanco',self.slider_pair(self.whites))
        seg.addRow('Distancia asociación (px)',self.radius)
        self.opening=ScrollSafeComboBox();self.opening.addItems(['1','3','5','7'])
        seg.addRow('Apertura morfológica',self.opening)
        self.closing=ScrollSafeComboBox();self.closing.addItems(['1','3','5','7'])
        seg.addRow('Cierre morfológico',self.closing)
        self.bg_tol=self.dspin(0,0,100,1);seg.addRow('Exclusión fondo Lab (0=off)',self.bg_tol)
        lab_hint=QLabel('Lab compara colores de fondo (no es un espectro físico). '
                        'Se aplica tras el filtro cromático; durante reproducción los mapas se actualizan con menos frecuencia.')
        lab_hint.setWordWrap(True);seg.addRow(lab_hint)
        for label,mode in [('Cuentagotas: llamarada (+)', 'positive'),('Cuentagotas: fondo (−)', 'background')]:
            b=QPushButton(label);b.clicked.connect(lambda checked=False,m=mode:self.pick(m));seg.addRow(b)
        propose=QPushButton('Sugerir HSV desde clics positivos');propose.clicked.connect(self.suggest_hsv);seg.addRow(propose)
        rgb_suggest=QPushButton('Sugerir RGB desde clics positivos');rgb_suggest.clicked.connect(self.suggest_rgb)
        seg.addRow(rgb_suggest)
        self.samples=QLabel('Muestras: 0 positivas / 0 fondo');seg.addRow(self.samples)
        samples_buttons=QWidget();samples_layout=QHBoxLayout(samples_buttons);samples_layout.setContentsMargins(0,0,0,0)
        for text,kind in [('Quitar +','positive'),('Quitar −','background'),('Limpiar','all')]:
            b=QPushButton(text);b.clicked.connect(lambda checked=False,k=kind:self.remove_samples(k));samples_layout.addWidget(b)
        seg.addRow(samples_buttons)
        seg.addRow(self.help_label('Mapas H–S y R–G: proyecciones del color, no espectros físicos.'))
        self.map_kind=ScrollSafeComboBox();self.map_kind.addItems(['positive','background'])
        self.map_kind.setItemText(0,'Añadir muestra: LLAMA (+)')
        self.map_kind.setItemText(1,'Añadir muestra: FONDO (−)')
        seg.addRow('Tipo de nuevo punto',self.map_kind)
        self.map_auto_suggest=QCheckBox('Proponer umbral al añadir punto positivo en mapa')
        self.map_auto_suggest.setChecked(False)
        seg.addRow(self.map_auto_suggest)
        self.map_v=self.spin(220,0,255);seg.addRow('Mapa HSV: V al añadir',self.slider_pair(self.map_v))
        self.map_b=self.spin(30,0,255);seg.addRow('Mapa R–G: B al añadir',self.slider_pair(self.map_b))
        self.map_tabs=QTabWidget()
        self.spectrum=ImagePanel('MAPA HSV: clic izquierdo = añadir; derecho = quitar')
        self.spectrum.setMinimumSize(270,210)
        self.rgmap=ImagePanel('PLANO R–G: clic izquierdo = añadir; derecho = quitar')
        self.rgmap.setMinimumSize(270,210)
        self.map_tabs.addTab(self.spectrum,'HSV — H×S')
        self.map_tabs.addTab(self.rgmap,'RGB — R×G')
        seg.addRow(self.map_tabs)
        self.spectrum.clicked.connect(lambda x,y:self.add_map_sample('hsv',x,y))
        self.rgmap.clicked.connect(lambda x,y:self.add_map_sample('rg',x,y))
        self.spectrum.rightClicked.connect(lambda x,y:self.remove_nearest_map_sample('hsv',x,y))
        self.rgmap.rightClicked.connect(lambda x,y:self.remove_nearest_map_sample('rg',x,y))
        self.spectrum.hovered.connect(lambda x,y:self.map_hover('hsv',x,y))
        self.rgmap.hovered.connect(lambda x,y:self.map_hover('rg',x,y))
        self.map_hover_feedback=QLabel('Mueve el cursor sobre un mapa para consultar el color virtual.')
        self.map_hover_feedback.setWordWrap(True)
        seg.addRow(self.map_hover_feedback)
        seg.addRow(self.help_label('Mapa cromático:\n'
            '• Clic izquierdo: añade color virtual.\n'
            '• Clic derecho: quita marca próxima.\n'
            '• Cuentagotas sobre video: píxel real.'))
        self.swatches=ImagePanel('MUESTRAS COLOREADAS');self.swatches.setMinimumSize(260,130)
        seg.addRow(self.swatches)
        self.sample_list=QTreeWidget();self.sample_list.setColumnCount(4)
        self.sample_list.setHeaderLabels(['ID','Tipo','HSV / RGB','Origen'])
        self.sample_list.setMinimumHeight(148)
        self.sample_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sample_list.setToolTip('Selecciona una muestra específica, luego pulsa Eliminar seleccionada')
        seg.addRow('Muestras individuales',self.sample_list)
        delrow=QWidget();dell=QHBoxLayout(delrow);dell.setContentsMargins(0,0,0,0)
        delbtn=QPushButton('Eliminar seleccionada');delbtn.clicked.connect(self.remove_selected_samples)
        dell.addWidget(delbtn)
        nextbtn=QPushButton('Ir a fotograma de muestra');nextbtn.clicked.connect(self.go_sample_frame)
        dell.addWidget(nextbtn)
        seg.addRow(delrow)
        seg.addRow(self.help_label('RGB: límites de canales. HSV: tono y saturación.\n'
            'Los puntos del cuentagotas se comparten, las reglas de detección no.'))
        track=group('Seguimiento y anotaciones','tracking')
        self.min_area=self.spin(18,1,2000);track.addRow('Área mínima (px²)',self.min_area)
        self.gate=self.dspin(35,1,350,1);track.addRow('Máximo avance por cuadro (px)',self.gate)
        self.gap=self.spin(7,0,100);track.addRow('Máximo hueco sin ancla (cuadros)',self.gap)
        self.quantile=self.dspin(.03,.005,.24,3);track.addRow('Cuantil del borde luminoso',self.quantile)
        for label,fn in [('Anclar frente manualmente (clic)',lambda:self.pick('anchor')),
                         ('Excluir fotograma actual',self.exclude_current),
                         ('Excluir intervalo (cuadros)',self.exclude_range)]:
            b=QPushButton(label);b.clicked.connect(fn);track.addRow(b)
        self.annotations_label=QLabel('Anotaciones: 0');track.addRow(self.annotations_label)
        work=group('Procesamiento reproducible','runs')
        self.run_button=QPushButton('ANALIZAR VIDEO COMPLETO');self.run_button.clicked.connect(self.run_full)
        self.run_name=QLineEdit();self.run_name.setPlaceholderText('Ej.: Tornillo 01 | umbral HSV ajustado')
        work.addRow('Etiqueta de nueva corrida',self.run_name)
        work.addRow(self.run_button)
        self.cancel_button=QPushButton('Cancelar análisis');self.cancel_button.clicked.connect(self.cancel_run)
        self.cancel_button.setEnabled(False);work.addRow(self.cancel_button)
        self.progress=QProgressBar();work.addRow(self.progress)
        self.result_label=QLabel('Los resultados se guardarán en runs/<id>.');self.result_label.setWordWrap(True)
        work.addRow(self.result_label)
        work.addRow(QLabel('Historial de ejecuciones (archivos originales inmutables)'))
        self.run_list=ScrollSafeComboBox();work.addRow(self.run_list)
        runbuttons=QWidget();brow=QHBoxLayout(runbuttons);brow.setContentsMargins(0,0,0,0)
        for label,action in [('Abrir carpeta',self.open_selected_run),('Ver kymograma',self.open_selected_kymogram),
                             ('Ver trayectoria',self.open_selected_trajectory)]:
            b=QPushButton(label);b.clicked.connect(action);brow.addWidget(b)
        work.addRow(runbuttons)
        relabel=QPushButton('Renombrar etiqueta visible (sin tocar datos)')
        relabel.clicked.connect(self.rename_selected_run);work.addRow(relabel)
        for col in self.tab_layouts.values():col.addStretch()
        self.controls=[self.mark1,self.mark2,self.direction,self.band,self.mode,self.hlo,self.hhi,self.slo,self.vlo,
                       self.rlo,self.glo,self.bhi,self.attachwhite,self.whitev,self.whites,self.radius,self.opening,
                       self.closing,self.bg_tol,self.min_area,self.gate,self.gap,self.quantile]
        for x in self.controls:
            if isinstance(x,QComboBox):x.currentIndexChanged.connect(self.on_control)
            elif isinstance(x,QCheckBox):x.stateChanged.connect(self.on_control)
            else:x.valueChanged.connect(self.on_control)
        self.setEnabledControls(False)
        self.create_campaign_dock()
    @staticmethod
    def help_label(text):
        label=QLabel(text)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        label.setToolTip(text)
        return label
    @staticmethod
    def slider_pair(spin):
        box=QWidget();row=QHBoxLayout(box);row.setContentsMargins(0,0,0,0)
        slider=ScrollSafeSlider(Qt.Horizontal);slider.setRange(spin.minimum(),spin.maximum())
        slider.setValue(spin.value());slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        row.addWidget(slider,1);row.addWidget(spin)
        return box
    @staticmethod
    def spin(value,lo,hi):
        b=ScrollSafeSpinBox();b.setRange(lo,hi);b.setValue(value);return b
    @staticmethod
    def dspin(value,lo,hi,dec):
        b=ScrollSafeDoubleSpinBox();b.setLocale(QLocale.c())  # Forzar punto decimal sin cambiar el JSON.
        b.setRange(lo,hi);b.setDecimals(dec);b.setSingleStep(.1 if dec>=2 else 1)
        b.setValue(value);return b
    def setEnabledControls(self,on):
        self.run_button.setEnabled(on)
        for c in self.controls:c.setEnabled(on)
    def new_project(self):
        if self.campaign:return self.add_videos_dialog()
        file,_=QFileDialog.getOpenFileName(self,'Seleccionar video original','','Videos (*.mp4 *.mov *.avi *.mkv)')
        if not file:return
        name=Path(file).stem+'_flamefront'
        folder=QFileDialog.getExistingDirectory(self,'Carpeta que alojará el proyecto')
        if not folder:return
        name,ok=QInputDialog.getText(self,'Nombre del proyecto','Nombre de carpeta nueva:',text=name)
        if not ok or not name.strip():return
        if '/' in name or '\\' in name or name in ('.','..'):return self.error('Nombre de carpeta inválido')
        try:self.load_project(Project.create(Path(folder)/name,file))
        except Exception as e:self.error(str(e))
    def open_project(self):
        folder=QFileDialog.getExistingDirectory(self,'Abrir carpeta con project.json')
        if folder:
            try:self.load_project(Project(folder))
            except Exception as e:self.error(str(e))
    def load_project(self,project):
        if self.busy:raise RuntimeError('No se puede cambiar de video durante el análisis')
        # Verificar fuente ANTES de soltar el caso actual. No perder cambios sin guardar
        # ni dejar temporizadores de autoguardado apuntando al video siguiente.
        try:
            project.verify_input()
        except FileNotFoundError:
            if QMessageBox.question(self,'Video original desconectado',
                   'No se encuentra el video original. Las corridas anteriores siguen disponibles.\n'
                   '¿Seleccionar su ubicación actual para reenlazarlo (SHA-256 obligatorio)?')!=QMessageBox.Yes:
                raise FileNotFoundError('Fuente externa desconectada: consulta el historial desde la campaña; '
                                        'para continuar, reenlaza el video.')
            filename,_=QFileDialog.getOpenFileName(self,'Ubicación actual del video original','',
                                                  'Videos (*.mp4 *.mov *.avi *.mkv)')
            if not filename:return
            project.bind_external(filename)
        if self.project:self.save_settings()
        self.auto_save.stop();self.debounce.stop();self.tree_refresh_timer.stop()
        if self.timer.isActive():self.timer.stop()
        self.play.setIcon(media_icon('play'))
        if self.video:self.video.close()
        self.project=project;self.video=VideoSource(project.video)
        self.frame_bgr=None;self.frame_idx=0;self.pick_mode=None;self.picked=[];self.last_run=None
        self.cache.clear();self._view_frames.clear();self._kf_signature=None;self._preview_signature=None;self.path_label.setText(str(project.root))
        ann=project.annotations();old=json.dumps(ann.get('color_pick_locations',[]),sort_keys=True)
        samples=sync_samples(project.config.segmentation,ann)
        if json.dumps(samples,sort_keys=True)!=old:
            project.save_annotations(ann,'migracion_muestras_v03; sin alterar colores')
        self._pick_visuals=samples
        self.refresh_run_list()
        self.path_label.setToolTip(str(project.root))
        self.slider.setRange(0,max(0,self.video.frames-1))
        self.load_controls();self.setEnabledControls(True)
        if not self.project.config.keyframes:self.reset_keyframes(save=True)
        else:self.refresh_keyframes()
        self.set_frame(0)
        self.cancel_pick()
        self.msg('Proyecto abierto. Video verificado SHA-256; los cambios se guardan solo en este ensayo.')
        QTimer.singleShot(0,self.sync_case_selection)
    def load_controls(self):
        if not self.project:return
        self.updating=True
        c=self.project.config;s=c.segmentation;g=c.geometry;t=c.tracking
        mapping=[(self.hlo,s.h_lo),(self.hhi,s.h_hi),(self.slo,s.s_lo),(self.vlo,s.v_lo),
                 (self.rlo,s.r_lo),(self.glo,s.g_lo),(self.bhi,s.b_hi),(self.whitev,s.white_v_lo),
                 (self.whites,s.white_s_hi),(self.radius,s.white_attach_radius),
                 (self.band,g.band_half_px),(self.bg_tol,s.background_lab_tolerance),
                 (self.min_area,t.min_component_area_px),(self.gate,t.gate_px),
                 (self.gap,t.max_gap_frames),(self.quantile,t.front_quantile),
                 (self.mark1,g.ruler_cm[0]),(self.mark2,g.ruler_cm[1])]
        for widget,value in mapping:widget.setValue(value)
        self.mode.setCurrentText(s.mode);self.direction.setCurrentText(g.direction)
        self.attachwhite.setChecked(s.attach_white)
        self.opening.setCurrentText(str(s.opening));self.closing.setCurrentText(str(s.closing))
        self.updating=False;self.update_calibration_label();self.update_annotation_label()
        self.update_samples_list()
    def collect_controls(self):
        if not self.project:return
        c=self.project.config;s=c.segmentation;g=c.geometry;t=c.tracking
        s.mode=self.mode.currentText();s.h_lo=self.hlo.value();s.h_hi=self.hhi.value();s.s_lo=self.slo.value();s.v_lo=self.vlo.value()
        s.r_lo=self.rlo.value();s.g_lo=self.glo.value();s.b_hi=self.bhi.value()
        s.attach_white=self.attachwhite.isChecked();s.white_v_lo=self.whitev.value();s.white_s_hi=self.whites.value()
        s.white_attach_radius=self.radius.value();s.opening=int(self.opening.currentText())
        s.closing=int(self.closing.currentText());s.background_lab_tolerance=self.bg_tol.value()
        g.ruler_cm=[self.mark1.value(),self.mark2.value()];g.direction=self.direction.currentText();g.band_half_px=self.band.value()
        t.min_component_area_px=self.min_area.value();t.gate_px=self.gate.value();t.max_gap_frames=self.gap.value()
        t.front_quantile=self.quantile.value()
    def on_control(self,*args):
        if self.updating or not self.project:return
        self.collect_controls();self.update_calibration_label()
        self.debounce.start(70);self.auto_save.start(900)
    def save_settings(self):
        if not self.project:return
        try:
            self.collect_controls()
            self.project.save_config('gui_interactive_editor')
            if self.campaign:self.tree_refresh_timer.start(1100)
        except Exception as e:self.error(str(e))
    def set_frame(self,i):
        if not self.video:return
        i=max(0,min(int(i),max(0,self.video.frames-1)))
        if i==self.frame_idx and self.frame_bgr is not None:
            if self.slider.value()!=i:self.slider.setValue(i)
            return
        self.frame_idx=i;self.slider.blockSignals(True);self.slider.setValue(i);self.slider.blockSignals(False)
        try:self.frame_bgr=self.video.frame(i)
        except Exception as e:return self.error(str(e))
        self.frame_label.setText(f'{i}/{self.video.frames-1} | {i/self.video.fps:.3f} s')
        self.refresh()
    def go_end(self):
        if self.video:self.set_frame(max(0,self.video.frames-1))
    def change_speed(self,*unused):
        self.playback_speed=float(self.speed.currentText().replace('×',''))
        if self.timer.isActive():self.timer.start(self.play_interval())
    def play_interval(self):
        return max(12,int(round(1000/max(1,self.video.fps)/self.playback_speed))) if self.video else 33
    def stop_playback(self):
        self.timer.stop();self.play.setIcon(media_icon('play'));self.reverse.setIcon(media_icon('reverse'))
    def step_forward(self):
        if not self.video:return
        new=self.frame_idx+self.play_direction
        if new<0 or new>=self.video.frames:
            if self.loop.isChecked():new=self.video.frames-1 if self.play_direction<0 else 0
            else:self.stop_playback();return
        self.set_frame(new)
    def start_playback(self,direction):
        if not self.video:return
        self.play_direction=direction
        if direction>0 and self.frame_idx>=self.video.frames-1:self.set_frame(0)
        if direction<0 and self.frame_idx<=0:self.go_end()
        self.timer.start(self.play_interval())
        self.play.setIcon(media_icon('pause' if direction>0 else 'play'))
        self.reverse.setIcon(media_icon('pause' if direction<0 else 'reverse'))
    def toggle_play(self):
        if not self.video:return
        if self.timer.isActive() and self.play_direction==1:self.stop_playback()
        else:self.start_playback(1)
    def toggle_reverse(self):
        if not self.video:return
        if self.timer.isActive() and self.play_direction==-1:self.stop_playback()
        else:self.start_playback(-1)
    def change_view(self,index):
        self.views.setCurrentIndex(0 if index==0 else 1)
        self.big_image.reset_view();self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(100);self.zoom_slider.blockSignals(False)
        self.update_large_image()
    def change_zoom(self,value):
        if self.view_choice.currentIndex()>0:self.big_image.set_zoom(value/100.)
        else:self.original.set_zoom(value/100.)
    def reset_zoom(self):
        for item in (self.original,self.mask_panel,self.overlay_panel,self.rgb_panel,self.big_image):
            item.reset_view()
        self.zoom_slider.blockSignals(True);self.zoom_slider.setValue(100);self.zoom_slider.blockSignals(False)
    def big_image_clicked(self,x,y):
        # Si se elige una vista recortada de comparación, no la utilizamos para calibración.
        if self.view_choice.currentIndex() in (1,2):self.image_clicked(x,y)
        elif self.pick_mode:self.msg('Para seleccionar puntos use Original o Candidatos ampliados.')
    def update_large_image(self):
        modes={1:'original',2:'overlay',3:'compare',4:'mask'}
        name=modes.get(self.view_choice.currentIndex())
        if name and name in self._view_frames:
            img,rect=self._view_frames[name]
            self.big_image.show_bgr(img,source_rect=rect)
    def update_samples_list(self):
        if not self.project:return
        seg=self.project.config.segmentation
        ann=self.project.annotations();records=sync_samples(seg,ann)
        self.samples.setText(f'Muestras: {len(seg.positive_colors_bgr)} positivas / '
                             f'{len(seg.background_colors_bgr)} fondo')
        current=self.sample_list.currentItem().data(0,Qt.UserRole) if self.sample_list.currentItem() else None
        self.sample_list.clear()
        for index,v in enumerate(records,1):
            h,s,vl=bgr_to_hsv(v['bgr']);r,g,b=bgr_to_rgb(v['bgr'])
            item=QTreeWidgetItem([f'{index:02d}', '+' if v['kind']=='positive' else '−',
                f'H{h},S{s},V{vl} | R{r},G{g},B{b}',v.get('source','legacy')])
            item.setData(0,Qt.UserRole,v['sample_id'])
            item.setToolTip(0,f'ID: {v["sample_id"]} | fotograma={v.get("frame_index")} '
                                  f'| x={v.get("x_px")}, y={v.get("y_px")}')
            self.sample_list.addTopLevelItem(item)
            if v['sample_id']==current:self.sample_list.setCurrentItem(item)
        for i in range(4):self.sample_list.resizeColumnToContents(i)
    def add_sample_with_metadata(self,kind,bgr,source,frame_idx=None,x=None,y=None):
        if not self.project:return
        ann=self.project.annotations();seg=self.project.config.segmentation
        item=add_sample(seg,ann,kind,bgr,source,frame_idx,x,y)
        self.project.save_annotations(ann,f'muestra_{kind}_{source}_{item["sample_id"]}')
        self._pick_visuals=ann['color_pick_locations']
        self.update_samples_list();self.save_settings();self.refresh()
        return item
    def delete_sample_id(self,sample_id):
        if not self.project or self.busy:return
        ann=self.project.annotations();seg=self.project.config.segmentation
        if remove_sample(seg,ann,sample_id):
            self.project.save_annotations(ann,'eliminar_muestra_'+sample_id)
            self._pick_visuals=ann['color_pick_locations']
            self.update_samples_list();self.save_settings();self.refresh()
    def remove_samples(self,kind):
        if not self.project:return
        ann=self.project.annotations();items=sync_samples(self.project.config.segmentation,ann)
        ids=[it['sample_id'] for it in items if it['kind']==kind or kind=='all']
        if kind!='all':ids=ids[-1:]
        if not ids:return
        for sid in ids:remove_sample(self.project.config.segmentation,ann,sid)
        self.project.save_annotations(ann,'remove_samples_'+kind)
        self._pick_visuals=ann['color_pick_locations']
        self.update_samples_list();self.save_settings();self.refresh()
    def remove_selected_samples(self):
        if not self.project:return
        selected=self.sample_list.selectedItems()
        if not selected:return self.msg('Selecciona una o varias muestras de la lista para eliminarlas.')
        ids=[it.data(0,Qt.UserRole) for it in selected]
        ann=self.project.annotations();seg=self.project.config.segmentation
        removed=sum(bool(remove_sample(seg,ann,sid)) for sid in ids)
        if removed:
            self.project.save_annotations(ann,f'eliminar_{removed}_muestras_seleccionadas')
            self._pick_visuals=ann['color_pick_locations']
            self.update_samples_list();self.save_settings();self.refresh()

    def go_sample_frame(self):
        item=self.sample_list.currentItem()
        if not item or not self.project:return
        sid=item.data(0,Qt.UserRole)
        for it in sync_samples(self.project.config.segmentation,self.project.annotations()):
            if it['sample_id']==sid:
                if it.get('frame_index') is not None:self.set_frame(it['frame_index'])
                else:self.msg('Muestra creada en mapa: no tiene fotograma de origen.')
                return
    def add_map_sample(self,kind,x,y):
        if not self.project or self.busy:return
        third=self.map_v.value() if kind=='hsv' else self.map_b.value()
        bgr=map_to_bgr(kind,x,y,third=third)
        if bgr is None:return
        group='positive' if self.map_kind.currentIndex()==0 else 'background'
        self.add_sample_with_metadata(group,bgr,kind+'_map')
        if self.map_auto_suggest.isChecked() and group=='positive':
            try:
                if kind=='hsv':suggest_from_positive_samples(self.project.config.segmentation)
                else:suggest_rgb_from_positive_samples(self.project.config.segmentation)
                self.load_controls();self.save_settings();self.refresh()
            except Exception as exc:self.msg('No se pudo proponer umbral: '+str(exc))
        self.msg('Muestra virtual añadida en mapa '+kind.upper()+'; no fue medida en el video. '
                 'Puedes sugerir los umbrales o cambiarlos manualmente.')
    def map_hover(self,kind,x,y):
        bgr=map_to_bgr(kind,x,y,third=self.map_v.value() if kind=='hsv' else self.map_b.value())
        if bgr is None:return
        r,g,b=bgr_to_rgb(bgr);h,s,v=bgr_to_hsv(bgr)
        self.map_hover_feedback.setText(f'Color virtual: RGB=({r},{g},{b}) | HSV=({h},{s},{v}); '
                                        'clic izquierdo para añadir, derecho para quitar punto cercano.')
        self.map_hover_feedback.setStyleSheet(
            f'background-color: rgb({r},{g},{b}); color: '+
            ('#111111' if max(r,g,b)>200 else '#ffffff')+'; padding:6px;')

    def remove_nearest_map_sample(self,kind,x,y):
        if not self.project or self.busy:return
        sid=nearest_sample(self.project.config.segmentation,self.project.annotations(),kind,x,y)
        if sid:self.delete_sample_id(sid)
        else:self.msg('No hay un punto a menos de 15 px del clic derecho en el mapa.')
    def suggest_rgb(self):
        if not self.project:return
        try:
            suggest_rgb_from_positive_samples(self.project.config.segmentation)
            self.load_controls();self.save_settings();self.refresh()
            self.msg('Umbrales RGB sugeridos desde los puntos positivos; verifica las exclusiones sobre video.')
        except Exception as e:self.error(str(e))
    def refresh(self):
        if self.frame_bgr is None or not self.project:return
        self.collect_controls();c=self.project.config
        try:
            mask=color_mask(self.frame_bgr,c.segmentation)
            try:cs=components(mask,c.geometry,c.tracking)
            except Exception:cs=[]
            ov=overlay(self.frame_bgr,mask,c.geometry,candidates=cs)
            raw=add_sample_markers(self.frame_bgr,self._pick_visuals,self.frame_idx)
            # Señala el primer clic mientras se espera el segundo (ROI y regla)
            if self.pick_mode in ('roi','ruler'):
                for px,py in self.picked:
                    cv2.drawMarker(raw,(px,py),(0,245,245),cv2.MARKER_CROSS,22,2,cv2.LINE_AA)
            self.original.show_bgr(raw)
            self.mask_panel.show_bgr(cv2.cvtColor(mask,cv2.COLOR_GRAY2BGR))
            ov=add_sample_markers(ov,self._pick_visuals,self.frame_idx)
            self.overlay_panel.show_bgr(ov)
            # RGB / HSV sobre la MISMA banda y el MISMO fotograma (nunca semiplanos).
            compare,rect=compare_rgb_hsv_band(self.frame_bgr,c.segmentation,c.geometry)
            self.rgb_panel.show_bgr(compare,source_rect=rect)
            self._view_frames={'original':(raw,None),'mask':(cv2.cvtColor(mask,cv2.COLOR_GRAY2BGR),None),
                               'overlay':(ov,None),'compare':(compare,rect)}
            self.update_large_image()
            now=time.monotonic()
            # Los histogramas RGB/HSV son diagnósticos; nunca necesitan 30 recalculos/s.
            color_sig=json.dumps({'seg':vars(c.segmentation),'geo':vars(c.geometry)},sort_keys=True)
            active_color=self.config_tabs.currentIndex()==1
            should_update=(color_sig!=self._preview_signature or
                           (active_color and (not self.timer.isActive() or now-self._last_maps_at>=.35)))
            if should_update:
                self.spectrum.show_bgr(hsv_distribution(self.frame_bgr,c.segmentation,c.geometry))
                self.rgmap.show_bgr(rg_distribution(self.frame_bgr,c.segmentation,c.geometry))
                self.swatches.show_bgr(sample_swatches(c.segmentation))
                self._last_maps_at=now;self._preview_signature=color_sig
            positive=c.segmentation.positive_colors_bgr
            negative=c.segmentation.background_colors_bgr
            sample_feedback=''
            if positive or negative:
                def hit_rate(colors):
                    if not colors:return '—'
                    f=np.asarray(colors,dtype=np.uint8).reshape(1,len(colors),3)
                    return f'{int((color_mask(f,c.segmentation)>0).sum())}/{len(colors)}'
                sample_feedback=f' | refs + aceptadas {hit_rate(positive)}; refs fondo aceptadas {hit_rate(negative)}'
            self.stats.setText(f'Fotograma {self.frame_idx} | máscara: {int(np.count_nonzero(mask))} px | '
                               f'componentes sobre la banda: {len(cs)} | HSV {c.segmentation.h_lo}–{c.segmentation.h_hi}'
                               + (f' | Lab: {len(c.segmentation.background_colors_bgr)} referencias' 
                                  if c.segmentation.background_lab_tolerance>0 else '') + sample_feedback)
            self.refresh_keyframes()
        except Exception as e:self.msg('Error previo de segmentación: '+str(e))
    def refresh_keyframes(self):
        if not self.video or not self.project:return
        # No volver a segmentar 4 fotogramas fijos por cada tick de reproducción.
        conf=self.project.config
        signature=json.dumps({'keys':conf.keyframes,'seg':vars(conf.segmentation),
                              'geo':vars(conf.geometry)},sort_keys=True)
        if signature==self._kf_signature:return
        self._kf_signature=signature
        for i,(label,panel) in enumerate(self.key_panels):
            keys=self.project.config.keyframes
            if i>=len(keys):continue
            idx=keys[i]
            if idx not in self.cache:
                self.cache[idx]=self.video.frame(idx)
                if len(self.cache)>10:
                    self.cache.pop(next(iter(self.cache)))
            frame=self.cache[idx];mask=color_mask(frame,self.project.config.segmentation)
            tint=overlay(frame,mask,self.project.config.geometry,preview=False)
            label.setText(f'Fotograma {idx} — {idx/self.video.fps:.2f} s')
            panel.show_bgr(tint)
    def add_keyframe(self):
        if not self.project:return
        a=self.project.config.keyframes
        if self.frame_idx in a:return
        a.append(self.frame_idx);a.sort();a[:]=a[-4:]
        self.save_settings();self.refresh_keyframes()
    def reset_keyframes(self,save=True):
        if not self.project:return
        n=self.video.frames;self.project.config.keyframes=sorted(set(int(n*q) for q in (.1,.35,.65,.9)))
        self.cache.clear();
        if save:self.save_settings()
        self.refresh_keyframes()
    def pick(self,mode):
        if not self.project or self.busy:return
        self.stop_playback();self.pick_mode=mode;self.picked=[]
        self.set_pick_banner(mode)
        # La vista expandida evita pérdida de precisión en regla, ROI o eje.
        if self.view_choice.currentIndex() not in (1,2):
            self.view_choice.setCurrentIndex(1)
        self.msg(f'Modo {mode}: clic en Original ampliada o Candidatos; rueda=zoom, botón central=desplazar. ROI/regla: dos clics.')
    def image_clicked(self,x,y):
        if self.busy or not self.project or self.frame_bgr is None or not self.pick_mode:return
        g=self.project.config.geometry;s=self.project.config.segmentation
        mode=self.pick_mode
        if mode in ('positive','background'):
            patch=self.frame_bgr[max(0,y-3):min(self.frame_bgr.shape[0],y+4),
                                 max(0,x-3):min(self.frame_bgr.shape[1],x+4)]
            sample=np.median(patch.reshape(-1,3),axis=0).astype(int).tolist()
            self.add_sample_with_metadata(mode,sample,'video_pixel',self.frame_idx,x,y)
            self.msg(f'Muestra real {mode}: BGR={sample} en ({x},{y}), cuadro {self.frame_idx}. '
                     'Visible en HSV y R–G. ESC para salir del modo cuentagotas.')
            return
        if mode=='axis':g.axis_y_px=y;self.finish_pick()
        elif mode=='anchor':
            if g.roi_xywh:
                rx,ry,rw,rh=g.roi_xywh
                if not (rx<=x<rx+rw and ry<=y<ry+rh):
                    self.msg('Ancla fuera de ROI: revise la geometría antes de aceptar.');return
            name,ok=QInputDialog.getText(self,'Justificación del ancla','Motivo de la corrección:',text='Corrección visual del frente principal')
            if ok:
                d=self.project.annotations()
                d['anchors'][str(self.frame_idx)]={'type':'anchor','x_px':int(x),'note':name or 'sin observación'}
                self.project.save_annotations(d,f'ancla_manual_frame_{self.frame_idx}')
            self.finish_pick()
        else:
            self.picked.append((x,y))
            self.set_pick_banner(mode);self.msg(f'{mode}: {len(self.picked)}/2 puntos marcados')
            self.refresh()
            if len(self.picked)==2:
                if mode=='roi':
                    p,q=self.picked;x0,y0=min(p[0],q[0]),min(p[1],q[1]);w=abs(p[0]-q[0])+1;h=abs(p[1]-q[1])+1
                    g.roi_xywh=[x0,y0,w,h];g.axis_y_px=y0+h//2
                elif mode=='ruler':g.ruler_x_px=[float(v[0]) for v in self.picked]
                self.finish_pick()
    def finish_pick(self):
        self.pick_mode=None;self.picked=[];self.set_pick_banner(None);self.save_settings();self.update_calibration_label();self.update_annotation_label();self.refresh()
    def update_calibration_label(self):
        if not self.project:return
        g=self.project.config.geometry
        scale=g.px_per_cm();self.calibration.setText(f'ROI={g.roi_xywh}; eje y={g.axis_y_px}; '
                    + (f'Escala={scale:.3f} px/cm' if scale else 'FALTA REGLA'))
    def update_annotation_label(self):
        if not self.project:return
        a=self.project.annotations()
        self.annotations_label.setText(f'Anclas: {len(a["anchors"])} | intervalos censurados: {len(a["excluded_intervals"])}')
    def suggest_hsv(self):
        if not self.project:return
        try:
            suggest_from_positive_samples(self.project.config.segmentation)
            self.load_controls();self.save_settings();self.refresh()
            self.msg('HSV propuesto desde muestras positivas. Comprueba también los fotogramas difíciles.')
        except Exception as e:self.error(str(e))
    def exclude_current(self):
        if not self.project:return
        d=self.project.annotations()
        d['anchors'][str(self.frame_idx)]={'type':'exclude','note':'excluido_visualmente'}
        self.project.save_annotations(d,f'excluir_frame_{self.frame_idx}');self.update_annotation_label()
    def exclude_range(self):
        if not self.project:return
        start,ok=QInputDialog.getInt(self,'Inicio censura','Fotograma inicial:',self.frame_idx,0,max(0,self.video.frames-1))
        if not ok:return
        end,ok=QInputDialog.getInt(self,'Fin censura','Fotograma final:',self.frame_idx,start,max(0,self.video.frames-1))
        if not ok:return
        data=self.project.annotations();data['excluded_intervals'].append([start,end])
        self.project.save_annotations(data,f'censura_{start}_{end}');self.update_annotation_label()
    def import_v3(self):
        if not self.project:return self.error('Primero crea o abre un proyecto')
        path,_=QFileDialog.getOpenFileName(self,'Calibración v3 aprobada','','JSON (*.json)')
        if path:
            try:self.project.import_v3(path);self.load_controls();self.refresh();self.msg('Importado: ROI, eje y regla. Verifica la máscara de color.')
            except Exception as e:self.error(str(e))
    def run_full(self):
        if not self.project or self.busy:return
        try:self.save_settings();self.project.config.validate(calibrated=True);self.project.verify_input()
        except Exception as e:return self.error(f'No se puede analizar: {e}')
        self.run_button.setEnabled(False);self.cancel_button.setEnabled(True)
        self.worker=Worker(self.project,self.run_name.text().strip())
        self.worker.progress.connect(self.update_progress)
        self.worker.succeeded.connect(self.on_success)
        self.worker.failed.connect(self.on_failure)
        self.worker.finished.connect(self.worker_finished)
        self.set_busy(True)
        self.worker.start();self.msg('Procesando. Edición de parámetros bloqueada hasta finalizar; no se selecciona velocidad basal.')
    def update_progress(self,i,n):self.progress.setValue(int(100*i/max(n,1)))
    def cancel_run(self):
        if self.worker:self.worker.abort=True;self.msg('Cancelación solicitada. La corrida parcial queda en _incomplete.')
    def on_success(self,path,summary):
        self.last_run=Path(path)
        if self.project and self.run_name.text().strip():
            try:self.project.set_run_label(self.last_run.name,self.run_name.text().strip())
            except Exception as exc:self.msg('Advertencia: etiqueta no guardada '+str(exc))
        self.refresh_run_list(self.last_run.name)
        self.result_label.setText(f'{path}\nAceptados: {summary["n_positions_accepted"]}/{summary["n_frames_decoded"]}')
        self.msg(f'FINALIZADO: {summary["n_positions_accepted"]} mediciones. Revisar kymogram.png y visual_control.jpg.')
        self.refresh_campaign_tree()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_run/'kymogram.png')))
    def on_failure(self,msg):
        self.error(msg)
    def worker_finished(self):
        self.set_busy(False)
        self.run_button.setEnabled(True);self.cancel_button.setEnabled(False)
    def set_busy(self,busy):
        self.busy=busy
        for c in self.controls:c.setEnabled(not busy)
        for c in self.project_actions:c.setEnabled(not busy)
        if hasattr(self,'campaign_dock'):
            for b in self.campaign_dock.findChildren(QPushButton)+self.campaign_dock.findChildren(QToolButton):
                b.setEnabled(not busy)
        for c in (self.roi_button,self.axis_button,self.ruler_button,self.cancel_pick_btn,
                  self.map_tabs,self.sample_list,self.map_kind,self.map_auto_suggest,self.map_v,self.map_b,
                  self.run_name,self.run_list,self.run_button):c.setEnabled(not busy)
        if busy and self.pick_mode:self.cancel_pick()

    def open_last_run(self):
        if self.last_run:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_run)))
        else:self.open_selected_run()
    def open_project_folder(self):
        if self.project:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.root)))
    def set_pick_banner(self,mode):
        if mode is None:
            label='● VIDEO EN MODO SEGURO: clic no altera datos | MAPAS DE COLOR: clic sí añade una muestra'
            stylesheet='background:#12533b;color:#ffffff;border:2px solid #31c48d;padding:7px;font-weight:bold;'
        else:
            targets={'roi':('DOS ESQUINAS DE ROI',2),'ruler':('DOS MARCAS DE REGLA',2),
                     'axis':('EJE DEL MATERIAL',1),'positive':('MUESTRA DE LLAMA: CLICS MÚLTIPLES',None),
                     'background':('MUESTRA DE FONDO: CLICS MÚLTIPLES',None),
                     'anchor':('ANCLA MANUAL DE FRENTE',1)}
            name,need=targets.get(mode,(mode.upper(),None))
            extra=(f' — clic {len(self.picked)+1} de {need}' if need else '')
            label='⚠ MODO DE SELECCIÓN ACTIVO — '+name+extra+' — Esc para cancelar'
            stylesheet='background:#7e3a0b;color:#ffffff;border:3px solid #fbbf24;padding:7px;font-weight:bold;'
        if hasattr(self,'pick_banner'):
            self.pick_banner.setText(label);self.pick_banner.setStyleSheet(stylesheet)
        for panel in (getattr(self,'original',None),getattr(self,'overlay_panel',None),getattr(self,'big_image',None)):
            if panel:panel.setCursor(Qt.CrossCursor if mode else Qt.ArrowCursor)
    def cancel_pick(self):
        self.pick_mode=None;self.picked=[];self.set_pick_banner(None)
        self.msg('Modo de selección cancelado. Navegación segura.')
    def setup_shortcuts(self):
        commands=[('F1',self.show_shortcuts),('Space',self.toggle_play),('J',self.toggle_reverse),('K',self.stop_playback),
                  ('L',self.toggle_play),('Left',lambda:self.set_frame(self.frame_idx-1)),
                  ('Right',lambda:self.set_frame(self.frame_idx+1)),
                  ('Shift+Left',lambda:self.set_frame(self.frame_idx-10)),
                  ('Shift+Right',lambda:self.set_frame(self.frame_idx+10)),
                  ('Home',lambda:self.set_frame(0)),('End',self.go_end),
                  ('Escape',self.cancel_pick),('Ctrl+S',self.save_settings),
                  ('Ctrl+G',lambda:self.pick('ruler')),('Ctrl+R',lambda:self.pick('roi')),
                  ('Ctrl+E',lambda:self.pick('axis')),('Ctrl+1',lambda:self.view_choice.setCurrentIndex(1)),
                  ('Ctrl+2',lambda:self.view_choice.setCurrentIndex(2)),
                  ('Ctrl+3',lambda:self.view_choice.setCurrentIndex(3)),
                  ('Ctrl+4',lambda:self.view_choice.setCurrentIndex(4))]
        for key,action in commands:
            shortcut=QShortcut(QKeySequence(key),self)
            shortcut.setContext(Qt.ApplicationShortcut)
            shortcut.activated.connect(lambda f=action,k=key:self.trigger_shortcut(k,f))
            self._shortcuts.append(shortcut)
    def show_about(self):
        """Identidad visual empaquetada: no depende de recursos externos."""
        dlg=QDialog(self)
        dlg.setWindowTitle('Acerca de kymoFLARE')
        dlg.resize(570,540)
        lay=QVBoxLayout(dlg)
        logo=Path(__file__).resolve().parent/'branding'/'reference'/'logotipo_extendido_con_nombre.png'
        if logo.is_file():
            view=QLabel()
            view.setAlignment(Qt.AlignCenter)
            pm=QPixmap(str(logo))
            view.setPixmap(pm.scaled(510,345,Qt.KeepAspectRatio,Qt.SmoothTransformation))
            lay.addWidget(view)
        title=QLabel('<b>kymoFLARE 0.1-beta</b> — Kymographic flame-front analysis')
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)
        caption=QLabel('Seguimiento óptico reproducible con proyectos, anotaciones, '
                      'segmentación RGB/HSV y datos auditables.\n'
                      'Identidad: violeta / cian / naranja; referencias gráficas guardadas localmente.')
        caption.setWordWrap(True);caption.setAlignment(Qt.AlignCenter)
        lay.addWidget(caption)
        close=QPushButton('Cerrar');close.clicked.connect(dlg.accept)
        lay.addWidget(close)
        dlg.exec()

    def show_shortcuts(self):
        QMessageBox.information(self,'Controles y atajos — kymoFLARE',
            'Espacio / L: reproducir o pausar adelante  |  J: reversa  |  K: pausar\n'
            '← / →: un cuadro  |  Shift+← / Shift+→: diez cuadros  |  Home / End: inicio / final\n'
            'Ctrl+R: ROI  |  Ctrl+G: regla  |  Ctrl+E: eje  |  Esc: cancelar clics\n'
            'Ctrl+1..4: vista ampliada  |  Ctrl+S: guardar.\n\n'
            'VERDE: clic sobre VIDEO no altera datos. ÁMBAR: se esperan clics sobre video.\n'
            'MAPAS: clic izquierdo agrega color virtual; derecho elimina marcador cercano.\n'
            'La reproducción en reversa no modifica los tiempos científicos del CSV.')

    def trigger_shortcut(self,key,action):
        # Do not intercept editing shortcuts while typing into numeric/text fields.
        focus=QApplication.focusWidget()
        # Edición textual protegida; pero botones, selectores y sliders NO bloquean J/K/L/espacio.
        if isinstance(focus,QLineEdit) and key not in ('Escape','Ctrl+S','F1'):
            return
        if isinstance(focus,QTextEdit) and not focus.isReadOnly() and key not in ('Escape','Ctrl+S','F1'):
            return
        # Flechas dentro de editores numericos quedan disponibles para editar el valor.
        if isinstance(focus,(QSpinBox,QDoubleSpinBox)) and key in (
            'Left','Right','Home','End','Shift+Left','Shift+Right'):
            return
        action()
    def refresh_run_list(self,select_run_id=None):
        if not self.project:return
        selected=select_run_id or self.run_list.currentData()
        self.run_list.blockSignals(True);self.run_list.clear()
        for run in self.project.list_runs():
            label=run['label'] or 'sin etiqueta'
            desc=f'{run["run_id"].split("_")[0]} · {label} · '
            desc+=f'{run["n_accepted"]}/{run["n_frames"]} pts' if run['n_accepted'] is not None else 'sin resumen'
            self.run_list.addItem(desc,run['run_id'])
        for i in range(self.run_list.count()):
            if self.run_list.itemData(i)==selected:self.run_list.setCurrentIndex(i);break
        self.run_list.blockSignals(False)
    def selected_run_path(self):
        if not self.project:return None
        rid=self.run_list.currentData()
        if not rid:return None
        folder=self.project.root/'runs'/rid
        return folder if (folder/'manifest.json').is_file() else None
    def open_selected_run(self):
        d=self.selected_run_path()
        if d:QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
    def open_selected_kymogram(self):
        d=self.selected_run_path()
        if d and (d/'kymogram.png').exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(d/'kymogram.png')))
    def open_selected_trajectory(self):
        d=self.selected_run_path()
        if d and (d/'trajectory.png').exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(d/'trajectory.png')))
    def rename_selected_run(self):
        if not self.project:return
        rid=self.run_list.currentData()
        if not rid:return self.msg('Selecciona una ejecución terminada.')
        current=self.project.run_labels().get(rid,'')
        label,ok=QInputDialog.getText(self,'Etiqueta de ejecución','Alias legible:',text=current)
        if ok:
            try:self.project.set_run_label(rid,label);self.refresh_run_list(rid)
            except Exception as exc:self.error(str(exc))
    def msg(self,msg):self.message.setPlainText(msg)
    def error(self,msg):QMessageBox.critical(self,'kymoFLARE — error',msg);self.msg('ERROR: '+msg)
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self,'Proceso activo','Cancela el análisis y espera su interrupción antes de salir.')
            event.ignore();return
        if self.project:self.save_settings()
        if self.video:self.video.close()
        event.accept()


    # ---------------- Explorador de campañas: nivel superior, no altera Project ----------------
    def create_campaign_dock(self):
        """Explorador compacto: acciones avanzadas en un menú, no en tres filas."""
        from PySide6.QtWidgets import QMenu
        self.campaign_dock=QDockWidget('CAMPAÑA',self)
        self.campaign_dock.setObjectName('campaignExplorerDock')
        self.campaign_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(4,4,4,4)
        layout.setSpacing(3)
        controls=QHBoxLayout();controls.setSpacing(3);layout.addLayout(controls)
        for label,tip,fn in [('＋','Nueva muestra',self.add_specimen_dialog),
                             ('＋ Video','Añadir videos enlazados, sin copiarlos',self.add_videos_dialog)]:
            b=QToolButton();b.setText(label);b.setToolTip(tip);b.clicked.connect(fn)
            controls.addWidget(b)
        more=QToolButton();more.setText('⋯');more.setToolTip('Acciones de campaña y ensayo')
        more.setPopupMode(QToolButton.InstantPopup)
        self.campaign_actions_menu=QMenu(more)
        for label,fn in [('Importar proyecto…',self.import_project_dialog),
                         ('Renombrar muestra / ensayo',self.rename_campaign_item),
                         ('Enviar a papelera',self.archive_campaign_item),
                         ('Restaurar…',self.trash_dialog),
                         ('Copiar configuración…',self.copy_profile_dialog),
                         ('Enlazar video original…',self.relink_current_video),
                         ('Exportar CSV de campaña',self.export_campaign_data),
                         ('Resumen de campaña',self.show_campaign_summary),
                         ('Espacio utilizado',self.show_storage_report),
                         ('Actualizar lista',self.refresh_campaign_tree)]:
            self.campaign_actions_menu.addAction(label,fn)
        more.setMenu(self.campaign_actions_menu);controls.addWidget(more)
        controls.addStretch(1)
        self.campaign_tree=QTreeWidget()
        self.campaign_tree.setColumnCount(1)
        self.campaign_tree.setHeaderLabels(['Muestras / ensayos / corridas'])
        self.campaign_tree.setMinimumWidth(175)
        self.campaign_tree.setAlternatingRowColors(True)
        self.campaign_tree.setTextElideMode(Qt.ElideRight)
        self.campaign_tree.itemDoubleClicked.connect(self.open_campaign_tree_item)
        layout.addWidget(self.campaign_tree,1)
        self.campaign_status=self.help_label('Sin campaña')
        self.campaign_status.setWordWrap(True)
        layout.addWidget(self.campaign_status)
        self.campaign_dock.setWidget(panel)
        self.addDockWidget(Qt.LeftDockWidgetArea,self.campaign_dock)
        # El usuario puede recuperar el dock tras cerrar con X.
        view_menu=self.menuBar().addMenu('Ver')
        action=self.campaign_dock.toggleViewAction()
        action.setText('Explorador de campaña')
        view_menu.addAction(action)
        brand_menu=self.menuBar().addMenu('Ayuda')
        brand_menu.addAction('Acerca de kymoFLARE',self.show_about)
        self.campaign_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.campaign_tree.customContextMenuRequested.connect(self.campaign_tree_context)
        try:self.resizeDocks([self.campaign_dock],[250],Qt.Horizontal)
        except (AttributeError,TypeError):pass

    def new_campaign(self):
        if self.busy:return
        folder=QFileDialog.getExistingDirectory(self,'Selecciona la carpeta PADRE de la nueva campaña',
                       kymoflare_workspace())
        if not folder:return
        title,ok=QInputDialog.getText(self,'Campaña nueva','Nombre de campaña:')
        if not ok or not title.strip():return
        from .campaign import slug
        foldername=slug(title)
        try:
            self.load_campaign(Campaign.create(Path(folder)/foldername,title))
        except Exception as e:self.error(str(e))

    def open_campaign(self):
        if self.busy:return
        root=QFileDialog.getExistingDirectory(self,'Abrir campaña con campaign.json',
                        kymoflare_workspace())
        if root:
            try:self.load_campaign(Campaign(root))
            except Exception as e:self.error(str(e))

    def load_campaign(self,campaign):
        if self.busy:raise RuntimeError('No cambiar campaña durante procesamiento')
        self.campaign=campaign
        self.campaign_dock.show()
        self.refresh_campaign_tree()
        self.msg('Campaña abierta: '+str(campaign.root))

    def _selected_campaign_node(self):
        node=self.campaign_tree.currentItem()
        if node is None:return None,None
        payload=node.data(0,Qt.UserRole)
        if isinstance(payload,tuple) and len(payload)==2:return payload
        return None,None

    def _selected_specimen_id(self):
        kind,identifier=self._selected_campaign_node()
        if kind=='specimen':return identifier
        if kind in ('case','run') and self.campaign:
            case_id=identifier if kind=='case' else identifier[0]
            return self.campaign.case(case_id)[0]['specimen_id']
        return None

    def _selected_case_id(self):
        kind,identifier=self._selected_campaign_node()
        return identifier if kind=='case' else identifier[0] if kind=='run' else None

    def add_specimen_dialog(self):
        if not self.campaign:return self.msg('Abre o crea una campaña primero.')
        if self.busy:return
        label,ok=QInputDialog.getText(self,'Añadir muestra','Nombre de la muestra (ej. Tornillo):')
        if not ok or not label.strip():return
        try:self.campaign.add_specimen(label);self.refresh_campaign_tree()
        except Exception as exc:self.error(str(exc))

    def _require_specimen(self):
        if not self.campaign:raise ValueError('Abre una campaña primero')
        spid=self._selected_specimen_id()
        if spid:return spid
        names=[sp['label'] for sp in self.campaign.samples]
        if not names:raise ValueError('Añade primero una muestra a la campaña')
        name,ok=QInputDialog.getItem(self,'Seleccionar muestra','Muestra destino:',names,0,False)
        if not ok:return None
        return next(sp['specimen_id'] for sp in self.campaign.samples if sp['label']==name)

    def add_videos_dialog(self):
        if self.busy:return
        try:spid=self._require_specimen()
        except Exception as exc:return self.error(str(exc))
        if not spid:return
        files,_=QFileDialog.getOpenFileNames(self,'Videos para esta muestra','','Videos (*.mp4 *.mov *.avi *.mkv)')
        if not files:return
        done=[];failed=[]
        for file in files:
            try:done.append(self.campaign.add_video(spid,file))
            except Exception as exc:failed.append(f'{Path(file).name}: {exc}')
        self.refresh_campaign_tree(done[-1] if done else None)
        if failed:QMessageBox.warning(self,'Importación parcial','Videos importados: '+str(len(done))+'\nErrores:\n'+'\n'.join(failed))
        else:self.msg(f'{len(done)} videos ENLAZADOS sin copias. SHA-256 registrado. No cambies los originales sin reenlazar.')

    def import_project_dialog(self):
        if self.busy:return
        try:spid=self._require_specimen()
        except Exception as exc:return self.error(str(exc))
        if not spid:return
        root=QFileDialog.getExistingDirectory(self,'Seleccionar proyecto anterior (project.json)')
        if not root:return
        try:
            prior=Project(root);original=None
            if prior.meta.get('schema_version')==1:
                QMessageBox.information(self,'Importar proyecto antiguo',
                    'El proyecto anterior conserva un video interno.\n'
                    'Selecciona ahora el VIDEO ORIGINAL externo (mismo SHA-256). '
                    'Se importarán datos y corridas, pero NO se copiará el video.')
                original,_=QFileDialog.getOpenFileName(self,'Seleccionar video original','',
                                                       'Videos (*.mp4 *.mov *.avi *.mkv)')
                if not original:return
            case_id=self.campaign.import_project(spid,root,source_video=original)
            self.refresh_campaign_tree(case_id)
            self.msg('Proyecto importado: corridas conservadas; video original enlazado sin copiar.')
        except Exception as exc:self.error(str(exc))

    def relink_current_video(self):
        if self.busy:return
        project=self.project
        if not project and self.campaign:
            kind,ident=self._selected_campaign_node()
            if kind=='run':kind,ident='case',ident[0]
            if kind=='case':project=self.campaign.open_project(ident)
        if not project:return self.msg('Selecciona un ensayo con video.')
        file,_=QFileDialog.getOpenFileName(self,'Video ORIGINAL para reenlazar (se verifica SHA-256)',
                                          str(Path.home()),'Videos (*.mp4 *.mov *.avi *.mkv)')
        if not file:return
        try:
            legacy=project.meta['schema_version']==1
            release=False
            if legacy:
                release=(QMessageBox.question(self,'Liberar copia interna',
                     'Se verificará el SHA-256 del video original.\n\n'
                     '¿Eliminar después la copia EMBEBIDA del proyecto para ahorrar espacio?\n'
                     'Las corridas, anotaciones y calibraciones NO se eliminan.\n'
                     'Si respondes No, seguirá existiendo la copia interna.')==QMessageBox.Yes)
            project.bind_external(file,remove_embedded=release)
            if self.project and self.project.root==project.root:
                self.load_project(Project(project.root))
            if self.campaign:self.refresh_campaign_tree()
            self.msg('Video verificado y enlazado sin duplicación.'+
                     (' Copia interna liberada.' if release else ''))
        except Exception as exc:self.error(str(exc))

    def refresh_campaign_tree(self,select_case_id=None):
        if not hasattr(self,'campaign_tree') or not self.campaign:return
        old=self._selected_case_id()
        select_case_id=select_case_id or old
        expanded=set()
        root=self.campaign_tree.invisibleRootItem()
        for i in range(root.childCount()):
            node=root.child(i)
            if node.isExpanded():expanded.add(node.data(0,Qt.UserRole))
        self.campaign_tree.blockSignals(True)
        self.campaign_tree.clear()
        n_cases=n_runs=0
        selected=None
        for sp in self.campaign.samples:
            sample_item=QTreeWidgetItem([f'{sp["label"]} ({len(sp["cases"])})'])
            sample_item.setData(0,Qt.UserRole,('specimen',sp['specimen_id']))
            self.campaign_tree.addTopLevelItem(sample_item)
            sample_item.setExpanded(not expanded or ('specimen',sp['specimen_id']) in expanded)
            for c in sp['cases']:
                n_cases+=1
                state=self.campaign.case_status(c['case_id'])
                symbol={'analizado':'●','configurado':'◐','pendiente_calibracion':'○',
                        'incompleto':'!','requiere_reanalisis':'↻','falta_proyecto':'×','sin_video_original':'⚠','error':'×'}.get(state,'?')
                item=QTreeWidgetItem([symbol+' '+c['label']])
                item.setData(0,Qt.UserRole,('case',c['case_id']))
                item.setToolTip(0,state.replace('_',' ')+'\n'+c['relative_project'])
                colors={'analizado':'#267b50','configurado':'#b2770c',
                        'pendiente_calibracion':'#697786','requiere_reanalisis':'#a65a12','incompleto':'#a65a12','sin_video_original':'#a12727','error':'#a12727'}
                item.setForeground(0,QBrush(QColor(colors.get(state,'#697786'))))
                sample_item.addChild(item)
                if c['case_id']==select_case_id:selected=item
                try:run_records=self.campaign.open_project(c['case_id']).list_runs()
                except Exception:run_records=[]
                for run in run_records:
                    n_runs+=1
                    title=run['label'] or run['run_id']
                    child=QTreeWidgetItem([f'↳ {title}'])
                    child.setToolTip(0,f'{run["n_accepted"] or 0} posiciones · {run["run_id"]}')
                    child.setData(0,Qt.UserRole,('run',(c['case_id'],run['run_id'])))
                    item.addChild(child)
                item.setExpanded(c['case_id']==select_case_id or ('case',c['case_id']) in expanded)
        if selected:self.campaign_tree.setCurrentItem(selected)
        self.campaign_tree.blockSignals(False)
        self.campaign_tree.header().setStretchLastSection(True)
        self.campaign_status.setText(f'{self.campaign.index["title"]} · {len(self.campaign.samples)} muestras '
                                     f'· {n_cases} videos · {n_runs} ejecuciones')

    def sync_case_selection(self):
        if not self.campaign or not self.project:return
        for sp in self.campaign.samples:
            for case in sp['cases']:
                if self.campaign.project_path(case['case_id'])==self.project.root:
                    self.current_case_id=case['case_id'];self.refresh_campaign_tree(case['case_id']);return
        self.current_case_id=None

    def open_campaign_tree_item(self,item,column):
        if self.busy:return self.msg('Termina o cancela el análisis antes de cambiar de ensayo.')
        kind,value=item.data(0,Qt.UserRole)
        if kind=='case':
            try:
                self.load_project(self.campaign.open_project(value))
                self.current_case_id=value
            except FileNotFoundError as exc:self.msg(str(exc))
            except Exception as exc:self.error(str(exc))
        elif kind=='run':
            case_id,run_id=value
            project=self.campaign.open_project(case_id)
            if project.video_available():
                try:
                    self.load_project(project)
                    self.current_case_id=case_id
                except (FileNotFoundError,IOError):
                    self.msg('Video desconectado o modificado. Mostrando resultados sellados sin reproducirlo.')
            # Se pueden consultar kymogramas históricos sin el archivo original.
            try:self.preview_run_in_app(project.root/'runs'/run_id)
            except Exception as exc:self.error(str(exc))

    def preview_run_in_app(self,run_dir):
        run_dir=Path(run_dir)
        if not (run_dir/'manifest.json').exists():return self.error('Corrida sin manifiesto completo')
        dialog=QDialog(self);dialog.setWindowTitle('Resultados: '+run_dir.name)
        dialog.resize(1030,760)
        col=QVBoxLayout(dialog)
        tabs=QTabWidget();col.addWidget(tabs,1)
        for title,filename in [('Kymograma','kymogram.png'),('Trayectoria','trajectory.png'),
                               ('Control visual','visual_control.jpg')]:
            file=run_dir/filename
            if not file.is_file():continue
            image=cv2.imread(str(file))
            if image is None:continue
            sc=QScrollArea();sc.setWidgetResizable(True)
            pane=ImagePanel(title+' — rueda zoom, botón central arrastrar')
            pane.setMinimumSize(750,490);pane.show_bgr(image)
            sc.setWidget(pane);tabs.addTab(sc,title)
        summary=QTextEdit();summary.setReadOnly(True)
        summary.setPlainText((run_dir/'summary.json').read_text(encoding='utf8') if
                             (run_dir/'summary.json').is_file() else 'Sin resumen')
        tabs.addTab(summary,'Resumen JSON')
        buttons=QHBoxLayout();col.addLayout(buttons)
        openfolder=QPushButton('Abrir carpeta de esta ejecución')
        openfolder.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(run_dir))))
        buttons.addWidget(openfolder)
        close=QPushButton('Cerrar');close.clicked.connect(dialog.accept);buttons.addWidget(close)
        dialog.exec()

    def copy_profile_dialog(self):
        if self.busy:return
        if not self.campaign:return self.msg('Abre una campaña primero.')
        source_id=self._selected_case_id() or self.current_case_id
        if not source_id:return self.msg('Selecciona un ensayo de origen en el explorador.')
        if self.project:self.save_settings()
        self.auto_save.stop();self.tree_refresh_timer.stop()
        try:src_sp,src_case=self.campaign.case(source_id)
        except Exception as exc:return self.error(str(exc))
        dialog=QDialog(self);dialog.setWindowTitle('Copiar configuración desde '+src_case['label']);dialog.resize(570,520)
        lay=QVBoxLayout(dialog)
        explain=self.help_label('Esta acción COPIA parámetros, NO videos, anclas, exclusiones ni resultados. '
            'Cada destino conserva sus mediciones antiguas. Al copiar geometría tendrás que revisarla visualmente.')
        lay.addWidget(explain)
        scope=ScrollSafeComboBox();scope.addItem('Solo color (recomendado)','color')
        scope.addItem('Color + seguimiento','color_tracking')
        scope.addItem('Completa: incluye geometría (misma resolución)','full')
        lay.addWidget(scope)
        lay.addWidget(QLabel('Selecciona los ensayos de DESTINO:'))
        ls=QListWidget();lay.addWidget(ls,1)
        for sp in self.campaign.samples:
            for case in sp['cases']:
                if case['case_id']==source_id:continue
                item=QListWidgetItem(f'{sp["label"]} / {case["label"]}')
                item.setData(Qt.UserRole,case['case_id'])
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                ls.addItem(item)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        if dialog.exec()!=QDialog.Accepted:return
        ids=[ls.item(i).data(Qt.UserRole) for i in range(ls.count()) if ls.item(i).checkState()==Qt.Checked]
        if not ids:return self.msg('No elegiste ningún destino.')
        selected_scope=scope.currentData()
        # Preflight all destinations before writing any, preventing partial copies for incompatible resolution.
        if selected_scope=='full':
            source_geo=self.campaign.open_project(source_id).config.geometry
            for dest in ids:
                dstgeo=self.campaign.open_project(dest).config.geometry
                if (source_geo.frame_width,source_geo.frame_height)!=(dstgeo.frame_width,dstgeo.frame_height):
                    return self.error('Copiado cancelado: tamaños distintos en un destino; usa solo color.')
        question=(f'¿Copiar {selected_scope} de {src_case["label"]} a {len(ids)} ensayo(s)?\n'
                  'Las configuraciones de destino cambiarán, pero sus corridas anteriores quedan intactas.')
        if QMessageBox.question(self,'Confirmar copia',question)!=QMessageBox.Yes:return
        try:
            copied=self.campaign.copy_configuration(source_id,ids,selected_scope)
            if self.project and self.current_case_id in copied:
                self.project=Project(self.project.root);self.load_controls();self.refresh()
            self.refresh_campaign_tree()
            self.msg(f'Configuración copiada a {len(copied)} ensayos; revisar calibración y máscara antes de analizar.')
        except Exception as exc:self.error(str(exc))


    def campaign_tree_context(self, pos):
        if not self.campaign:return
        item=self.campaign_tree.itemAt(pos)
        if item:
            self.campaign_tree.setCurrentItem(item)
        from PySide6.QtWidgets import QMenu
        menu=QMenu(self)
        menu.addAction('Renombrar muestra / ensayo',self.rename_campaign_item)
        menu.addAction('Enviar a papelera',self.archive_campaign_item)
        menu.addSeparator()
        menu.addAction('Restaurar desde papelera…',self.trash_dialog)
        menu.addAction('Reenlazar video…',self.relink_current_video)
        menu.addAction('Mostrar explorador',self.campaign_dock.show)
        menu.exec(self.campaign_tree.viewport().mapToGlobal(pos))

    def rename_campaign_item(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        if self.busy:return
        kind,ident=self._selected_campaign_node()
        if kind=='run':kind,ident='case',ident[0]
        if kind not in ('specimen','case'):
            return self.msg('Selecciona una muestra o ensayo (no una corrida).')
        if kind=='specimen':old=self.campaign.specimen(ident)['label']
        else:old=self.campaign.case(ident)[1]['label']
        new,ok=QInputDialog.getText(self,'Cambiar nombre visible','Nombre nuevo:',text=old)
        if not ok or not new.strip() or new.strip()==old:return
        try:
            if kind=='specimen':self.campaign.rename_specimen(ident,new)
            else:self.campaign.rename_case(ident,new)
            self.refresh_campaign_tree(ident if kind=='case' else None)
            self.msg('Nombre actualizado; rutas, videos, hashes y corridas NO cambiaron.')
        except Exception as exc:self.error(str(exc))

    def archive_campaign_item(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        if self.busy:return
        kind,ident=self._selected_campaign_node()
        if kind=='run':kind,ident='case',ident[0]
        if kind not in ('specimen','case'):
            return self.msg('Selecciona una muestra o un ensayo.')
        if kind=='specimen':
            obj=self.campaign.specimen(ident)
            name=obj['label'];count=len(obj['cases'])
            detail=f'La muestra contiene {count} ensayo(s).'
        else:
            name=self.campaign.case(ident)[1]['label'];detail='El ensayo conservará todos sus datos.'
        question=(f'¿Enviar «{name}» a la papelera de la campaña?\n{detail}\n\n'
                  'Los datos permanecerán en disco y podrán restaurarse. '
                  'Esta operación NO recupera espacio hasta vaciar la papelera.')
        if QMessageBox.question(self,'Archivar de forma reversible',question)!=QMessageBox.Yes:return
        try:
            if self.project:self.save_settings()
            self.auto_save.stop();self.debounce.stop()
            # Desacoplar el caso cargado ANTES de enviarlo a papelera.
            affected=({c['case_id'] for c in obj['cases']} if kind=='specimen' else {ident})
            if self.current_case_id in affected:
                self.stop_playback()
                if self.video:self.video.close()
                self.video=None;self.project=None;self.frame_bgr=None
                self.setEnabledControls(False)
                self.path_label.setText('Sin proyecto activo')
            if kind=='specimen':self.campaign.archive_specimen(ident)
            else:self.campaign.archive_case(ident)
            self.current_case_id=None
            self.refresh_campaign_tree()
            self.msg(f'Archivado «{name}». Usa Restaurar… para deshacer.')
        except Exception as exc:self.error(str(exc))

    def trash_dialog(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        if self.busy:return
        entries=self.campaign.trash_items()
        if not entries:return self.msg('La papelera está vacía.')
        labels=[]
        for e in entries:
            if e['kind']=='specimen':
                name=e['specimen']['label'];type_='Muestra';count=len(e['specimen']['cases'])
            else:
                name=e['case']['label'];type_='Ensayo';count=1
            labels.append(f'{type_}: {name} · {count} caso(s) · {e["trash_id"][:8]}')
        choice,ok=QInputDialog.getItem(self,'Papelera de la campaña','Selecciona elemento:',labels,0,False)
        if not ok:return
        e=entries[labels.index(choice)]
        action,ok=QInputDialog.getItem(self,'¿Qué hacer?','Acción:',
                            ['Restaurar (conservar archivos)','ELIMINAR DEFINITIVAMENTE archivos'],0,False)
        if not ok:return
        try:
            if action.startswith('Restaurar'):
                self.campaign.restore(e['trash_id'])
                self.msg('Elemento restaurado con todos sus proyectos y corridas.')
            else:
                confirmation,ok=QInputDialog.getText(self,'BORRADO DEFINITIVO',
                    'Se eliminarán físicamente los archivos DEL PROYECTO y sus corridas;\nel video ORIGINAL enlazado NO se eliminará.\n'
                    'Para confirmar escribe: ELIMINAR DEFINITIVAMENTE')
                if not ok:return
                deleted=self.campaign.purge_trash(e['trash_id'],confirmation)
                self.msg(f'Borrado definitivo completado: {deleted} proyecto(s).')
            self.refresh_campaign_tree()
        except Exception as exc:self.error(str(exc))

    def export_campaign_data(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        if self.busy:return self.msg('Termina el análisis actual.')
        if self.project:self.save_settings()
        self.auto_save.stop()
        try:
            output=dataset_export(self.campaign)
            self.msg(f'Exportación creada: {output}\n'
                     'Tablas centrales: cases.csv, runs.csv, positions.csv, '
                     'candidates.csv y segments.csv. No se duplicaron los videos.')
            if QMessageBox.question(self,'Exportación terminada',
                'Se exportaron los datos a:\n'+str(output)+'\n\n¿Abrir carpeta?')==QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(output)))
        except Exception as exc:self.error(str(exc))

    def show_campaign_summary(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        from collections import Counter
        lines=[f'CAMPAÑA: {self.campaign.index["title"]}',
               f'Esquema: {self.campaign.index["schema_version"]} · {len(self.campaign.samples)} muestras',
               f'Papelera reversible: {len(self.campaign.trash_items())} elementos',
               '', 'MUESTRA                    ENSAYOS     EJECUCIONES   ESTADOS']
        totals=Counter()
        for sp in self.campaign.samples:
            statuses=Counter(self.campaign.case_status(c['case_id']) for c in sp['cases'])
            runs=0
            for c in sp['cases']:
                try:runs+=len(self.campaign.open_project(c['case_id']).list_runs())
                except Exception:pass
            totals.update(statuses)
            status_text=', '.join(f'{key}: {value}' for key,value in statuses.items()) or 'sin ensayos'
            lines.append(f'{sp["label"][:23]:<25} {len(sp["cases"]):>4}        {runs:>4}        {status_text}')
        lines.extend(['','RESUMEN GLOBAL:']+[f'  {key}: {value}' for key,value in sorted(totals.items())])
        lines.extend(['','Las ejecuciones son registros históricos. No se han recalculado velocidades.',
                      'Usa «Exportar datos» para obtener las tablas consolidadas.'])
        dialog=QDialog(self);dialog.setWindowTitle('Resumen de campaña')
        dialog.resize(850,520);lay=QVBoxLayout(dialog)
        info=QTextEdit();info.setReadOnly(True);info.setPlainText('\n'.join(lines))
        lay.addWidget(info,1)
        b=QPushButton('Cerrar');b.clicked.connect(dialog.accept);lay.addWidget(b)
        dialog.exec()

    def show_storage_report(self):
        if not self.campaign:return self.msg('Abre una campaña.')
        if self.busy:return
        try:
            report=storage_report(self.campaign)
            mib=lambda x:f'{x/1048576:.2f} MiB'
            lines=[f'Campaña: {report["campaign"]}',
                f'Ensayos activos: {report["active_case_count"]}',
                f'Videos EMBEBIDOS: {report["video_files"]}; archivos de origen únicos: {report["unique_video_count"]}',
                f'Copias de video DENTRO de proyectos: {mib(report["video_bytes"])}',
                f'Otros datos de proyectos: {mib(report["other_case_bytes"])}',
                f'Copias embebidas redundantes: {mib(report["duplicate_video_bytes"])}'
                ,f'Fuentes enlazadas sin acceso: {len(report.get("offline_video_references",[]))}',
                '', 'DUPLICADOS DE VIDEO (SHA-256):']
            for duplicate in report['duplicate_groups']:
                lines.append(f'\n{duplicate["sha256"][:16]} · {duplicate["copies"]} copias')
                lines.extend(f'  {c["specimen"]} / {c["case"]}' for c in duplicate['cases'])
            lines+=['','POR ENSAYO:']
            lines.extend(f'{c["specimen"]} / {c["case"]}: {mib(c["bytes"])}; '
                         f'{c["run_count"]} corridas' for c in report['cases'])
            lines.append('\nNingún archivo se elimina durante este diagnóstico.')
            dialog=QDialog(self);dialog.setWindowTitle('Espacio y duplicados — campaña')
            dialog.resize(780,650);lay=QVBoxLayout(dialog)
            info=QTextEdit();info.setReadOnly(True);info.setPlainText('\n'.join(lines));lay.addWidget(info,1)
            b=QPushButton('Cerrar');b.clicked.connect(dialog.accept);lay.addWidget(b)
            dialog.exec()
        except Exception as exc:self.error(str(exc))


def main():
    app=QApplication(sys.argv)
    app.setDesktopFileName('kymoflare')
    app.setApplicationName('kymoflare')
    app.setApplicationDisplayName('kymoFLARE')
    app.setOrganizationName('kymoFLARE')
    brand = Path(__file__).resolve().parent / 'branding'
    icon_file = brand / 'icons' / 'kymoflare_256.png'
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))
    style_file = brand / 'theme' / 'kymoflare.qss'
    if style_file.is_file():
        app.setStyleSheet(style_file.read_text(encoding='utf-8'))
    win=MainWindow()
    if icon_file.is_file():
        win.setWindowIcon(QIcon(str(icon_file)))
    win.show()
    sys.exit(app.exec())
