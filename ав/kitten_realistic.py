import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Quaternion, Vector

ROOT = Path(__file__).resolve().parent
PREVIEW = "--preview" in sys.argv
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
rng = np.random.default_rng(918)

def group(name):
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    return collection

cat = group("Kitten")
coat = group("Coat and whiskers")
food = group("Food")
setting = group("Plate, tiles and wall")
rig = group("Camera and lighting")

def move(obj, collection):
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)
    return obj

def mesh(name, verts, faces, collection, material=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    if material:
        data.materials.append(material)
    data.polygons.foreach_set("use_smooth", np.ones(len(data.polygons), dtype=np.bool_))
    return obj

def material(name, color, roughness=.55):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    return mat, shader

def noise_material(name, low, high, scale, roughness, bump_scale, strength, distance):
    mat, shader = material(name, high, roughness)
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    coords = nodes.new("ShaderNodeTexCoord")
    grain = nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = scale
    grain.inputs["Detail"].default_value = 4.3
    link(coords.outputs["Object"], grain.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = .15
    ramp.color_ramp.elements[1].position = .82
    ramp.color_ramp.elements[0].color = (*low, 1)
    ramp.color_ramp.elements[1].color = (*high, 1)
    link(grain.outputs["Fac"], ramp.inputs[0])
    link(ramp.outputs[0], shader.inputs["Base Color"])
    fine = nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = bump_scale
    link(coords.outputs["Object"], fine.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    link(fine.outputs["Fac"], bump.inputs["Height"])
    link(bump.outputs[0], shader.inputs["Normal"])
    return mat, shader

def paint_mat(name, fallback, roughness):
    mat, shader = material(name, fallback, roughness)
    attr = mat.node_tree.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Pigment"
    mat.node_tree.links.new(attr.outputs["Color"], shader.inputs["Base Color"])
    return mat, shader

skin, skin_shader = paint_mat("Warm tabby undercoat", (.32,.16,.065), .65)
skin_shader.inputs["Sheen Weight"].default_value = .30
nose_mat, nose_shader = noise_material("Nose | warm umber and rose", (.094,.030,.020), (.31,.115,.071), 25, .46, 170, .24, .013)
rim_mat, _ = material("Eyelid edges", (.104,.049,.024), .62)

mouth_mat, _ = material("Nostrils and mouth", (.047,.019,.012), .69)
whisker_mat, _ = material("Ivory whiskers", (.62,.52,.39), .42)

def ellipsoid(name, xyz, scale, collection, rot=None, mat=None, detail=40):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=detail, ring_count=28, location=xyz)
    obj = move(bpy.context.object, collection)
    obj.name = name
    obj.scale = scale
    if rot is not None:
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = rot
    if mat:
        obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj

def segment(name, a, b, widths):
    delta = Vector(b) - Vector(a)
    return ellipsoid(name, Vector(a) + .5 * delta,
                     (*widths, delta.length * .63),
                     cat, delta.to_track_quat("Z", "Y"))

def tube(name, coords, radius, mat, collection, ends=(.20, .07)):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = radius
    data.bevel_resolution = 3
    spline = data.splines.new("BEZIER")
    spline.bezier_points.add(len(coords)-1)
    for point, co in zip(spline.bezier_points, coords):
        point.co = co
        point.handle_left_type = "AUTO"
        point.handle_right_type = "AUTO"
    spline.bezier_points[0].radius, spline.bezier_points[-1].radius = ends
    data.materials.append(mat)
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj

def spline_values(points, subdivisions, closed=False):
    points = np.asarray(points, dtype=float)
    path = []
    count = len(points)
    for i in range(count if closed else count-1):
        a = points[(i-1)%count] if closed else points[max(0,i-1)]
        b = points[i]
        c = points[(i+1)%count]
        d = points[(i+2)%count] if closed else points[min(i+2,count-1)]
        for j in range(subdivisions):
            t = j / subdivisions
            path.append(.5*((2*b) + (-a+c)*t + (2*a-5*b+4*c-d)*t*t + (-a+3*b-3*c+d)*t*t*t))
    if not closed:
        path.append(points[-1])
    return np.asarray(path)

head_center = Vector((-1.58, .39, .88))
head_rot = Euler((-.12, -.22, -.21)).to_quaternion()
head_matrix = np.asarray(head_rot.to_matrix())
def head_space(xyz):
    return head_center + head_rot @ Vector(xyz)

def tail_mesh():
    rows = spline_values([
        (1.99,.95,.74,.243), (2.12,.66,.64,.226), (2.16,.29,.49,.186),
        (2.11,-.13,.44,.165), (1.99,-.60,.405,.157),
        (1.77,-.80,.40,.126), (1.61,-.898,.405,.098),
        (1.53,-.913,.412,.041), (1.51,-.920,.416,.005)], 7)
    verts = []
    ring_size = 28
    for i, row in enumerate(rows):
        tangent = Vector(rows[min(i+1,len(rows)-1),:3]-rows[max(0,i-1),:3]).normalized()
        u = tangent.cross(Vector((0,0,1))).normalized()
        v = tangent.cross(u)
        for j in range(ring_size):
            a = j*math.tau/ring_size
            verts.append(Vector(row[:3]) + float(row[3]) * (u*math.cos(a) + v*math.sin(a)))
    faces = [(i*ring_size+j,i*ring_size+(j+1)%ring_size,(i+1)*ring_size+(j+1)%ring_size,(i+1)*ring_size+j)
             for i in range(len(rows)-1) for j in range(ring_size)]
    faces.extend([tuple(range(ring_size-1,-1,-1)),tuple(range(len(verts)-ring_size,len(verts)))])
    obj = mesh("Tapered curled tail", verts, faces, cat)
    return obj, rows

parts = [
    ellipsoid("Rib cage", (-.12,.84,.97), (1.10,.71,.685), cat, Euler((.10,-.17,.06)).to_quaternion()),
    ellipsoid("Waist", (.68,.94,.86), (.91,.602,.594), cat, Euler((.05,.12,.11)).to_quaternion()),
    ellipsoid("Pelvis", (1.39,.97,.81), (.76,.64,.59), cat, Euler((.14,.29,-.12)).to_quaternion()),
    ellipsoid("Shoulder", (-.64,.41,.92), (.59,.59,.66), cat, Euler((-.28,-.19,.10)).to_quaternion()),
    segment("Neck", (-1.30,.58,.91), (-.77,.70,1.02), (.46,.50)),
    segment("Folded upper foreleg", (-.55,.31,.91), (-.31,-.21,.72), (.351,.352)),
    segment("Folded lower foreleg", (-.30,-.17,.73), (-.63,-.49,.65), (.272,.244)),
    ellipsoid("Front paw", (-.63,-.54,.62), (.264,.253,.205), cat, Euler((.1,.05,-.23)).to_quaternion()),
    ellipsoid("Near thigh", (1.42,.49,.80), (.552,.493,.555), cat, Euler((-.23,-.22,-.33)).to_quaternion()),
    segment("Folded rear leg", (1.52,.35,.60), (1.22,.03,.42), (.238,.249)),
    ellipsoid("Rear paw", (1.06,-.094,.39), (.254,.219,.162), cat),
    ellipsoid("Skull", head_space((0,.035,.04)), (.605,.563,.564), cat, head_rot),
    ellipsoid("Jaw", head_space((.015,-.152,-.228)), (.454,.388,.321), cat, head_rot),
    ellipsoid("Nose bridge", head_space((.012,-.426,-.121)), (.210,.220,.261), cat, head_rot),
]
for sign in (-1,1):
    parts.append(ellipsoid("Whisker pad", head_space((sign*.138,-.516,-.241)), (.198,.144,.137),
                           cat, head_rot @ Euler((0, sign*.10, sign*.16)).to_quaternion()))
parts.append(ellipsoid("Chin", head_space((0,-.434,-.345)), (.254,.203,.107), cat, head_rot))
tail, tail_path = tail_mesh()
parts.append(tail)
bpy.ops.object.select_all(action="DESELECT")
for obj in parts:
    obj.select_set(True)
bpy.context.view_layer.objects.active = parts[0]
bpy.ops.object.join()
body = bpy.context.object
body.name = "Kitten | sculpted body"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode="OBJECT")
body.data.remesh_voxel_size = .014
bpy.ops.object.voxel_remesh()
smooth = body.modifiers.new("Blend muscle and joint contours", "SMOOTH")
smooth.factor = 1.15
smooth.iterations = 13
bpy.ops.object.modifier_apply(modifier=smooth.name)
body.data.materials.clear()
body.data.materials.append(skin)
for poly in body.data.polygons:
    poly.use_smooth = True

def smoothstep(a, b, value):
    t = np.clip((value-a)/(b-a), 0., 1.)
    return t*t*(3-2*t)

def blend(a, b, factor):
    return np.asarray(a) + (np.asarray(b)-a)*factor[...,None]

def coat_colors(pts):
    x,y,z = pts.T
    local = (pts-np.asarray(head_center))@head_matrix
    hx,hy,hz = local.T
    ax = np.abs(hx)
    pattern_noise = np.sin(x*31+np.cos(y*13)+z*18)*.021 + np.sin(x*12-y*23+z*21)*.023
    back = smoothstep(.58,1.67,z)*smoothstep(-.3,.95,y)
    belly = (1-smoothstep(.39,.96,z))*(1-smoothstep(.11,.45,y))
    base = blend(np.array([.35,.174,.068]), [.213,.105,.046], back)
    base = blend(base, [.53,.315,.146], belly*.85)
    angle = np.arctan2(.85-y, np.maximum(z-.55,.024))
    flank_phase = x*(2.86+.31*np.cos(angle*3))+.28*np.sin(angle*2.62+x*1.51)+.12*np.sin(angle*6+x*2.1)+.102*np.sin(x*6.7+angle*5)
    band = .5+.5*np.cos(math.tau*(flank_phase+pattern_noise))
    stripe = smoothstep(.67,.98,band)*(.48+.32*smoothstep(.10,.7,z)) * (.63+.37*smoothstep(-.43,.45,np.sin(x*9.4+angle*3.3)))
    legs = smoothstep(.12,.55,.36-y)*smoothstep(.0,.49,1.15-z)
    leg_phase = 4.8*z+1.4*y+.48*np.sin(x*5+z*2.1)
    stripe = stripe*(1-legs) + legs*.68*smoothstep(.54,.99,.5+.5*np.cos(math.tau*(leg_phase+pattern_noise)))
    min_d = np.full(len(pts), 20.)
    where = np.zeros(len(pts))
    distance = np.r_[0,np.cumsum(np.linalg.norm(np.diff(tail_path[:,:3],axis=0),axis=1))]
    for i, row in enumerate(tail_path[::2]):
        d = np.sum((pts-row[:3])**2, axis=1)
        pick = d<min_d
        min_d[pick] = d[pick]
        where[pick] = distance[i*2]
    tail_mask = (1-smoothstep(.18,.30,np.sqrt(min_d)))*smoothstep(.13,.45,where)*smoothstep(1.27,1.79,x)
    tail_band = smoothstep(.46,.87,.5+.5*np.cos(math.tau*(4.62*where+pattern_noise)))
    tail_band = np.maximum(tail_band,smoothstep(1.69,1.93,where))
    stripe = stripe*(1-tail_mask)+tail_mask*tail_band*.91
    base = blend(base, [.074,.033,.015], stripe*.78)
    head_mask = 1-smoothstep(.30,.71,hx + .10*hy)
    front = 1-smoothstep(-.12,.30,hy)
    muzzle = (1-smoothstep(.14,.44,ax))*(1-smoothstep(-.25,-.08,hz))*front
    head_base = blend(np.array([.348,.181,.078]), [.65,.446,.251], muzzle)
    brow_curve = .23 + .105*np.sin(hz*6+0.12)
    marks = np.exp(-((ax-brow_curve+pattern_noise*.42)/.033)**2)*smoothstep(-.04,.25,hz)
    marks += .75*np.exp(-((ax-.060+.048*np.sin(hz*5)+pattern_noise*.4)/.036)**2)*smoothstep(.10,.28,hz)
    marks += .74*np.exp(-((ax-.451+.032*np.sin(hz*7))/ .049)**2)*smoothstep(.08,.40,hz)
    cheek_phase = hz*8.8+ax*2.5+.17*np.sin(ax*8)
    cheek = .5+.5*np.cos(math.tau*(cheek_phase+pattern_noise))
    marks += .86*smoothstep(.29,.49,ax)*(1-smoothstep(-.025,.12,hz))*smoothstep(-.38,-.23,hz)*smoothstep(.58,.97,cheek)
    head_base = blend(head_base, [.083,.038,.018], np.minimum(.91,marks)*(.63+.32*front)*(1-.88*muzzle))
    lid_profile = np.array([(.129,-.098),(.204,-.107),(.31,-.059),(.405,.012),(.472,.084)])
    lid_height = np.interp(ax, lid_profile[:,0], lid_profile[:,1])
    lid_length = smoothstep(.117,.156,ax)*(1-smoothstep(.426,.474,ax))
    lid_shadow = np.exp(-((hz-lid_height-.008)/.026)**2)*lid_length*front
    head_base = blend(head_base,[.107,.058,.027],lid_shadow*.49)
    color = blend(base, head_base, head_mask)
    subtle = 1+.095*np.sin(x*57+z*31)*np.cos(y*36-z*13)+.06*np.sin(18*x+9*y-23*z)
    return np.clip(color*subtle[:,None],.009,.84)

def color_mesh(obj, colors):
    attr = obj.data.color_attributes.new(name="Pigment", type="FLOAT_COLOR", domain="POINT")
    rgba = np.ones((len(colors),4),dtype=np.float32)
    rgba[:,:3] = colors
    attr.data.foreach_set("color", rgba.ravel())

def positions(obj):
    coords = np.empty(len(obj.data.vertices)*3,dtype=np.float32)
    obj.data.vertices.foreach_get("co", coords)
    return coords.reshape(-1,3)

color_mesh(body, coat_colors(positions(body)))
def ear(name, outline, center, back):
    outline = spline_values(outline, 5, True)
    count = len(outline)
    verts = []
    colors = []
    for ratio in (.006,.15,.32,.49,.66,.78,.89,1,.91,.71,.46,.20,.006):
        is_back = len(verts) >= 8*count
        middle = np.asarray(back if is_back else center)
        ring = (1-ratio)*middle + outline*ratio
        positions_world = [head_space(v) for v in ring]
        verts.extend(positions_world)
        tint = coat_colors(np.asarray(positions_world))
        if not is_back:
            hollow = (1-smoothstep(.58,.93,ratio))*smoothstep(.36,.70,ring[:,2])
            pinkness = blend(np.array([.29,.14,.085]), [.50,.252,.191],
                             smoothstep(.05,.50,ratio)*np.ones(count))
            tint = blend(tint, pinkness, hollow*.83)
        colors.extend(tint)
    faces = [(i*count+j, (i+1)*count+j, (i+1)*count+(j+1)%count, i*count+(j+1)%count)
             for i in range(12) for j in range(count)]
    faces.extend([tuple(range(count)),tuple(range(len(verts)-1,len(verts)-count-1,-1))])
    obj = mesh(name, verts, faces, cat, skin)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    body.select_set(False)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.select_set(False)
    color_mesh(obj, np.asarray(colors))
    mod = obj.modifiers.new("Rounded cartilage", "SUBSURF")
    mod.levels = 2
    mod.render_levels = 2
    return obj

ear_left = ear("Near ear", [
    (-.16,-.075,.48),(-.31,-.085,.72),(-.45,-.063,1.014),(-.641,-.042,1.14),
    (-.722,.028,1.107),(-.755,.103,.879),(-.701,.056,.608),(-.61,.034,.342),
    (-.40,-.093,.327),(-.24,-.12,.389)],
    (-.501,.058,.685),(-.52,.230,.66))
ear_right = ear("Far ear", [
    (.13,.11,.46),(.27,.09,.61),(.58,.12,.785),(.70,.22,.745),
    (.74,.26,.737),(.696,.25,.62),(.61,.239,.43),(.53,.192,.33),
    (.38,.126,.35),(.25,.094,.39)], (.46,.27,.51),(.48,.34,.55))

head_ray = head_rot @ Vector((0,1,0))
def face_hit(x,z):
    success, loc, normal, _ = body.ray_cast(head_space((x,-1.22,z)), head_ray, distance=.99)
    return (loc,normal) if success else (head_space((x,-.35,z)), -head_ray)

def face_mark(name, xz, radius, mat, raised=.004, ends=(.10,.10)):
    points = []
    for x,z in spline_values(xz,5):
        co, normal = face_hit(x,z)
        points.append(co+raised*normal)
    return tube(name, points, radius, mat, coat, ends)

for side in (-1,1):
    lid = [(side*.129,-.098),(side*.204,-.107),(side*.31,-.059),(side*.405,.012),(side*.472,.084)]
    face_mark("Closed eye", lid, .009, rim_mat,-.002,(.30,.07))

    for i in range(6):
        x = side*(.16+.024*i)
        z = -.204-.032*(i%3)
        p,norm = face_hit(x,z)
        dot = ellipsoid("Whisker follicle",p+norm*.002,(.011,.008,.009),coat,mat=rim_mat,detail=16)
        step = .50+.16*rng.random()
        pitch = (.54-i*.24)*step
        tip = head_space((x+side*step,-.74+.32*step,z+pitch))
        tangent = head_rot @ Vector((side*.27,-.11,pitch*.40))
        halfway = p.lerp(tip,.62) + head_rot@Vector((0,-.13,.028))
        tube("Whisker", [p,p+tangent,halfway,tip], .0052, whisker_mat, coat, (.82,.035))
    for j in range(2):
        x = side*(.32+j*.025)
        z = .22+j*.027
        p,_ = face_hit(x,z)
        tube("Brow whisker",[p,p+head_rot@Vector((side*.08,-.08,.095)),
            p+head_rot@Vector((side*.16,-.08,.22))],.0034,whisker_mat,coat,(.72,.06))

nose_anchor,_ = face_hit(.009,-.170)
nose_center = head_rot.inverted()@(nose_anchor-head_center)
nose_x,nose_y,nose_z = nose_center
outline = spline_values([(-.101,.021),(-.081,.050),(-.031,.042),(0,.035),(.040,.048),
                      (.089,.045),(.106,.014),(.071,-.027),(.029,-.053),(-.007,-.067),
                      (-.041,-.046),(-.081,-.015)],5,True)
verts = []
for r,depth in [(.005,-.069),(.38,-.064),(.79,-.045),(1,-.014),(.86,.016),(.02,.04)]:
    for x,z in outline*r:
        verts.append(head_space((x+nose_x,nose_y+depth,z+nose_z)))
n = len(outline)
faces = [(i*n+j,i*n+(j+1)%n,(i+1)*n+(j+1)%n,(i+1)*n+j) for i in range(5) for j in range(n)]
faces.extend([tuple(range(n-1,-1,-1)),tuple(range(5*n,6*n))])
mesh("Nose leather",verts,faces,cat,nose_mat)
for sign in (-1,1):
    tube("Nostril",[head_space((nose_x+sign*x,nose_y+dy,nose_z+dz)) for x,dy,dz in [
        (.029,-.065,-.014),(.065,-.055,-.005),(.090,-.037,.010)]],.011,mouth_mat,coat,(.15,.17))
    face_mark("Mouth seam", [(0,-.254),(sign*.052,-.307),(sign*.126,-.322),(sign*.182,-.308)],
              .0084,mouth_mat,.004,(.65,.06))

hair_mats = {}
def hair_material(code):
    if code in hair_mats:
        return hair_mats[code]
    rgb = tuple(math.exp(-4+(ch+.5)/4) for ch in code)
    mat,_ = material("Tabby fiber %02d %02d %02d"%code, rgb, .56)
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    hair = nodes.new("ShaderNodeBsdfHairPrincipled")
    hair.parametrization = "COLOR"
    hair.inputs["Color"].default_value = (*rgb,1)
    hair.inputs["Roughness"].default_value = .49
    hair.inputs["Radial Roughness"].default_value = .51
    link(hair.outputs[0],nodes.get("Material Output").inputs["Surface"])
    hair_mats[code] = mat
    return mat

def groom(obj, count, length_factor, is_ear=False):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    surf = evaluated.to_mesh()
    try:
        surf.calc_loop_triangles()
        verts = np.array([v.co[:] for v in surf.vertices])
        norms = np.array([v.normal[:] for v in surf.vertices])
        triangles = np.array([tri.vertices[:] for tri in surf.loop_triangles])
        weights = np.array([tri.area for tri in surf.loop_triangles])
        ix = triangles[rng.choice(len(triangles),count,p=weights/weights.sum())]
        uv = rng.random((count,2))
        uv[uv.sum(axis=1)>1] = 1-uv[uv.sum(axis=1)>1]
        bary = np.c_[uv,1-uv.sum(axis=1)]
        roots = (verts[ix]*bary[:,:,None]).sum(axis=1)
        normal = (norms[ix]*bary[:,:,None]).sum(axis=1)
        normal /= np.maximum(1.e-9,np.linalg.norm(normal,axis=1)[:,None])
        colors = np.array([d.color[:3] for d in surf.color_attributes["Pigment"].data])
        color = (colors[ix]*bary[:,:,None]).sum(axis=1)
    finally:
        evaluated.to_mesh_clear()

    local = (roots-np.asarray(head_center))@head_matrix
    x,y,z = roots.T
    hx,hy,hz = local.T
    face = (1-smoothstep(.31,.62,hx+.07*hy))*(1-smoothstep(-.40,.03,hy))
    if is_ear:
        keep = (rng.random(count) > .53*(normal[:,1]<-.25))
    else:
        eyelid = -.11+.56*(np.abs(hx)-.22)
        bare = (np.abs(hz-eyelid)<.030)&(np.abs(hx)>.12)&(np.abs(hx)<.46)
        bare |= (np.abs(hx)<.105)&(hz<-.105)&(hz>-.261)
        keep = (z>.22)&~(bare&(face>.72))
    roots,normal,color,face,local = (data[keep] for data in (roots,normal,color,face,local))
    count = len(roots)
    x,y,z = roots.T
    hx,hy,hz = local.T
    direction = np.c_[np.ones(count),-.32*np.sign(.70-y),-.40*np.ones(count)]
    direction[(x>1.78)&(y<.65)] = [-.29,-1.,-.19]
    local_groom = np.c_[hx*1.2,np.full(count,.47),hz+.11]@head_matrix.T
    direction = blend(direction,local_groom,face)
    if is_ear:
        direction = local_groom + np.array([0,0,.62])
    direction += rng.normal(0,.24,(count,3))
    direction -= (direction*normal).sum(axis=1)[:,None]*normal
    direction /= np.maximum(1.e-7,np.linalg.norm(direction,axis=1)[:,None])
    length = (rng.uniform(.025,.071,count)*(1-.52*face))*length_factor
    length *= np.where(rng.random(count)<.033,2.19,1)
    lengths = length[:,None]
    roots -= .002*normal
    positions = np.stack([roots,roots+lengths*(.20*normal + .13*direction),
                          roots+lengths*(.35*normal + .42*direction),
                          roots+lengths*(.37*normal + .83*direction)], axis=1)
    radii = rng.uniform(.00078,.00158,count)[:,None]*np.array([1.,.79,.49,.10])[None,:]
    tone = np.clip(color*rng.uniform(.59,1.57,count)[:,None], .019, .87)
    codes = np.floor((np.log(tone)+4)*4).astype(int)
    curve_data = bpy.data.hair_curves.new(obj.name+" | short fur")
    curve_data.add_curves([4]*count)
    curve_data.attributes["position"].data.foreach_set("vector",positions.astype(np.float32).ravel())
    radius = curve_data.attributes.get("radius") or curve_data.attributes.new("radius","FLOAT","POINT")
    radius.data.foreach_set("value",radii.astype(np.float32).ravel())
    used, ids = np.unique(codes,axis=0,return_inverse=True)
    for code in used:
        curve_data.materials.append(hair_material(tuple(code)))
    index_attr = curve_data.attributes.new("material_index","INT","CURVE")
    index_attr.data.foreach_set("value",ids.astype(np.int32))
    groom_obj = bpy.data.objects.new(curve_data.name,curve_data)
    coat.objects.link(groom_obj)
    groom_obj.hide_select = True

groom(body, 73000 if PREVIEW else 167000, 1.0)
groom(ear_left, 5100, .83, True)
groom(ear_right, 4900, .82, True)
plate_mat, plate_shader = paint_mat("Glazed porcelain with a printed pattern",(.87,.88,.86),.235)
plate_shader.inputs["Coat Weight"].default_value = .32
plate_shader.inputs["Coat Roughness"].default_value = .17
profile = [(0,.255),(1.39,.255),(1.65,.267),(1.82,.286),(1.94,.316),(2.18,.377),
           (2.43,.448),(2.67,.502),(2.84,.533),(2.94,.529),(2.98,.504),
           (2.96,.478),(2.83,.476),(2.65,.447),(2.39,.39),(2.1,.319),
           (1.78,.216),(1.53,.177),(1.49,.147),(1.45,.137),(1.39,.145),(1.38,.180),
           (1.18,.184),(0,.184)]
resolution = 380
verts = [(r*math.cos(a*math.tau/resolution),r*math.sin(a*math.tau/resolution),z)
         for r,z in profile for a in range(resolution)]
faces = [(i+j*resolution,i+(j+1)*resolution,(i+1)%resolution+(j+1)*resolution,(i+1)%resolution+j*resolution)
         for j in range(len(profile)-1) for i in range(resolution)]
plate = mesh("Porcelain plate",verts,faces,setting,plate_mat)
# Bake the decal onto the porcelain with flat UV coordinates.
size = 1024
t = np.linspace(-3.,3.,size,dtype=np.float32)
X,Y = np.meshgrid(t,t)
R = np.sqrt(X*X+Y*Y)
A = np.arctan2(Y,X)
ink = np.broadcast_to(np.array([.805,.825,.846],dtype=np.float32),(*R.shape,3)).copy()
rib = (.5+.5*np.cos(321*A))**5*smoothstep(1.78,2.36,R)*(1-smoothstep(2.83,2.96,R))
ink = blend(ink,[.36,.54,.66],rib*.30)
for i,(a,r,radius,pigment) in enumerate([
    (-2.27,2.34,.53,[.73,.32,.37]),(-.79,2.30,.60,[.91,.67,.10]),(.39,2.48,.39,[.25,.52,.78]),
    (2.64,2.56,.34,[.37,.61,.20]),(-1.45,2.61,.14,[.38,.56,.69]),(-1.81,2.59,.15,[.53,.73,.22]),
    (-.24,2.59,.15,[.37,.55,.23]),(-2.98,2.58,.14,[.79,.40,.45]),(1.94,2.48,.44,[.64,.28,.33])]):
    U = (X-r*math.cos(a))/radius
    V = (Y-r*math.sin(a))/radius
    theta = np.arctan2(V,U)
    d = np.sqrt(U*U+V*V)
    shape = .73+.21*np.cos(5*theta+i)+.047*np.sin(9*theta)
    petal = (1-smoothstep(shape-.032,shape+.011,d))*(.66+.18*np.cos(5*theta+i)*smoothstep(.2,1,d))
    ink = blend(ink,pigment,petal)
    spiral = .5+.5*np.cos(48*d+theta)
    center = (1-smoothstep(.23,.29,d))*(.35+.22*spiral)
    ink = blend(ink, [min(1, c*.76+.19) for c in pigment],center)
img = bpy.data.images.new("Plate decal",width=size,height=size,alpha=True,float_buffer=True)
pixels = np.ones((size,size,4),dtype=np.float32)
pixels[:,:,:3] = ink
img.pixels.foreach_set(pixels.ravel())
img.pack()
uv_layer = plate.data.uv_layers.new(name="Print")
xy = np.asarray(verts,dtype=np.float32)[:,:2]/6+.5
loop_vertices = np.zeros(len(plate.data.loops),dtype=np.int32)
plate.data.loops.foreach_get("vertex_index",loop_vertices)
uv_layer.data.foreach_set("uv",xy[loop_vertices].ravel())
nodes = plate_mat.node_tree.nodes
decal = nodes.new("ShaderNodeTexImage")
decal.image = img
plate_mat.node_tree.links.new(decal.outputs["Color"],plate_shader.inputs["Base Color"])

grout,_ = material("Warm pale grout",(.37,.267,.17),.85)
tile,tile_shader = noise_material("Amber ceramic tile",(.25,.087,.027),(.45,.181,.062),2.8,.43,62,.22,.019)
nodes=tile.node_tree.nodes
mapping=nodes.new("ShaderNodeVectorMath")
mapping.operation="MULTIPLY"
mapping.inputs[1].default_value=(.39,1.94,1.7)
coords=next(node for node in nodes if node.type=="TEX_COORD")
tile.node_tree.links.new(coords.outputs["Object"],mapping.inputs[0])
grain=next(node for node in nodes if node.type=="TEX_NOISE")
tile.node_tree.links.new(mapping.outputs[0],grain.inputs[0])
tile_shader.inputs["Coat Weight"].default_value=.16

def box(name,p,half,mat,angle=0,bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=2,location=p)
    o=move(bpy.context.object,setting)
    o.name=name
    o.scale=half
    o.rotation_euler.z=angle
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    o.data.materials.append(mat)
    if bevel:
        mod=o.modifiers.new("Softened edges","BEVEL")
        mod.width=bevel
        mod.segments=3
    return o

angle=-.48
box("Grout bed",(0,0,.073),(30,30,.056),grout)
for i in range(-3,4):
    for j in range(-4,4):
        u=4.15*i+(j%2)*.47-.46
        v=2.89*j+.38
        box("Ceramic floor tile",(u*math.cos(angle)-v*math.sin(angle),
             u*math.sin(angle)+v*math.cos(angle),.102),(2.057,1.429,.039),tile,angle,.022)
plaster, plaster_shader = noise_material("Worn warm plaster",(.41,.359,.279),(.66,.61,.508),1.55,.96,54,.42,.045)
nodes = plaster.node_tree.nodes
link = plaster.node_tree.links.new
coords = next(node for node in nodes if node.type=="TEX_COORD")
xyz = nodes.new("ShaderNodeSeparateXYZ")
link(coords.outputs["Generated"],xyz.inputs[0])
fade = nodes.new("ShaderNodeMapRange")
fade.inputs["From Min"].default_value=.0
fade.inputs["From Max"].default_value=.142
link(xyz.outputs["Z"],fade.inputs[0])
mix = nodes.new("ShaderNodeMixRGB")
mix.inputs[1].default_value=(.119,.079,.033,1)
link(fade.outputs[0],mix.inputs[0])
link(next(node for node in nodes if node.type=="VALTORGB").outputs[0],mix.inputs[2])
link(mix.outputs[0],plaster_shader.inputs["Base Color"])
box("Wall",(0,3.36,4.06),(15,.132,3.95),plaster,0,.021)

starch,starch_shader=noise_material("Pale uneven cooked starch",(.56,.415,.208),(.93,.818,.52),19,.58,88,.42,.014)
starch_shader.inputs["Subsurface Weight"].default_value=.08
starch_shader.inputs["Subsurface Radius"].default_value=(.41,.29,.18)
starch_shader.inputs["Subsurface Scale"].default_value=.145
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2)
source = bpy.context.object
unit_pts = positions(source)
unit_faces = np.array([p.vertices[:] for p in source.data.polygons])
bpy.data.objects.remove(source,do_unlink=True)
all_pts = []
all_faces = []
def morsel(place, scale):
    count=len(all_pts)*len(unit_pts)
    radius=1+rng.uniform(-.23,.23,len(unit_pts))
    local = unit_pts*radius[:,None]*scale
    a=rng.uniform(0,math.tau)
    local[:,:2] = local[:,:2]@np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]])
    all_pts.append(local+place)
    all_faces.append(unit_faces+count)
