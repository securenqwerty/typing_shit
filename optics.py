"""Оптика в разрешении экрана и обратная проекция для указателя."""
import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pygame
from PIL import Image, ImageFilter

from config import WIDTH, HEIGHT


def ease_out_cubic(t):
    return 1 - (1 - max(0., min(1., t))) ** 3


def channel(layer, index=1):
    # Меню и поле монохромные. Достаточно фильтровать один канал яркости.
    source = layer if layer.get_pitch() == 4*layer.get_width() else layer.copy()
    return Image.frombuffer("RGBA", source.get_size(), source.get_buffer(), "raw", "RGBA", 0, 1).getchannel(index)


_workers = ThreadPoolExecutor(max_workers=8, thread_name_prefix="optics")
_palette = [(v,v,v) for v in range(256)]


def monochrome(image):
    indexed = pygame.image.frombuffer(image.tobytes(), image.size, "P")
    indexed.set_palette(_palette)
    plane = pygame.Surface(image.size)
    plane.blit(indexed,(0,0))
    return plane


def bands(image):
    step = max(96, math.ceil(image.height/8))
    return [(y,min(image.height,y+step)) for y in range(0,image.height,step)]


def filter_band(task):
    image, radius, y, end = task
    # Запас вокруг полосы больше опоры трёх проходов GaussianBlur.
    border = math.ceil(4*radius)+4
    top = max(0, y-border)
    part = image.crop((0,top,image.width,min(end+border,image.height)))
    box = part.getbbox()
    if not box:
        return None
    left,high,right,low = box
    left = max(0,left-border)
    right = min(image.width,right+border)
    first = max(0,high-border)
    last = min(part.height,low+border)
    target = part.crop((left,first,right,last)).filter(ImageFilter.GaussianBlur(radius))
    start = max(y-top,first)
    stop = min(end-top,last)
    if start < stop:
        return target.crop((0,start-first,right-left,stop-first)), (left,start+top)


def gaussian_layers(*layers):
    tasks = [(im,r,y,end) for im,r in layers for y,end in bands(im)]
    work = iter(_workers.map(filter_band,tasks))
    results = []
    for im,_ in layers:
        target = Image.new("L", im.size)
        for _ in bands(im):
            result = next(work)
            if result:
                target.paste(*result)
        results.append(target)
    return results


def defocus(layer, radius):
    """Дробный радиус в физических пикселях. Размер и сетка пикселей неизменны."""
    if radius <= 0:
        return layer
    alpha = bool(layer.get_masks()[3])
    mask = channel(layer, 3 if alpha else 1)
    if mask.width*mask.height > 100000:
        mask, = gaussian_layers((mask,radius))
    else:
        mask = mask.filter(ImageFilter.GaussianBlur(radius))
    if alpha:
        white = Image.new("L", mask.size, 255)
        rgba = Image.merge("RGBA", (white, white, white, mask))
        return pygame.image.frombuffer(rgba.tobytes(), mask.size, "BGRA")
    return monochrome(mask)


