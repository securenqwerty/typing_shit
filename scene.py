"""Общее пространство слов, камеры, разрушаемого пола и экрана итогов."""
from bisect import bisect_right
import math
import random

import pygame

from config import WIDTH, HEIGHT, HUD_HEIGHT, FLOOR_H, GROUND_Y, GameMode
from optics import Perspective, ease_out_cubic
from word_physics import Body, STEP, ink, step
from ui import FONTS, field_point, field_scale, raster_text

WHITE = (255,)*3
GREY = (165,)*3
FALL_TIME = 2.05
REPAIR_TIME = .42
MENU_APPROACH = 1.03


def smooth(x):
    x = min(1, max(0, x))
    return x*x*(3-2*x)


class Camera:
    def __init__(self, floor):
        self.floor = floor
        self.x, self.y = WIDTH/2, HEIGHT/2
        self.zoom = 1.
        self.targets = ()
        self.transition = pygame.Vector2()

    def update(self, game, dt):
        active = tuple(e for e in game.targets if e is not None)
        zoom = 1.
        if active:
            cx = sum(e.center()[0] for e in active)/len(active)
            cy = sum(e.center()[1] for e in active)/len(active)
            if active != self.targets:
                # При смене цели сохраняем непрерывность положения камеры.
                self.transition.update(self.x-cx,self.y-cy)
                if self.zoom < 1.001:
                    self.transition.update(0,0)
            self.transition *= math.exp(-dt*12)
            self.x, self.y = cx+self.transition.x, cy+self.transition.y
            zoom = 1.155 if len(active)==1 else 1.10
        self.targets = active
        self.zoom += (zoom-self.zoom)*(1-math.exp(-dt*(6 if active else 5)))
        if not active and self.zoom < 1.0001:
            self.zoom = 1.

    def point(self, x, y):
        """Единая проекция мира. Центр увеличения остаётся на месте."""
        return self.x+(x-self.x)*self.zoom, self.y+(y-self.y)*self.zoom

    def project(self, e):
        x,y = self.point(*e.center())
        return x,y,self.zoom

    def word(self, surf, e, blind):
        k = field_scale(surf)*self.zoom
        x,y,_ = self.project(e)
        focused = e.targeted_by is not None
        opacity = round((e.blind_alpha() if blind else 255)*smooth((y-HUD_HEIGHT+15)/36))
        if not opacity:
            return
        available = surf.get_width()/field_scale(surf)-20
        scale = k*min(1.,available/max(1,e.text_size()[0]))
        image = raster_text(e.word,e.font,WHITE,scale)
        w,h = image.get_size()
        box = image.get_rect(center=field_point(surf,x,y))
        length = 0
        if focused and e.typed_text:
            length = round(w*e.font.size(e.typed_text)[0]/max(1,e.font.size(e.word)[0]))
            image = image.copy()
            image.fill(GREY,(0,0,length,h),special_flags=pygame.BLEND_RGB_MULT)
        image.set_alpha(opacity)
        surf.blit(image,box)
        if focused:
            pygame.draw.rect(surf, WHITE, (box.x+length,box.y+h*.88,max(2,round(12*k)),max(1,round(1.6*k))))
        marks = {"trap":"!", "sprinter":"»", "bonus":"+", "boss":f"×{e.lives}"}
        if e.shielded:
            marks["shield"] = "×2"
        if e.lives > 1:
            marks["tank"] = f"×{e.lives}"
        if e.kind == "regen":
            marks["regen"] = str(max(1,math.ceil(e.regen_time-e.idle_timer)))
        mark = marks.get(e.kind, "")
        if e.owner is not None:
            mark = f"P{e.owner+1} {mark}"
        if mark:
            badge = raster_text(mark,FONTS.small,WHITE if e.kind=="trap" else GREY,k)
            badge.set_alpha(opacity)
            surf.blit(badge,badge.get_rect(midbottom=(box.centerx,box.top)))
        if e.shielded or e.kind == "trap":
            pygame.draw.line(surf,GREY,box.bottomleft,box.bottomright,max(1,round(2*k)))