for i in range(780):
    a=rng.uniform(0,math.tau)
    r=rng.random()**.5
    x=-.32+1.67*r*math.cos(a)
    y=-.852+1.02*r*math.sin(a)+.105*math.sin(x*3.3)+.10*x
    p=.45+.56*max(0,1-r*r)**.74+.061*math.cos(x*4+y*6)
    z = rng.uniform(.34,max(.39,p)) if i<340 else p+rng.normal(0,.044)
    if x<-.87 and y>-.30:
        z-=.13
    if x>-.63 and y>-.40:
        z-=.15
    if x>1.11 and y>-.58:
        continue
    base=rng.uniform(.071,.151) if i<560 else rng.uniform(.035,.083)
    morsel((x,y,z),rng.uniform(.57,1.3,3)*base)
for i in range(65):
    a=rng.uniform(math.pi,math.tau)
    r=rng.uniform(1.00,1.10)
    x=-.32+1.67*r*math.cos(a)
    y=-.852+1.02*r*math.sin(a)+.105*math.sin(x*3.3)+.10*x
    morsel((x,y,.35+.05*abs(x)),rng.uniform(.024,.067,3))
mesh("Cooked food | irregular pieces",np.concatenate(all_pts),np.concatenate(all_faces),food,starch)

def aim(obj, point):
    obj.rotation_euler=(Vector(point)-obj.location).to_track_quat("-Z","Y").to_euler()