class Perspective:
    """Настоящая 3D-камера (позиция + взгляд): меню и дождь неподвижны в пространстве,
    движется и поворачивается сама камера."""

    def __init__(self):
        self.yaw = self.pitch = 0.
        self.matrix = self.inverse = np.eye(3)
        self.play = self.dolly = 0.
        self.orbit = pygame.Vector2()
        self.scale = 1.
        self._cam_pos = np.zeros(3)
        self._cam_rot = np.eye(3)
        self._cam_dist = 1.0
        self._focal = 1.0

    def update(self, dt, focus, playing, zoom=1.):
        x = max(-1, min(1, focus[0]/(WIDTH/2)-1))
        y = max(-1, min(1, focus[1]/(HEIGHT/2)-1))
        gain = 1 - math.exp(-dt*5.8)
        self.play += (float(playing)-self.play)*gain
        self.yaw += (-x*(.098 if playing else .235)-self.yaw)*gain
        self.pitch += (y*(.078 if playing else .165)-self.pitch)*gain
        self.compose(zoom)

    def compose(self, zoom):
        aspect = HEIGHT / WIDTH
        self.dolly = self.play * (1 - 1 / zoom)
        # Позиция 3D-камеры в пространстве (меню неподвижно стоит в плоскости z = cam_dist).
        cam_dist = 1.0
        amp = 0.68 if self.play < 0.5 else (0.68 * (1 - self.play) + 0.32 * self.play)
        sy, sp = math.sin(self.yaw), math.sin(self.pitch)
        cx = -amp * sy
        cy = amp * aspect * sp
        cz = self.dolly * 0.85
        cam_pos = np.array([cx, cy, cz], dtype=float)
        # Камера поворачивается, глядя почти в центр неподвижного меню (легкое отставание даёт живой сдвиг).
        look_follow = 0.22
        target = np.array([cx * look_follow, cy * look_follow, cam_dist], dtype=float)
        fwd = target - cam_pos
        fwd /= np.linalg.norm(fwd)
        world_down = np.array([0.0, 1.0, 0.0])
        right = np.cross(world_down, fwd)
        right /= np.linalg.norm(right)
        down = np.cross(fwd, right)
        R = np.vstack([right, down, fwd])

        # Матрица гомографии для неподвижной плоскости меню P(u, v) = (u-0.5, (v-0.5)*aspect, cam_dist)
        plane_scale = 1.0 if self.play < 0.001 else (1.0 * (1 - self.play) + 0.84 * self.play)
        focal = cam_dist * plane_scale / max(0.35, 1.0 - cz)
        # Перевод (u, v, 1) -> (x_w, y_w, z_w) в координатах относительно камеры
        to_world = np.array([
            [1.0, 0.0, -0.5 - cx],
            [0.0, aspect, -0.5 * aspect - cy],
            [0.0, 0.0, cam_dist - cz],
        ])
        K = np.array([
            [focal, 0.0, 0.5],
            [0.0, focal / aspect, 0.5],
            [0.0, 0.0, 1.0],
        ])
        H = K @ R @ to_world

        # Подгоняем масштаб, чтобы все 4 угла меню оставались в пределах экрана
        max_extent = 0.5
        for iu in (0.0, 1.0):
            for iv in (0.0, 1.0):
                px, py, pw = H @ (iu, iv, 1.0)
                if pw > 1e-4:
                    max_extent = max(max_extent, abs(px / pw - 0.5), abs(py / pw - 0.5))
        if max_extent > 0.5001:
            shrink = 0.495 / max_extent
            focal *= shrink
            K[0, 0] = focal
            K[1, 1] = focal / aspect
            H = K @ R @ to_world

        # В игре прижимаем всю нижнюю кромку поля (v = 1) ровно к низу экрана (y = 1)
        pin = min(1.0, self.play * 1.1)
        self._pin_shift_y = 0.0
        if pin > 0.0:
            H[1, 0] += pin * (H[2, 0] - H[1, 0])
            target_sum = H[2, 1] + H[2, 2]
            current_sum = H[1, 1] + H[1, 2]
            H[1, 2] += pin * (target_sum - current_sum)

        self._cam_pos = cam_pos
        self._cam_rot = R
        self._cam_dist = cam_dist
        self._focal = focal
        self.scale = focal
        self.orbit.update(cx * WIDTH, cy * HEIGHT)
        self.matrix = H
        self.inverse = np.linalg.inv(self.matrix)

    def to_plane(self, x, y, depth):
        """Обратная совместимость: проекция точки на плоскость z=1."""
        px, py, size = self.project(x, y, depth)
        return px, py, size

    def project(self, x, y, depth=1.):
        """Единая 3D-проекция для всех слоёв (дождь за меню, плоскость меню, дождь перед меню)."""
        if abs(depth - 1.0) < 1e-6:
            u, v, w = self.matrix @ (x / WIDTH, y / HEIGHT, 1.0)
            return WIDTH * u / w, HEIGHT * v / w, self._focal / w
        aspect = HEIGHT / WIDTH
        wx = (x / WIDTH - 0.5) * depth
        wy = (y / HEIGHT - 0.5) * aspect * depth
        wz = self._cam_dist * depth
        p_cam = self._cam_rot @ (np.array([wx, wy, wz]) - self._cam_pos)
        zc = max(0.08, p_cam[2])
        u = 0.5 + self._focal * p_cam[0] / zc
        v = 0.5 + (self._focal / aspect) * p_cam[1] / zc + getattr(self, "_pin_shift_y", 0.0)
        size = self._focal / zc
        return WIDTH * u, HEIGHT * v, size

    def unproject(self, viewport, point):
        u = (point[0]-viewport.x)/viewport.w
        v = (point[1]-viewport.y)/viewport.h
        x,y,w = self.inverse @ (u,v,1)
        return round(WIDTH*x/w), round(HEIGHT*y/w)

    def on_screen(self, viewport, screen, amount):
        """Расширяем плоскость меню до краёв экрана без растяжения интерфейса."""
        frame = np.array([[viewport.w/screen.w, 0, viewport.x/screen.w],
                          [0, viewport.h/screen.h, viewport.y/screen.h],
                          [0, 0, 1]])
        plane = Perspective()
        if amount:
            transform = np.eye(3)*(1-amount) + self.matrix*amount
            plane.matrix = frame @ transform @ np.linalg.inv(frame)
            plane.inverse = np.linalg.inv(plane.matrix)
        return plane

    def warp(self, layer):
        if np.array_equal(self.inverse, np.eye(3)):
            return layer
        w,h = layer.get_size()
        inv = np.diag([w,h,1]) @ self.inverse @ np.diag([1/w,1/h,1])
        source = channel(layer)

        def warp_band(bounds):
            y,end = bounds
            local = inv.copy()
            local[:,2] += y*inv[:,1]
            coeff = (local/local[2,2]).ravel()[:8]
            return source.transform((w,end-y),Image.Transform.PERSPECTIVE,coeff,
                                    resample=Image.Resampling.BILINEAR), (0,y)

        target = Image.new("L",source.size)
        for part, pos in _workers.map(warp_band,bands(source)):
            target.paste(part,pos)
        return monochrome(target)


def dissolve(page, previous, t):
    """Для программного режима смешиваем два одноцветных слоя после размытия."""
    r = 4.5 * page.get_width()/WIDTH
    old, new = channel(previous), channel(page)
    if old.size != new.size:
        old = old.resize(new.size, Image.Resampling.LANCZOS)
    old, new = gaussian_layers((old,r*t),(new,r*(1-t)))
    page.blit(monochrome(Image.blend(old,new,t)),(0,0))
