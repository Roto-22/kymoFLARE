"""Decodificación secuencial determinista con OpenCV; tiempos = índice/fps nominal."""
from pathlib import Path
import cv2
import math

class VideoSource:
    def __init__(self,path):
        self.path=Path(path)
        self.cap=cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():raise OSError(f'No se pudo abrir video: {self.path}')
        self.fps=float(self.cap.get(cv2.CAP_PROP_FPS))
        self.frames=int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.width=int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height=int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if not math.isfinite(self.fps) or self.fps<=0 or self.width<=0 or self.height<=0:
            self.close();raise ValueError('Metadatos del video inválidos')
    def frame(self,index):
        index=max(0,min(int(index), max(self.frames-1,0)))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES,index)
        ok,f=self.cap.read()
        if not ok or f is None:raise IOError(f'No se pudo decodificar fotograma {index}')
        return f
    def iter_frames(self):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES,0)
        i=0
        while True:
            ok,frame=self.cap.read()
            if not ok:break
            yield i,frame
            i+=1
    def close(self): self.cap.release()
    def __enter__(self):return self
    def __exit__(self,*args): self.close()
