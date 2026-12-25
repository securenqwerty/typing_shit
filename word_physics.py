"""Динамика упавших слов в единицах шрифта, одинаковых по обеим осям."""
from functools import lru_cache
import math

from pygame import Vector2 as Vec
from ui import FONTS, raster_text

STEP = 1/120


@lru_cache(maxsize=1024)
def ink(word, size):
    """Размер отпечатка и смещение нижней кромки от центра строки."""
    image = raster_text(word, FONTS.main, (255,)*3, 4*size/FONTS.sizes[FONTS.main])
    rect = image.get_bounding_rect(min_alpha=96)
    return max(1,rect.w/4-1.5), max(1,rect.h/4-.6), (rect.bottom-image.get_height()/2)/4


class Body:
    def __init__(self, word, x, bottom, size, speed=0):
        self.word, self.size = word,size
        w,h,_ = ink(word,size)
        self.half = w/2,h/2
        self.p = Vec(x,bottom-h/2)
        self.v = Vec(0,speed)
        self.angle = self.spin = 0.
        self.inv_mass = 1500/(w*h)
        self.inv_inertia = 12*self.inv_mass/(w*w+h*h)
        self.geometry()

    def geometry(self):
        c,s = math.cos(self.angle),math.sin(self.angle)
        self.axes = Vec(c,s),Vec(-s,c)
        u,v = self.axes[0]*self.half[0],self.axes[1]*self.half[1]
        self.extent = Vec(abs(u.x)+abs(v.x),abs(u.y)+abs(v.y))
        self.corners = (self.p-u-v,self.p+u-v,self.p+u+v,self.p-u+v)

    def surface(self, left, right, top):
        """Высшая точка наклонной опоры внутри горизонтального интервала."""
        if self.p.x+self.extent.x <= left or self.p.x-self.extent.x >= right:
            return top
        a = self.corners[-1]
        for b in self.corners:
            if left <= b.x <= right:
                top = min(top,b.y)
            for x in (left,right):
                if min(a.x,b.x) < x < max(a.x,b.x):
                    top = min(top,a.y+(b.y-a.y)*(x-a.x)/(b.x-a.x))
            a = b
        return top

    def radius(self,n):
        return sum(abs(n.dot(axis))*h for axis,h in zip(self.axes,self.half))


def contacts(a,b):
    """Находим разделяющую ось и обрезаем ребро по границам опорной грани."""
    d = b.p-a.p
    if abs(d.x)>a.extent.x+b.extent.x or abs(d.y)>a.extent.y+b.extent.y:
        return
    best = math.inf
    for ref,other in ((a,b),(b,a)):
        for i,axis in enumerate(ref.axes):
            overlap = ref.half[i]+other.radius(axis)-abs(d.dot(axis))
            if overlap < 0:
                return
            if overlap < best:
                best = overlap
                face,body,index = ref,other,i
    n = face.axes[index]
    if (body.p-face.p).dot(n)<0:
        n = -n
    tangent = face.axes[1-index]
    limit = face.half[1-index]
    j = int(abs(n.dot(body.axes[1])) > abs(n.dot(body.axes[0])))
    axis = body.axes[j]
    center = body.p-axis*math.copysign(body.half[j],axis.dot(n))
    edge = body.axes[1-j]*body.half[1-j]
    start,stop = center-edge,center+edge
    lo,hi = (start-face.p).dot(tangent),(stop-face.p).dot(tangent)
    if lo > hi:
        start,stop,lo,hi = stop,start,hi,lo
    if hi < -limit or lo > limit:
        return
    span = max(hi-lo,1e-8)
    for t in (max(0.,(-limit-lo)/span), min(1.,(limit-lo)/span)):
        point = start.lerp(stop,t)
        depth = face.half[index]-(point-face.p).dot(n)
        if depth >= -1e-6:
            yield Contact(face,body,point,n,depth)


class Contact:
    """Импульс вдоль нормали и трение, включая момент относительно центра."""
    def __init__(self,a,b,p,n,depth):
        self.a,self.b = a,b
        self.axes = []
        self.total = [0.,0.]
        for axis in (n,Vec(-n.y,n.x)):
            ra,rb = (p-a.p).cross(axis),(p-b.p).cross(axis)
            inv = a.inv_mass+b.inv_mass+ra*ra*a.inv_inertia+rb*rb*b.inv_inertia
            self.axes.append((axis,ra,rb,1/inv))
        _,ra,rb,_ = self.axes[0]
        speed = (b.v-a.v).dot(n)+rb*b.spin-ra*a.spin
        self.bias = min(80.,.2*max(0.,depth-.08)/STEP)
        if speed < -65:
            self.bias += -.12*speed

    def solve(self):
        a,b = self.a,self.b
        for i,(axis,ra,rb,mass) in enumerate(self.axes):
            speed = (b.v-a.v).dot(axis)+rb*b.spin-ra*a.spin
            old = self.total[i]
            if i:
                friction = .56*self.total[0]
                new = max(-friction,min(friction,old-speed*mass))
            else:
                new = max(0.,old+(self.bias-speed)*mass)
            self.total[i] = new
            delta = new-old
            impulse = axis*delta
            a.v -= impulse*a.inv_mass
            a.spin -= ra*delta*a.inv_inertia
            b.v += impulse*b.inv_mass
            b.spin += rb*delta*b.inv_inertia


class Boundary:
    inv_mass = inv_inertia = spin = 0.
    p = Vec()
    v = Vec()


def step(bodies,width,ground):
    constraints = []
    wall = Boundary()
    for i,b in enumerate(bodies):
        b.v.y += 950*STEP
        for p in b.corners:
            if p.y >= ground:
                constraints.append(Contact(wall,b,p,Vec(0,-1),p.y-ground))
            if p.x < 0:
                constraints.append(Contact(wall,b,p,Vec(1,0),-p.x))
            elif p.x > width:
                constraints.append(Contact(wall,b,p,Vec(-1,0),p.x-width))
        for a in bodies[:i]:
            constraints.extend(contacts(a,b))
    for _ in range(10):
        for constraint in constraints:
            constraint.solve()
    for b in bodies:
        b.p += b.v*STEP
        b.angle += b.spin*STEP
        b.geometry()