bpy.ops.object.camera_add(location=(.24,-9.88,9.10))
camera=move(bpy.context.object,rig)
camera.name="Camera | portrait composition"
aim(camera,(-.14,-.02,.60))
camera.rotation_euler = (camera.rotation_euler.to_quaternion() @ Quaternion((0,0,1),.125)).to_euler()
camera.data.lens=53
camera.data.dof.use_dof=True
camera.data.dof.focus_distance=(camera.location-Vector((-.78,.29,.81))).length
camera.data.dof.aperture_fstop=7.0
scene.camera=camera

def area(name,xyz,point,energy,size,color):
    bpy.ops.object.light_add(type="AREA",location=xyz)
    obj=move(bpy.context.object,rig)
    obj.name=name
    obj.data.energy=energy
    obj.data.size=size
    obj.data.color=color
    aim(obj,point)

area("Window light",(-4.7,-4.1,6.8),(-.7,.25,.6),680,4.1,(1,.91,.79))
area("Ceiling bounce",(1.9,1.5,5.6),(.1,.8,.1),165,3.8,(.78,.83,1))
scene.world=bpy.data.worlds.new("Room ambient light")
scene.world.use_nodes=True
scene.world.node_tree.nodes.get("Background").inputs[0].default_value=(.54,.63,.76,1)
scene.world.node_tree.nodes.get("Background").inputs[1].default_value=.26
scene.render.engine="CYCLES"
scene.cycles.samples=17 if PREVIEW else 72
scene.cycles.use_denoising=True
scene.cycles.adaptive_threshold=.05 if PREVIEW else .022
scene.render.resolution_x=1080
scene.render.resolution_y=1440
scene.render.resolution_percentage=63 if PREVIEW else 100
scene.view_settings.view_transform="AgX"
scene.view_settings.look="AgX - Medium High Contrast"
ref=bpy.data.images.load(str(ROOT/"images.jpg"))
ref.name="Reference | original photograph"
ref.pack()
ref.use_fake_user=True
bpy.ops.object.select_all(action="DESELECT")
for screen in bpy.data.screens:
    for area_item in screen.areas:
        if area_item.type=="VIEW_3D":
            space=area_item.spaces.active
            space.region_3d.view_perspective="CAMERA"
            space.overlay.show_overlays=False
            space.shading.color_type="MATERIAL"
            space.shading.studiolight_rotate_z=.18
scene.render.filepath="//kitten_realistic.png"
if not PREVIEW:
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"kitten_realistic.blend"))
else:
    scene.render.filepath=str(ROOT/"kitten_preview.png")
bpy.ops.render.render(write_still=True)