class Floor:
    def __init__(self, size=(WIDTH,HEIGHT)):
        self.bodies = []
        self.remainder = self.quiet = 0.
        self.resize(size)
        self.hits = []
        self.loose = []
        self.pieces = []
        self.time = 0.
        self.words = []
        self.cache_key = self.layout_key = None
        self.rewinding = False
        self.damage = 0.
        self.return_pose = (0.,0.,0.)
        self.impact_speed = 0.

    def hit(self, x, word, speed=0.):
        self.impact_speed = max(0.,speed)
        self.hits.append((round(x), word))
        self.hits = self.hits[-24:]
        self.sync(speed)

    def land_without_damage(self, x, word, speed=0.):
        # В режимах без урона сохраняем только видимую часть завала.
        self.loose.append((round(x),word))
        self.loose = self.loose[-12:]
        self.sync(speed)

    def cracks(self, damage):
        key = (round(damage,3), tuple(self.hits))
        if key == self.cache_key:
            return self.cached
        self.cached = []
        self.cache_key = key
        for index,(x,word) in enumerate(self.hits):
            rng = random.Random(index*831+x)
            count = min(10, 1 + len(word)//3 + round(damage*2.5))
            for j in range(count):
                xx = x if j == 0 else x + rng.gauss(0, 10 + damage*42)
                w = max(1, round(1.5 + damage*2.5)) if j == 0 else 1
                path = [(xx, 0)]
                for y in (3, 7, 11, FLOOR_H):
                    path.append((path[-1][0] + rng.uniform(-5.5, 5.5), y))
                self.cached.append((path, w))
                if len(path) >= 3 and (j == 0 or rng.random() < 0.65):
                    mid = path[1]
                    direction = -1 if rng.random() < 0.5 else 1
                    branch = [mid, (mid[0] + direction*rng.uniform(6, 14), mid[1] + rng.uniform(3, 6)),
                              (mid[0] + direction*rng.uniform(12, 24), min(FLOOR_H, mid[1] + rng.uniform(5, 11)))]
                    self.cached.append((branch, 1))
        return self.cached

    def resize(self, size):
        # Физика в единицах шрифта. На широком экране поле шире, буквы те же.
        x,y = size[0]/WIDTH,size[1]/HEIGHT
        sx,sy = x/min(x,y),y/min(x,y)
        for body in self.bodies:
            body.p.x *= sx/self.sx
            body.p.y += GROUND_Y*(sy-self.sy)
            body.geometry()
        self.sx,self.sy = sx,sy
        self.quiet = 0.

    def sync(self, speed=0.):
        entries = tuple(self.hits+self.loose)
        if self.layout_key is not None and len(entries)==len(self.layout_key) and all(
                a is b for a,b in zip(entries,self.layout_key)):
            return
        # Сохраняем тела при лечении и удалении старейшего слова.
        old = {id(entry): b for entry,b in zip(self.layout_key or (),self.bodies)}
        self.bodies = []
        for entry in entries:
            body = old.get(id(entry))
            if body is None:
                x,word = entry
                size = FONTS.sizes[FONTS.main]
                size *= min(1.,(WIDTH*self.sx-20)/max(1,FONTS.main.size(word)[0]))
                w,_,_ = ink(word,size)
                x = max(w/2,min(WIDTH*self.sx-w/2,x*self.sx))
                body = Body(word,x,self.support(x,w),size,min(400.,speed))
            self.bodies.append(body)
        self.layout_key = entries
        self.quiet = 0.

    def update(self, dt):
        self.sync()
        if not self.bodies or self.quiet >= .24:
            return
        self.remainder += dt
        while self.remainder >= STEP:
            self.remainder -= STEP
            step(self.bodies,WIDTH*self.sx,GROUND_Y*self.sy)
            if all(b.v.length_squared()<4 and abs(b.spin)<.045 for b in self.bodies):
                self.quiet += STEP
            else:
                self.quiet = 0.

    def snapshot(self):
        self.sync()
        return [[b.p.x/self.sx, GROUND_Y*self.sy-b.p.y, b.angle,
                 b.v.x,b.v.y,b.spin] for b in self.bodies]

    def restore(self, snapshot):
        self.sync()
        if not snapshot or len(snapshot) != len(self.bodies):
            return
        for b,values in zip(self.bodies,snapshot):
            x,height,angle,vx,vy,spin = map(float,values)
            if not all(math.isfinite(v) for v in (x,height,angle,vx,vy,spin)):
                continue
            b.p.update(x*self.sx,GROUND_Y*self.sy-height)
            b.v.update(vx,vy)
            b.angle,b.spin = angle,spin
            b.geometry()

    def stack(self):
        self.sync()
        return [(b.word,b.p.x/self.sx,(b.p.y+b.extent.y)/self.sy,
                 2*b.extent.x/self.sx,b.size) for b in self.bodies]

    def support(self, x, width):
        top = GROUND_Y*self.sy
        for b in self.bodies:
            top = b.surface(x-width/2,x+width/2,top)
        return top

    def landing(self, enemy):
        self.sync()
        w,h = enemy.text_size()
        size = FONTS.sizes[enemy.font]*min(1.,(WIDTH*self.sx-20)/max(1,w))
        width,_,lower = ink(enemy.word,size)
        # Вызывающий код сравнивает порог с нижним краем шрифтовой строки.
        return (self.support(enemy.center()[0]*self.sx,width)-lower)/self.sy+h/2

    def draw(self, surf, game):
        self.damage = max(0, 1-game.health/game.max_health)
        self.sync()
        for b in self.bodies:
            self.draw_word(surf,b.word,b.p.x/self.sx,b.p.y/self.sy,b.size,b.angle,176,game.camera)

    @staticmethod
    def draw_word(surf, word, x, y, size, angle, alpha, camera=None):
        if camera:
            x,y = camera.point(x,y)
            size *= camera.zoom
        k = field_scale(surf)
        glyph = raster_text(word,FONTS.main,WHITE,k*size/FONTS.sizes[FONTS.main])
        # Центр вращения совпадает с центром видимой части надписи.
        bounds = glyph.get_bounding_rect(min_alpha=48)
        if not bounds:
            return
        glyph = glyph.subsurface(bounds).copy()
        if abs(angle) > .003:
            glyph = pygame.transform.rotozoom(glyph,-math.degrees(angle),1)
        glyph.set_alpha(round(alpha))
        surf.blit(glyph,glyph.get_rect(center=field_point(surf,x,y)))

    def break_apart(self, game):
        self.time = 0.
        self.rewinding = False
        self.pointer = Perspective()
        self.track = [(0., 0., 0.)]
        self.start_zoom = game.camera.zoom
        self.start_pose = game.view.yaw, game.view.pitch, game.view.play
        self.damage = max(0, 1-game.health/game.max_health)
        # Две несущие половины с опорами у внешних краёв.
        self.pieces = [(0,1), (WIDTH,-1)]
        self.words = []
        for e in game.enemies:
            x,y = e.center()
            if game.mode != GameMode.BLIND or e.blind_alpha():
                self.words.append((e.word,x,y,FONTS.sizes[e.font]))


    @property
    def initial_pose(self):
        return (1-ease_out_cubic(self.time/.48))*(1-ease_out_cubic(-self.time/REPAIR_TIME))

    def pose_camera(self, view, dt=0., mouse=(400,300)):
        # Записываем движение мыши до остановки мира. При перемотке
        # плавно возвращаемся от последнего ракурса меню к записи.
        if not self.rewinding:
            self.pointer.update(dt, mouse, False)
            ey, ep = self.pointer.yaw, self.pointer.pitch
            if self.time > self.track[-1][0]:
                self.track.append((self.time, ey, ep))
        else:
            t = max(0., self.time)
            i = bisect_right(self.track, (t, math.inf))
            start, ey, ep = self.track[i-1]
            stop, ny, npitch = (self.track[i] if i < len(self.track)
                                else (FALL_TIME, *self.return_pose[:2]))
            f = (t-start)/(stop-start) if stop > start else 0.
            ey += (ny-ey)*f
            ep += (npitch-ep)*f
            blend = smooth((self.time-FALL_TIME+.4)/.4)
            ey += (self.return_pose[0]-ey)*blend
            ep += (self.return_pose[1]-ep)*blend

        yaw,pitch,play = self.start_pose
        initial = self.initial_pose
        end = smooth(self.time/.48)
        view.yaw = yaw*initial+ey*end
        view.pitch = pitch*initial+ep*end
        view.play = play*initial
        view.compose(1.)

    @property
    def world_time(self):
        """Интеграл скорости мира, падающей по smoothstep от 1 до 0."""
        t = max(0.,min(self.time,FALL_TIME))
        if t <= MENU_APPROACH:
            return t
        duration = FALL_TIME-MENU_APPROACH
        u = (t-MENU_APPROACH)/duration
        return MENU_APPROACH+duration*(u-u**3+.5*u**4)

    @property
    def stillness(self):
        return smooth((self.world_time-MENU_APPROACH)/((FALL_TIME-MENU_APPROACH)/2))

    @property
    def travel(self):
        t = self.world_time
        return 620*t*t + 185*smooth(t/.77)

    @property
    def angle(self):
        # В момент разлома линейная скорость внутреннего конца равна
        # угловой скорости, умноженной на длину половины пола.
        t = self.world_time
        return math.atan((self.impact_speed*t + 670*t*t)/(WIDTH/2))

    def beam(self, x, dy, side):
        t = self.world_time
        a = side*self.angle
        anchor = 0 if side == 1 else WIDTH
        gap = 26*(1-math.exp(-6*t))
        height = GROUND_Y+490*t*t-self.travel
        return (anchor-side*gap+(x-anchor)*math.cos(a)-dy*math.sin(a),
                height+(x-anchor)*math.sin(a)+dy*math.cos(a))

    def draw_base(self, screen, view, viewport, offset, opacity=1., camera=None):
        """Продлеваем обе плиты за пределы холста до краёв физического экрана."""
        k = field_scale(screen)*(camera.zoom if camera else 1.)
        extra = WIDTH
        shade = round(78*opacity)
        edge = round(255*opacity)
        repair = ease_out_cubic(-self.time/REPAIR_TIME)
        cracks = self.cracks(self.damage)
        use_cutout = bool(cracks) and repair < 0.999
        if use_cutout:
            slab = getattr(self, "_slab_surface", None)
            if slab is None or slab.get_size() != screen.get_size():
                slab = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
                self._slab_surface = slab
            slab.fill((0, 0, 0, 0))
            target = slab
            slab_color = (shade, shade, shade, 255)
            edge_color = (edge, edge, edge, 255)
        else:
            target = screen
            slab_color = (shade,)*3
            edge_color = (edge,)*3
        for _,side in self.pieces or ((0,1),(WIDTH,-1)):
            def project(x,y):
                wx,wy = self.beam(x,y,side)
                if camera:
                    wx,wy = camera.point(wx,wy)
                return field_point(screen,wx+offset[0],wy+offset[1])
            outer = -extra if side == 1 else WIDTH+extra
            top = [project(outer,0),project(WIDTH/2,0)]
            bottom = [project(outer,FLOOR_H),project(WIDTH/2,FLOOR_H)]
            if self.time <= 0:
                bottom = [(x,screen.get_height()) for x,_ in bottom]
            pygame.draw.polygon(target,slab_color,top+bottom[::-1])
            pygame.draw.line(target,edge_color,*top,max(1,round(2*k)))
            if use_cutout:
                rim = min(255, round((shade + 55) * opacity))
                for path, base_w in cracks:
                    if (path[0][0] < WIDTH/2) == (side == 1):
                        points = [project(x,y) for x,y in path]
                        width = max(1, round(k * base_w))
                        # Светлая кромка скола и прозрачный прорез в плите — сквозь трещины виден фон.
                        if rim > shade:
                            pygame.draw.lines(target, (rim, rim, rim, round(150*(1-repair))), False, points, width + max(1, round(k)))
                        pygame.draw.lines(target, (shade, shade, shade, round(255*repair)), False, points, width)
        if use_cutout:
            screen.blit(target, (0, 0))

    def draw_fall(self, surf, camera=None):
        t = self.world_time
        repair = ease_out_cubic(-self.time/REPAIR_TIME)
        fade = (1-.76*self.stillness)*(1-repair)
        # Поворот в пикселях учитывает соотношение сторон игрового поля.
        aspect = (surf.get_width()/WIDTH)/(surf.get_height()/HEIGHT)
        tilt = math.atan2(math.sin(self.angle), aspect*math.cos(self.angle))
        slip = {1: 48*t*t, -1: 48*t*t}
        for _,x,_,width,_ in self.stack():
            side = 1 if x < WIDTH/2 else -1
            slip[side] = min(slip[side], max(0.,abs(WIDTH/2-x)-width/2))
        for b in self.bodies:
            x = b.p.x/self.sx
            side = 1 if x < WIDTH/2 else -1
            # Одинаковое скольжение у всей стопки вдоль поверхности плиты.
            wx,wy = self.beam(x+side*slip[side],0,side)
            height = (GROUND_Y*self.sy-b.p.y)*field_scale(surf)
            wx += side*math.sin(tilt)*height*WIDTH/surf.get_width()
            wy -= math.cos(tilt)*height*HEIGHT/surf.get_height()
            self.draw_word(surf,b.word,wx,wy,b.size,b.angle+side*tilt,176*fade,camera)
        for i,(word,x,y,size) in enumerate(self.words):
            fall = ease_out_cubic((t-.03*(i%5))/1.45)
            x += (WIDTH/2-x)*fall*.43
            y += 720*t*t + 95*t - self.travel
            self.draw_word(surf,word,x,y,size,(.4 if i%2 else -.4)*fall,225*fade,camera)
