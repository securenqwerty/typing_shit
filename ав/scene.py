import bpy as b, math, random, os
from math import sin,cos,pi
from mathutils import Vector
b.ops.wm.read_factory_settings(use_empty=True)
s=b.context.scene;b.context.preferences.filepaths.save_version=0
random.seed(3)
def mat(n,c):
 m=b.data.materials.new(n);m.diffuse_color=(*c,1);m.use_nodes=True;m.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*c,1);return m
fur=mat('Honey',(.62,.29,.09));stripe=mat('Cinnamon',(.24,.073,.024));cream=mat('Cream',(1,.71,.39));pink=mat('Rose',(.92,.35,.27));dark=mat('Espresso',(.065,.019,.012));white=mat('Porcelain',(.9,.92,1));rice=mat('Mash',(1,.83,.45));wood=mat('Terracotta',(.39,.126,.04));wall=mat('Plaster',(.64,.51,.37));blue=mat('Sky',(.32,.6,.86));gold=mat('Sun',(1,.57,.045))
parent=None
def finish(o,n,p,m):
 o.name=n;o.parent=parent;o.location=p;o.data.materials.append(m)
 for f in getattr(o.data,'polygons',[]):f.use_smooth=True
 return o
def ball(n,p,r,m,a=0):
 b.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=20)
 o=finish(b.context.object,n,p,m);o.scale=r;o.rotation_euler.z=a;return o
def line(n,pts,w,m,taper=True):
 d=b.data.curves.new(n,'CURVE');d.dimensions='3D';d.bevel_depth=w;d.bevel_resolution=3;d.use_fill_caps=True
 u=d.splines.new('BEZIER');u.bezier_points.add(len(pts)-1)
 for i,(q,p) in enumerate(zip(u.bezier_points,pts)):
  q.co=p;q.handle_left_type=q.handle_right_type='AUTO'
  if taper and i in (0,len(pts)-1):q.radius=.12
 o=b.data.objects.new(n,d);s.collection.objects.link(o);return finish(o,n,(0,0,0),m)
def box(p,r,m):
 b.ops.mesh.primitive_cube_add();o=finish(b.context.object,'Tile',p,m);o.scale=r
for i in range(-2,3):
 for j in range(-3,2):box((i*4+.7,j*4,-.11),(1.991,1.991,.1),wood)
box((0,3.4,4),(15,.15,4),wall)
box((0,3.2,.11),(15,.08,.12),stripe)
profile=[(0,.02),(1.65,.02),(2.65,.29),(2.97,.43),(3,.49),(2.95,.52),(1.95,.21),(1.7,.17),(0,.17)]
v=[(r*cos(i*pi/64),r*sin(i*pi/64),z) for r,z in profile for i in range(128)]
d=b.data.meshes.new('Plate');d.from_pydata(v,[],[(i+128*j,(i+1)%128+128*j,(i+1)%128+128*(j+1),i+128*(j+1)) for i in range(128) for j in range(8)])
o=b.data.objects.new('Plate',d);s.collection.objects.link(o);finish(o,'Plate',(0,0,0),white)
for i in range(18):
 a=i*pi/9;x,y=2.56*cos(a),2.56*sin(a)
 for j in range(5):
  t=j*2*pi/5;dx=.143*cos(t);dy=.143*sin(t)
  o=ball('Petal',(x+dx,y+dy,.402+.31*(dx*cos(a)+dy*sin(a))),(.15,.091,.014),[pink,blue,gold][i%3]);o.rotation_euler=(-.30*sin(t-a),-.30*cos(t-a),t)
 ball('Pollen',(x,y,.416),(.075,.075,.033),cream)
ball('Kitten',( .57,.83,.91),(1.62,.86,.75),fur)
for x in [.12,.44,.77,1.09,1.41]:
 line('Tabby',[(x,.83-.86*sin(t)*math.sqrt(1-((x-.57)/1.62)**2),.91+.75*cos(t)*math.sqrt(1-((x-.57)/1.62)**2)) for t in [-.65,0,.5,1,1.43]],.067,stripe)
