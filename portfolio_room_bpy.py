# -*- coding: utf-8 -*-
"""
Dựng lại căn phòng portfolio (three.js) bằng Python trong Blender (bpy).
Dán vào tab Scripting -> Run Script. Chạy được cho Blender 4.x / 5.x.

Quy ước: toạ độ viết y hệt bản three.js (Y lên, Z hướng về camera).
Hàm conv() đổi sang toạ độ Blender (Z lên, Y đi vào trong): (x, y, z) -> (x, -z, y)
"""
import bpy
import bmesh
import math
import os
import random
from mathutils import Vector

# ====================== CẤU HÌNH ======================
ASSETS = r"D:\Huu Dat\portfolio\assets"      # thư mục assets của web (sửa lại cho đúng)
EXPORT_GLB = False                           # đổi True để xuất .glb ở cuối script
GLB_PATH = r"D:\Huu Dat\portfolio\room.glb"
RENDER_ENGINE_TRY = ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT")
random.seed(7)

# ====================== NỀN TẢNG ======================
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)

COLL = bpy.data.collections.new("Room")
bpy.context.scene.collection.children.link(COLL)


def conv(x, y, z):
    return Vector((x, -z, y))


def lin(h):
    def f(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (f(((h >> 16) & 255) / 255), f(((h >> 8) & 255) / 255), f((h & 255) / 255), 1.0)


_mats = {}


def _set(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def M(hexv, rough=0.85, metal=0.0, emit=0.0):
    key = (hexv, rough, metal, emit)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new("m_%06x" % hexv)
    try:
        m.use_nodes = True
    except Exception:
        pass
    b = m.node_tree.nodes["Principled BSDF"]
    _set(b, "Base Color", lin(hexv))
    _set(b, "Roughness", rough)
    _set(b, "Metallic", metal)
    if emit > 0:
        _set(b, "Emission Color", lin(hexv))
        _set(b, "Emission Strength", emit)
    _mats[key] = m
    return m


def IMG_M(filename, fallback_hex, rough=0.9):
    """Vật liệu dùng ảnh trong ASSETS; không có ảnh thì dùng màu thay thế."""
    path = os.path.join(ASSETS, filename)
    if not os.path.exists(path):
        return M(fallback_hex, rough)
    m = bpy.data.materials.new("img_" + filename)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(path)
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    _set(b, "Roughness", rough)
    return m


def gradient_mat(stops):
    """Vật liệu phát sáng chuyển màu theo chiều dọc (cho bầu trời ngoài cửa sổ)."""
    m = bpy.data.materials.new("sky")
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(uv.outputs["UV"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    els = ramp.color_ramp.elements
    while len(els) < len(stops):
        els.new(0.5)
    for el, (pos, hx) in zip(els, stops):
        el.position = pos
        el.color = lin(hx)
    return m


# ---------- tạo object ----------
def _link(name, data, parent, pos, rot, scl):
    ob = bpy.data.objects.new(name, data)
    COLL.objects.link(ob)
    ob.parent = parent
    ob.location = conv(*pos)
    ob.rotation_euler = (rot[0], -rot[2], rot[1])   # rot viết theo three: (rx, ry, rz)
    ob.scale = scl
    return ob


def _mesh(name, bm, mat, smooth):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if mat:
        me.materials.append(mat)
    if smooth:
        try:
            me.shade_smooth()
        except Exception:
            for p in me.polygons:
                p.use_smooth = True
    return me


def grp(name, pos=(0, 0, 0), ry=0.0, parent=None):
    ob = bpy.data.objects.new(name, None)
    COLL.objects.link(ob)
    ob.parent = parent
    ob.location = conv(*pos)
    ob.rotation_euler = (0, 0, ry)
    return ob


def box(name, w, h, d, pos, mat, parent=None, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    return _link(name, _mesh(name, bm, mat, False), parent, pos, rot, (w, d, h))


def cyl(name, rt, rb, h, pos, mat, parent=None, rot=(0, 0, 0), seg=24, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg,
                          radius1=rb, radius2=rt, depth=h)
    return _link(name, _mesh(name, bm, mat, smooth), parent, pos, rot, (1, 1, 1))


def cone(name, r, h, pos, mat, parent=None, rot=(0, 0, 0), seg=16):
    return cyl(name, 0.0, r, h, pos, mat, parent, rot, seg)


_sph = {}


def sphere(name, r, pos, mat, parent=None, scale3=(1, 1, 1), seg=16, rings=10, rot=(0, 0, 0)):
    key = (seg, rings, mat.name)
    if key not in _sph:
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
        _sph[key] = _mesh("sph", bm, mat, True)
    sx, sy, sz = scale3
    return _link(name, _sph[key], parent, pos, rot, (r * sx, r * sz, r * sy))


def quad(name, w, h, pos, mat, parent=None, flat=False, rot=(0, 0, 0)):
    """Mặt phẳng có UV. Mặc định đứng, hướng về camera; flat=True thì nằm ngửa."""
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5, calc_uvs=True)
    me = _mesh(name, bm, mat, False)
    r = (rot[0] if flat else rot[0] + math.pi / 2, rot[1], rot[2])
    ob = _link(name, me, parent, pos, (0, 0, 0), (w, h, 1))
    ob.rotation_euler = (r[0], -r[2], r[1])
    return ob


def tris(name, verts3, faces, mat, parent=None, pos=(0, 0, 0)):
    bm = bmesh.new()
    vs = [bm.verts.new(conv(*v)) for v in verts3]
    for f in faces:
        try:
            bm.faces.new([vs[i] for i in f])
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _link(name, _mesh(name, bm, mat, False), parent, pos, (0, 0, 0), (1, 1, 1))


def curve(name, pts3, radius, mat, parent=None, cyclic=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts3) - 1)
    for p, v in zip(sp.points, pts3):
        c = conv(*v)
        p.co = (c.x, c.y, c.z, 1.0)
    sp.use_cyclic_u = cyclic
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    COLL.objects.link(ob)
    ob.parent = parent
    return ob


# ====================== 1. PHÒNG & CỬA SỔ ======================
winCx = -0.08
WALL = M(0x9db8d4, 0.92)
box("Floor", 16, 0.1, 10, (0, -0.05, 1.0), M(0xb89668, 0.92))

# tường sau có lỗ cửa sổ x[-1.72,1.56], y[1.44,4.15] -> ghép bằng 4 tấm
T = 0.10
for nm, (x0, x1, y0, y1) in {
    "WallL": (-6.5, -1.72, 0, 5.6),
    "WallR": (1.56, 6.5, 0, 5.6),
    "WallBottom": (-1.72, 1.56, 0, 1.44),
    "WallTop": (-1.72, 1.56, 4.15, 5.6),
}.items():
    box(nm, x1 - x0, y1 - y0, T, ((x0 + x1) / 2, (y0 + y1) / 2, -2.5), WALL)

box("WallSide", 0.18, 5.6, 5.2, (-2.55, 2.8, -0.1), M(0xeadfd3, 0.92), rot=(0, 0.20, 0))
box("LeftLedge", 0.22, 0.10, 1.15, (-2.26, 1.38, 0.95), M(0xe2dccb), rot=(0, 0.20, 0))

TRIM = M(0xe2e7ee, 0.85)
TRIM_L = M(0xeef1f5, 0.85)
box("TrimL1", 0.18, 2.88, 0.14, (-1.81, 2.82, -2.45), TRIM)
box("TrimL2", 0.08, 2.80, 0.18, (-1.70, 2.82, -2.48), TRIM_L)
box("TrimR1", 0.18, 2.88, 0.14, (1.65, 2.82, -2.45), TRIM)
box("TrimR2", 0.08, 2.80, 0.18, (1.54, 2.82, -2.48), TRIM_L)
box("TrimTop", 3.68, 0.18, 0.16, (winCx, 4.22, -2.45), TRIM)
box("Sill1", 3.78, 0.08, 0.30, (winCx, 1.42, -2.39), TRIM_L)
box("Sill2", 3.62, 0.07, 0.15, (winCx, 1.35, -2.44), TRIM)
box("Transom", 3.26, 0.09, 0.09, (winCx, 1.98, -2.48), TRIM_L)
for i, mxp in enumerate((-0.96, -0.08, 0.80)):
    box("Mullion%d" % i, 0.065, 0.54, 0.07, (mxp, 1.70, -2.49), TRIM)

# --- cảnh tuyết ngoài cửa sổ ---
quad("Sky", 6.2, 4.05, (winCx, 2.68, -3.75),
     gradient_mat([(0.0, 0xf1f4fa), (0.45, 0xd5e2f2), (1.0, 0xa9c4e4)]))
box("SnowHill", 6.2, 0.9, 1.6, (winCx, 1.30, -3.65), M(0xeaf1fa, 0.95))
box("SnowHill2", 6.2, 0.5, 1.0, (winCx, 1.78, -3.70), M(0xdbe6f3, 0.95))
for i, (px, s) in enumerate([(-0.9, 1.0), (-0.6, 0.7), (0.9, 0.9), (1.15, 0.65), (1.5, 1.0)]):
    cone("OutPine%d" % i, 0.16 * s, 0.50 * s, (px, 2.10 + 0.25 * s, -3.55), M(0x6f9f95, 0.9))
    cyl("OutTrunk%d" % i, 0.015, 0.015, 0.12 * s, (px, 2.05, -3.55), M(0x6e472b))

# con đường tuyết + xe cổ
road = grp("OutRoad", (winCx, 1.48, -3.28))
box("SnowBank", 6.2, 0.52, 0.86, (0, -0.26, 0), M(0xe6eef8, 0.95), road)
box("RoadSurface", 6.2, 0.004, 0.62, (0, 0.002, 0), M(0x9aa9bc, 0.9), road)
for i in range(14):
    box("RoadDash%d" % i, 0.22, 0.003, 0.05, (-2.9 + i * 0.44, 0.005, 0), M(0xfaf8f0), road)
for rz in (-0.33, 0.33):
    box("Curb", 6.2, 0.028, 0.06, (0, 0.014, rz), M(0xf5f8fd, 0.95), road)

car = grp("Car", (-0.55, 1.484, -3.02))
CAR_BODY = M(0xd96857, 0.65)
box("CarBody", 0.58, 0.10, 0.22, (0, 0.09, 0), CAR_BODY, car)
box("CarCabin", 0.34, 0.09, 0.20, (-0.03, 0.18, 0), CAR_BODY, car)
box("CarGlass", 0.30, 0.06, 0.205, (-0.03, 0.185, 0), M(0xd8eaf8, 0.2), car)
for wx in (-0.175, 0.175):
    for wz in (-0.108, 0.108):
        cyl("Wheel", 0.048, 0.048, 0.034, (wx, 0.048, wz), M(0x272c34), car,
            rot=(math.pi / 2, 0, 0), seg=16)
box("CarTree", 0.16, 0.05, 0.10, (-0.04, 0.26, 0), M(0x3d7538), car)

# tuyết rơi
_snow_mat = M(0xffffff, 0.5, 0.0, 3.0)
for i in range(140):
    sphere("Snow", 0.012, (winCx + (random.random() - 0.5) * 4.8,
                           1.25 + random.random() * 3.15,
                           -2.65 - random.random() * 0.95), _snow_mat, seg=6, rings=4)

# ====================== 2. BÀN, GHẾ, TỦ ======================
OAK = M(0xcf9f62, 0.82)
OAK_D = M(0xa87943)
box("DeskTop", 2.38, 0.08, 1.50, (-0.10, 0.925, -1.23), OAK)
box("DeskApron", 2.22, 0.07, 0.06, (-0.10, 0.85, -0.54), OAK_D)
for i, (lx, lz) in enumerate([(-1.20, -1.88), (1.00, -1.88), (-1.20, -0.56), (1.00, -0.56)]):
    box("DeskLeg%d" % i, 0.08, 0.88, 0.08, (lx, 0.44, lz), OAK_D)

chair = grp("Chair", (0.14, 0, -0.28), 0.25)
WALNUT = M(0x7c5032)
box("Seat", 0.58, 0.045, 0.50, (0, 0.47, -0.22), WALNUT, chair)
box("Cushion", 0.54, 0.045, 0.46, (0, 0.51, -0.22), M(0xe5e0d5), chair)
for i, (lx, lz) in enumerate([(-0.24, -0.42), (0.24, -0.42), (-0.24, -0.02), (0.24, -0.02)]):
    box("ChairLeg%d" % i, 0.05, 0.46, 0.05, (lx, 0.23, lz), WALNUT, chair)
for px in (-0.24, 0.24):
    box("ChairPost", 0.048, 0.50, 0.048, (px, 0.72, -0.01), WALNUT, chair, rot=(0.06, 0, 0))
box("ChairBack", 0.64, 0.24, 0.045, (0, 0.88, 0.01), WALNUT, chair, rot=(0.06, 0, 0))

cab = grp("Cabinet", (1.68, 0, -1.22))
box("CabBody", 0.82, 0.86, 1.08, (0, 0.43, 0), M(0xb5bcc6), cab)
box("CabPanel", 0.70, 0.30, 0.025, (0, 0.62, 0.545), M(0xa9b1bc), cab)
box("CabHandle", 0.18, 0.055, 0.038, (0, 0.73, 0.555), M(0xb88b4a), cab)
cup = grp("PencilCup", (-0.18, 0.86, 0.06), parent=cab)
cyl("Cup", 0.075, 0.07, 0.20, (0, 0.10, 0), M(0xeae5d7), cup)
for i, (px, py, pz, rx, rz, col) in enumerate([
        (-0.025, 0.20, -0.015, 0.14, 0.08, 0x5f4631), (0.025, 0.21, -0.01, -0.16, 0.05, 0xc88b3a),
        (0.0, 0.22, 0.025, 0.05, -0.15, 0x4f6439), (-0.032, 0.19, 0.018, 0.18, -0.10, 0x3b3d38),
        (0.032, 0.19, 0.018, -0.12, -0.12, 0xb8563c)]):
    cyl("Pencil%d" % i, 0.009, 0.009, 0.24, (px, py, pz), M(col), cup, rot=(rx, 0, rz), seg=8)
cb = grp("CabBook", (0.15, 0.86, 0.08), 0.08, cab)
box("BookCover", 0.36, 0.065, 0.46, (0, 0.032, 0), M(0xc79b63), cb)
box("BookPages", 0.33, 0.048, 0.43, (0.012, 0.033, 0), M(0xf4efe2), cb)

# ====================== 3. CÂY THÔNG NOEL ======================
tree = grp("ChristmasTree", (-1.85, 0, -1.72))
cyl("SnowSkirt", 0.68, 0.68, 0.07, (0, 0.035, 0), M(0xf5f8fc, 0.92), tree, seg=32)
cyl("Trunk", 0.085, 0.175, 0.95, (0, 0.475, 0), M(0x6b4429, 0.9), tree, seg=20)
cone("CoreCone", 0.46, 2.05, (0, 1.72, 0), M(0x234722, 0.95), tree, seg=18)

PINES = [M(0x3f7838, 0.72), M(0x498440, 0.72), M(0x376c32, 0.72), M(0x528e47, 0.72)]
TIERS = [  # y, chiều dài cành, scale, số cành
    (0.88, 0.74, 1.08, 14), (1.12, 0.67, 1.02, 13), (1.35, 0.59, 0.95, 12),
    (1.57, 0.52, 0.88, 11), (1.78, 0.44, 0.81, 10), (1.98, 0.37, 0.73, 9),
    (2.17, 0.30, 0.65, 8), (2.35, 0.23, 0.56, 7), (2.51, 0.16, 0.46, 6)]
DROOP = 0.32
for ti, (ty_, ln, sc, n) in enumerate(TIERS):
    twist = (ti % 2) * (math.pi / n) + ti * 0.19
    for k in range(n):
        ang = k / n * 2 * math.pi + twist + (random.random() - 0.5) * 0.06
        reach = ln * (0.96 + random.random() * 0.08)
        rc = reach / 2 * math.cos(DROOP)
        zc = ty_ - reach / 2 * math.sin(DROOP)
        b = sphere("Bough", 1.0, (0, 0, 0), PINES[(ti + k) % 4], tree, seg=12, rings=8)
        b.location = conv(0, 0, 0)
        b.location = Vector((math.cos(ang) * rc, math.sin(ang) * rc, zc))
        b.scale = (reach / 2, 0.255 * sc * 0.9, 0.142 * sc * 1.25)
        b.rotation_euler = (0, DROOP, ang)

cone("Crown", 0.15, 0.42, (0, 2.58, 0), PINES[1], tree)


def outer_r(y):
    u = max(0.0, min(1.0, (y - 0.62) / (2.68 - 0.62)))
    return 0.71 * (1 - 0.86 * u ** 0.94)


GOLD = M(0xe8bd4c, 0.30, 0.55)
SILVER = M(0xe3ebf5, 0.28, 0.48)


def garland(y0, y1, turns, swags, sag, a0, mat):
    pts = []
    for i in range(97):
        u = i / 96
        by = y0 + (y1 - y0) * u
        ang = a0 + u * 2 * math.pi * turns
        dip = abs(math.sin(u * math.pi * turns * swags))
        y = by - sag * (0.25 + 0.75 * dip)
        r = outer_r(y) * (0.95 + 0.05 * (1 - dip))
        pts.append((-1.85 + math.cos(ang) * r, y, -1.72 + math.sin(ang) * r))
    curve("Garland", pts, 0.013, mat)


garland(0.76, 1.18, 1.05, 6, 0.055, -0.4, GOLD)
garland(1.16, 1.56, 1.05, 6, 0.048, 0.8, SILVER)
garland(1.54, 1.94, 1.05, 5, 0.042, 2.1, GOLD)
garland(1.92, 2.28, 1.02, 5, 0.034, 3.4, SILVER)
garland(2.26, 2.58, 0.95, 4, 0.026, 4.6, GOLD)

ORN = [M(0xcc352d, 0.2, 0.2), M(0x3b7ec2, 0.2, 0.2), M(0xe3af3c, 0.2, 0.3),
       M(0x418d42, 0.2, 0.2), M(0xdfe6ef, 0.18, 0.4)]
oi = 0
for ri, (py, count) in enumerate([(0.72, 8), (1.08, 7), (1.44, 6), (1.80, 5), (2.16, 4)]):
    for k in range(count):
        ang = k / count * 2 * math.pi + ri * 0.68
        y = py + (k % 2) * 0.09
        r = outer_r(y) * 0.96
        p = (math.cos(ang) * r, y, math.sin(ang) * r)
        sphere("Bauble", 0.052, p, ORN[oi % 5], tree, seg=14, rings=10)
        cyl("BaubleCap", 0.014, 0.017, 0.018, (p[0], y + 0.053, p[2]), GOLD, tree, seg=10)
        oi += 1

BULB = M(0xfff4c8, 0.3, 0.0, 12.0)
for i in range(44):
    u = i / 43
    y = 0.74 + u * 1.82
    r = outer_r(y) * 0.89
    ang = u * 2 * math.pi * 5.4 + 0.3
    sphere("FairyLight", 0.017, (math.cos(ang) * r, y, math.sin(ang) * r), BULB, tree, seg=8, rings=6)

# ngôi sao 5 cánh (khối phồng)
star_pts = []
for i in range(10):
    a = math.pi / 2 + i * math.pi / 5
    rad = 0.145 if i % 2 == 0 else 0.064
    star_pts.append((math.cos(a) * rad, math.sin(a) * rad))
verts = [(0, 0, 0.052), (0, 0, -0.052)] + [(x, y, 0) for x, y in star_pts]
faces = []
for i in range(10):
    a, b = 2 + i, 2 + (i + 1) % 10
    faces += [(0, a, b), (1, b, a)]
star = tris("Star", [(vx, vy + 2.91, vz) for vx, vy, vz in verts], faces,
            M(0xffcf58, 0.26, 0.35, 2.5), tree)
cone("Finial", 0.032, 0.12, (0, 2.79, 0), GOLD, tree, seg=12)


def gift(x, z, w, h, d, ry, col, rib):
    g = grp("Gift", (x, 0.045, z), ry, tree)
    rm = M(rib, 0.38, 0.22)
    box("GiftBox", w, h, d, (0, h / 2, 0), M(col, 0.65), g)
    box("RibbonA", w + 0.01, h + 0.008, 0.032, (0, h / 2, 0), rm, g)
    box("RibbonB", 0.032, h + 0.008, d + 0.01, (0, h / 2, 0), rm, g)
    for s in (-1, 1):
        sphere("Bow", 0.028, (s * 0.024, h + 0.02, 0), rm, g, scale3=(1.2, 0.7, 0.8), seg=10, rings=6)


gift(-0.24, 0.36, 0.22, 0.17, 0.22, 0.22, 0xd43b34, 0xf2c350)
gift(0.28, 0.34, 0.21, 0.16, 0.21, -0.25, 0xe2af48, 0xc8372d)
gift(0.05, 0.44, 0.17, 0.13, 0.17, 0.12, 0x3c78bc, 0xf2c350)
gift(-0.34, 0.12, 0.19, 0.18, 0.19, 0.42, 0x2f598f, 0xd94136)

# ====================== 4. ĐỒ VẬT TRÊN BÀN ======================
# --- Màn hình (Skills) ---
mon = grp("Monitor", (-0.14, 0.965, -1.62))
box("MonBase", 0.34, 0.016, 0.24, (0, 0.008, 0), M(0xdad6c9), mon)
box("MonNeck", 0.13, 0.28, 0.022, (0, 0.14, -0.03), M(0xd2cec0), mon, rot=(-0.10, 0, 0))
box("MonBody", 1.18, 0.76, 0.038, (0, 0.55, 0), M(0xebe7da), mon)
box("MonChin", 1.18, 0.09, 0.040, (0, 0.215, 0.002), M(0xe2ddd0), mon)
SCR = M(0xf8f6ef, 0.4, 0.0, 0.6)
quad("Screen", 1.09, 0.60, (0, 0.585, 0.021), SCR, mon)
quad("ScreenSide", 0.18, 0.60, (-0.455, 0.585, 0.0215), M(0xeeeadf, 0.4, 0, 0.5), mon)
for i, pct in enumerate((0.9, 0.85, 0.8)):
    cx = -0.20 + i * 0.30
    quad("Card%d" % i, 0.26, 0.13, (cx, 0.70, 0.022), M(0xffffff, 0.4, 0, 0.7), mon)
    quad("CardBar%d" % i, 0.22 * pct, 0.014, (cx - 0.11 * (1 - pct), 0.665, 0.0225), M(0x86aad1, 0.4, 0, 0.8), mon)
quad("Chart", 0.78, 0.26, (-0.02, 0.48, 0.022), M(0xffffff, 0.4, 0, 0.7), mon)
curve("ChartLine", [(-0.34 + i * 0.075, 0.42 + 0.08 * math.sin(i * 0.55) + i * 0.012, 0.0235)
                    for i in range(10)], 0.003, M(0x6f93bb, 0.4, 0, 1.0), mon)

# bàn phím + chuột
kb = grp("Keyboard", (0.0, 0.012, 0.72), parent=mon)
box("KbBase", 0.62, 0.020, 0.23, (0, 0, 0), M(0xcfcbc0), kb, rot=(0.04, 0, 0))
for r in range(5):
    box("KeyRow%d" % r, 0.58, 0.008, 0.032, (0, 0.013, -0.09 + r * 0.045), M(0xf5f2e9), kb, rot=(0.04, 0, 0))
sphere("Mouse", 0.056, (0.43, 0.012, 0.74), M(0xf5f2e8), mon, scale3=(0.82, 0.42, 1.25))

# --- Hộp file organizer 01-04 (Projects) ---
fp = grp("FolderBox", (-0.88, 0.965, -1.42), 0.04)
WOOD = M(0xb38852)
box("FBBottom", 0.52, 0.026, 0.34, (0, 0.013, 0), WOOD, fp)
box("FBFront", 0.52, 0.13, 0.022, (0, 0.065, 0.16), WOOD, fp)
box("FBBack", 0.52, 0.30, 0.022, (0, 0.15, -0.16), WOOD, fp)
box("FBLeft", 0.022, 0.24, 0.34, (-0.25, 0.12, 0), WOOD, fp)
box("FBRight", 0.022, 0.24, 0.34, (0.25, 0.12, 0), WOOD, fp)
for i, hx in enumerate((0x9fd0c2, 0xf0cf8a, 0xb3a9d9, 0xe8a08a)):
    f = grp("Folder%d" % (i + 1), (0, 0.03 + i * 0.016, 0.095 - i * 0.066), parent=fp)
    tx = -0.23 + 0.018 + i * 0.105 + 0.0575
    box("FolderBody", 0.46, 0.34, 0.010, (0, 0.17, 0), M(hx, 0.86), f)
    box("FolderTab", 0.115, 0.046, 0.010, (tx, 0.363, 0), M(hx, 0.86), f)
    box("FolderPaper", 0.424, 0.328, 0.006, (0, 0.184, -0.008), M(0xf6f2e6), f)

# --- Sổ tay (Blog) ---
nb = grp("Notebooks", (-0.78, 0.965, -0.84), 0.05)
box("NB1", 0.28, 0.036, 0.36, (-0.22, 0.018, -0.04), M(0x4f6f94), nb)
box("NB1p", 0.26, 0.028, 0.34, (-0.21, 0.018, -0.04), M(0xf5efe0), nb)
box("NBtop", 0.25, 0.030, 0.32, (-0.21, 0.050, -0.03), M(0xd9ba79), nb, rot=(0, -0.08, 0))
jr = grp("Journal", (0.15, 0, 0.05), -0.34, nb)
box("JrCover", 0.24, 0.030, 0.34, (0, 0.015, 0), M(0x6b4c35), jr)
box("JrPages", 0.22, 0.022, 0.32, (0.006, 0.015, 0), M(0xf5efe0), jr)
box("JrSpine", 0.018, 0.034, 0.345, (0.07, 0.016, 0), M(0x2d2620), jr)

# --- Khung ảnh chân dung (About) ---
ph = grp("PhotoFrame", (0.56, 0.965, -1.52), -0.12)
box("PhFrame", 0.30, 0.38, 0.026, (0, 0.19, 0), M(0x9e7142), ph)
box("PhEasel", 0.10, 0.25, 0.018, (0, 0.12, -0.06), M(0x7c5630), ph, rot=(0.35, 0, 0))
quad("PhImage", 0.24, 0.32, (0, 0.19, 0.0145), IMG_M("my_image.jpg", 0x4f6f94), ph)

# --- Đèn bàn gốm men ngọc (Lamp) ---
lamp = grp("Lamp", (0.84, 0.965, -1.60))
BRONZE = M(0x4a2e1b, 0.28, 0.72)
COPPER = M(0x9c5e35, 0.26, 0.72)
cyl("LampBase", 0.07, 0.094, 0.036, (0, 0.018, 0), BRONZE, lamp)
sphere("LampUrn", 0.11, (0, 0.165, 0), M(0x597476, 0.16, 0.08), lamp, scale3=(1, 1.15, 1), seg=28, rings=18)
cyl("LampNeck", 0.03, 0.066, 0.03, (0, 0.292, 0), COPPER, lamp)
cyl("LampStem", 0.013, 0.013, 0.08, (0, 0.34, 0), COPPER, lamp)
sphere("LampBulb", 0.032, (0, 0.41, 0), M(0xfff3c8, 0.3, 0.0, 15.0), lamp)
SHADE = M(0xeadfce, 0.88, 0.0, 1.2)
cyl("LampShade", 0.116, 0.198, 0.254, (0, 0.445, 0), SHADE, lamp, seg=8, smooth=False)
cyl("ShadeRimBot", 0.2, 0.2, 0.008, (0, 0.318, 0), M(0xa69e92), lamp, seg=8, smooth=False)

lp = bpy.data.lights.new("LampLight", "POINT")
lp.energy = 45
lp.color = (1.0, 0.79, 0.49)
lp.shadow_soft_size = 0.08
lo = bpy.data.objects.new("LampLight", lp)
COLL.objects.link(lo)
lo.location = conv(0.84, 1.38, -1.60)

# --- Tai nghe (Music) & cốc cà phê ---
hp = grp("Headphones", (0.54, 0.965, -1.16), 0.28)
curve("HpBand", [(0.115 * math.cos(t), 0.020, -0.015 - 0.115 * math.sin(t))
                 for t in [i * math.pi / 16 for i in range(17)]], 0.015, M(0x5e5c55), hp)
for ex in (-0.09, 0.09):
    cyl("HpCup", 0.058, 0.058, 0.040, (ex, 0.020, 0.04), M(0x76736b), hp, seg=20)

mug = grp("Mug", (0.84, 0.965, -1.18))
cyl("MugBody", 0.062, 0.056, 0.135, (0, 0.068, 0), M(0xc78962), mug, seg=24)
cyl("MugCoffee", 0.054, 0.054, 0.008, (0, 0.132, 0), M(0x4a2f1d), mug)
curve("MugHandle", [(0.060 + 0.038 * math.sin(t), 0.070 + 0.038 * math.cos(t), 0.015)
                    for t in [-math.pi / 2 + i * math.pi / 12 for i in range(13)]],
      0.010, M(0xc78962), mug)

# --- Phong bì niêm sáp (Contact) ---
ev = grp("Envelope", (0.62, 0.965, -0.82), 0.04)
box("EnvBody", 0.35, 0.012, 0.22, (0, 0.006, 0), M(0xf6f2e6), ev)
tris("EnvFlap", [(-0.172, 0.0125, -0.108), (0.172, 0.0125, -0.108), (0, 0.0125, 0.02)],
     [(0, 1, 2)], M(0xe9e3d2), ev)
cyl("WaxSeal", 0.016, 0.016, 0.006, (0, 0.015, 0.02), M(0xb94a38, 0.5), ev, seg=20)

# ====================== 5. TƯỜNG PHẢI: BẢNG CORK & KHUNG ======================
cork = grp("Corkboard", (2.35, 2.22, -2.46))
box("CorkFrame", 0.92, 0.68, 0.04, (0, 0, 0), M(0xa97d4d), cork)
box("CorkFace", 0.82, 0.58, 0.018, (0, 0, 0.018), M(0xb88f5c), cork)
for i, (nx, ny, rot) in enumerate([(-0.27, 0.12, 0.06), (0.01, 0.14, -0.04), (0.28, 0.11, 0.05),
                                   (-0.23, -0.13, -0.05), (0.06, -0.14, 0.03), (0.29, -0.11, -0.04)]):
    n = grp("Note%d" % i, (nx, ny, 0.032), 0, cork)
    quad("NotePaper", 0.18, 0.21, (0, 0, 0), M(0xf6f2e5), n, rot=(0, 0, rot))
    quad("NoteHead", 0.14, 0.018, (0, 0.04, 0.001), M(0x7a9cc4), n, rot=(0, 0, rot))
    quad("NoteLine", 0.10, 0.012, (-0.02, 0.0, 0.001), M(0x4c5446), n, rot=(0, 0, rot))

yt = grp("YouTubeFrame", (2.09, 3.14, -2.46))
box("YtBack", 0.42, 0.42, 0.014, (0, 0, 0.007), M(0xffffff), yt)
if os.path.exists(os.path.join(ASSETS, "youtube.jpg")):
    quad("YtImage", 0.24, 0.17, (0, 0, 0.0145), IMG_M("youtube.jpg", 0xff0000), yt)
else:
    box("YtRed", 0.24, 0.17, 0.004, (0, 0, 0.016), M(0xff0000, 0.6), yt)
    tris("YtPlay", [(-0.025, -0.04, 0.0185), (0.04, 0.0, 0.0185), (-0.025, 0.04, 0.0185)],
         [(0, 1, 2)], M(0xffffff), yt)

aw = grp("CertFrame", (2.35, 3.16, -2.46))
box("CertFrameOuter", 0.62, 0.88, 0.044, (0.40, 0.06, 0), M(0x3a352f), aw)
box("CertPaper", 0.54, 0.80, 0.006, (0.40, 0.06, 0.022), M(0xede8da), aw)
quad("CertImage", 0.48, 0.68, (0.40, 0.06, 0.026),
     IMG_M("certificate/TranHuuDat_VibeCoding.png", 0xf6f2e6), aw)

# ====================== 6. ÁNH SÁNG, THẾ GIỚI, CAMERA ======================
scn = bpy.context.scene
world = scn.world or bpy.data.worlds.new("World")
scn.world = world
try:
    world.use_nodes = True
except Exception:
    pass
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs["Color"].default_value = lin(0xc9d4e0)
    bg.inputs["Strength"].default_value = 0.9

sun = bpy.data.lights.new("Sun", "SUN")
sun.energy = 3.2
sun.color = (1.0, 0.94, 0.80)
sun.angle = math.radians(4)
so = bpy.data.objects.new("Sun", sun)
COLL.objects.link(so)
so.location = conv(-4.2, 3.9, 3.6)
d = conv(0.2, 0.8, -1.4) - so.location
so.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

tl = bpy.data.lights.new("TreeGlow", "POINT")
tl.energy = 60
tl.color = (1.0, 0.85, 0.63)
to = bpy.data.objects.new("TreeGlow", tl)
COLL.objects.link(to)
to.location = conv(-1.85, 1.55, -1.08)

STOPS = {  # y hệt STOPS trong bản web: (vị trí camera), (điểm nhìn)
    "hero": ((-0.05, 2.50, 3.12), (-0.05, 1.94, -2.50)),
    "projects": ((-0.72, 1.72, 0.58), (-0.88, 1.15, -1.48)),
    "skills": ((-0.15, 1.66, 0.65), (-0.15, 1.42, -1.68)),
    "about": ((0.48, 1.56, 0.42), (0.52, 1.20, -1.58)),
    "blog": ((-0.78, 1.62, 0.55), (-0.76, 0.98, -0.88)),
    "contact": ((0.58, 1.58, 0.52), (0.60, 0.97, -0.85)),
    "experience": ((1.95, 2.25, 0.95), (2.35, 2.22, -2.46)),
    "awards": ((2.25, 3.16, 0.85), (2.75, 3.22, -2.46)),
    "channel": ((1.75, 3.08, 0.78), (2.09, 3.14, -2.46)),
    "window": ((-0.08, 2.08, 0.25), (-0.08, 1.88, -3.15)),
}

cam_data = bpy.data.cameras.new("PortfolioCam")
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24.0
cam_data.lens = 24.0 / (2 * math.tan(math.radians(36) / 2))   # fov dọc 36° như three.js
cam_data.clip_end = 80
cam = bpy.data.objects.new("PortfolioCam", cam_data)
COLL.objects.link(cam)
target = bpy.data.objects.new("CamTarget", None)
COLL.objects.link(target)
trk = cam.constraints.new("TRACK_TO")
trk.target = target
trk.track_axis = "TRACK_NEGATIVE_Z"
trk.up_axis = "UP_Y"
scn.camera = cam


def goto(name="hero"):
    """Gõ goto('projects') ở Console để nhảy camera tới từng vật, giống web."""
    pos, look = STOPS[name]
    cam.location = conv(*pos)
    target.location = conv(*look)


goto("hero")

scn.render.resolution_x = 1920
scn.render.resolution_y = 1080
for eng in RENDER_ENGINE_TRY:
    try:
        scn.render.engine = eng
        break
    except TypeError:
        continue

try:  # đưa viewport vào chế độ Material Preview + nhìn qua camera
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            for sp in area.spaces:
                if sp.type == "VIEW_3D":
                    sp.shading.type = "MATERIAL"
                    sp.region_3d.view_perspective = "CAMERA"
except Exception:
    pass

if EXPORT_GLB:
    bpy.ops.export_scene.gltf(filepath=GLB_PATH, export_format="GLB", use_selection=False)
    print("Đã xuất:", GLB_PATH)

print("Xong! Gõ goto('projects') ở Console để thử các góc camera.")