ball('Haunch',(1.56,.62,.79),(.69,.71,.6),fur)
tail=[(2,.78,.66),(2.17,.28,.56),(2.1,-.3,.46),(1.8,-.79,.48),(1.49,-.91,.49)]
line('Tail',tail,.205,fur,False);ball('Tip',tail[-1],(.24,.21,.21),stripe)
for x,y,z in [(2.16,.16,.54),(2.12,-.19,.48),(1.94,-.59,.47)]:ball('Ring',(x,y,z),(.217,.078,.218),stripe,.4)
for x,y,z in [(-.19,.07,.93),(-1.78,.24,.68),(1.39,.02,.59)]:
 ball('Leg',(x,y,z),(.33,.56,.32),fur,.22);ball('Paw',(x+.09,y-.38,z-.03),(.31,.29,.265),cream)
 for k in [-.08,.08]:line('Toe',[(x+k+.09,y-.66,z),(x+k+.09,y-.61,z+.12),(x+k+.09,y-.53,z+.18)],.012,stripe)
b.ops.object.empty_add(location=(-1.19,.48,1.19));parent=b.context.object;parent.name='Sleeping kitten';parent.rotation_euler=(-.59,-.28,.13)
ball('Head',(0,0,0),(.9,.77,.82),fur)
for h in [-1,1]:
 for m,r,y in [(fur,.42,0),(pink,.28,-.134)]:
  b.ops.mesh.primitive_cone_add(vertices=40,radius1=r,radius2=.045,depth=r*2)
  o=finish(b.context.object,'Ear',(h*.65,y,.73),m);o.scale.y=.55;o.rotation_euler.y=h*.42
  mod=o.modifiers.new('Soft edges','BEVEL');mod.width=.071;mod.segments=4
 ball('Cheek',(h*.2,-.684,-.26),(.286,.152,.206),cream)
 line('Dreaming',[(h*x,y,z) for x,y,z in [(.14,-.762,.018),(.31,-.73,-.044),(.47,-.66,-.021),(.6,-.59,.067)]],.032,dark)
 line('Smile',[(0,-.848,-.204),(h*.092,-.841,-.30),(h*.2,-.838,-.268)],.014,dark)
 for k in range(3):
  z=-.21-.066*k
  line('Whisker',[(h*.31,-.832,z),(h*.63,-.81,z+.045),(h*.98,-.73,z+.12-.08*k)],.008,cream)
 for z in [.12,.27]:line('Mark',[(h*.87,-.12,z),(h*.79,-.34,z-.054),(h*.63,-.54,z-.08)],.056,stripe)
for x in [-.24,0,.24]:
 line('Brow',[(x,.04,.79),(x,-.39,.71-.15*abs(x)),(x,-.6,.55-.3*abs(x)),(x*.8,-.74,.16+abs(x)*.46)],.065,stripe)
ball('Nose',(0,-.854,-.17),(.115,.066,.078),pink)
parent=None
for i in range(250):
 a=random.random()*2*pi;r=random.random()**.5
 x=1.61*r*cos(a);y=-1.06+.83*r*sin(a)
 z=.36+(.69-.14*x)*(1-r*r)**.55*random.uniform(.65,1.06)
 b.ops.mesh.primitive_ico_sphere_add(subdivisions=2)
 o=finish(b.context.object,'Mash',(x,y,z),rice);o.scale=(.26,.22,.24)
 for p in o.data.vertices:p.co*=random.uniform(.82,1.17)
def aim(o,p):o.rotation_euler=(Vector(p)-o.location).to_track_quat('-Z','Y').to_euler()
b.ops.object.camera_add(location=(2,-10,10.8));s.camera=b.context.object;aim(s.camera,(0,0,.55));s.camera.data.lens=54
b.ops.object.light_add(type='AREA',location=(-4,-4,8));o=b.context.object;o.data.energy=1150;o.data.shape='DISK';o.data.size=5;aim(o,(0,0,0))
s.world=b.data.worlds.new('Daylight');s.world.color=(.46,.4,.36)
s.render.engine='CYCLES';s.cycles.samples=16;s.cycles.use_denoising=True;s.render.resolution_x=540;s.render.resolution_y=720
im=b.data.images.load(os.path.abspath('images.jpg'));im.pack();im.use_fake_user=True
for a in b.context.screen.areas:
 if a.type=='VIEW_3D':
  a.spaces.active.region_3d.view_perspective='CAMERA';a.spaces.active.shading.color_type='MATERIAL';a.spaces.active.overlay.show_overlays=False
s.render.filepath='//kitten.png'
b.ops.wm.save_as_mainfile(filepath=os.path.abspath('kitten.blend'))
b.ops.render.render(write_still=True)


