# SPDX-License-Identifier: GPL-3.0-or-later
"""
Christmas Cube — triple-click the default cube in Object Mode.
The cube unfolds like a cardboard box and a present pops out.
"""

import bpy
import bmesh
import math
import time
import functools
import traceback
import random
import os
from mathutils import Matrix, Vector, Quaternion
from bpy_extras import view3d_utils

COLL_NAME = "Christmas Surprise"
TAG = "xmas_surprise"
CLICK_WINDOW = 0.75      # seconds allowed for the three clicks
DEDUPE = 0.03            # Blender re-sends unhandled double-clicks as presses
FPS = 60.0
END_TIME = 3.4

GREETINGS = (
    "Wish your renders to be finished before Christmas.",
    "Merry Christmas_final_v12_APPROVED.blend",
    "May your GPU be as warm as your family evenings.",
    "Ho Ho Ho! May your normals never flip.",
    "May your Christmas dinner be the only thing baked overnight.",
    "May your resources be packed automatically.",
    "Please don't delete the default cube.",
    "May your Christmas be merry and your topology clean.",
    "Eat, drink, blender!",
    "This year you cooked! Time for a Christmas dinner!",
    "No emails. No meetings.",
    "May your unwraps not be in Blender only!",
)
SIGNATURE = "Merry Christmas from Aufeer team!"
WRAP = 24                # characters per line before wrapping

_watched = set()         # window pointers that already have a click watcher
_clicks = []
_anim = None
_shutdown = False
_last_greeting = None


# --------------------------------------------------------------------------
# easing
# --------------------------------------------------------------------------

def _seg(t, a, b):
    return min(1.0, max(0.0, (t - a) / (b - a)))


def _ease_out_cubic(k):
    return 1.0 - (1.0 - k) ** 3


def _ease_in_out(k):
    return 3 * k * k - 2 * k * k * k


def _ease_out_back(k, s=1.9):
    k -= 1.0
    return 1.0 + k * k * ((s + 1.0) * k + s)


def _ease_out_bounce(k):
    n, d = 7.5625, 2.75
    if k < 1 / d:
        return n * k * k
    if k < 2 / d:
        k -= 1.5 / d
        return n * k * k + 0.75
    if k < 2.5 / d:
        k -= 2.25 / d
        return n * k * k + 0.9375
    k -= 2.625 / d
    return n * k * k + 0.984375


# --------------------------------------------------------------------------
# building blocks
# --------------------------------------------------------------------------

def _material(name, rgb, metallic=0.0, roughness=0.5):
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*rgb, 1.0)          # Solid-mode colour
        mat.metallic = metallic
        mat.roughness = roughness
        try:
            if not mat.node_tree:
                mat.use_nodes = True
        except Exception:
            pass
        nt = getattr(mat, "node_tree", None)
        bsdf = nt.nodes.get("Principled BSDF") if nt else None
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
            bsdf.inputs["Metallic"].default_value = metallic
            bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _new_obj(coll, name, data, parent=None, loc=(0, 0, 0), mat=None):
    ob = bpy.data.objects.new(name, data)
    ob[TAG] = True
    if data is not None:
        data[TAG] = True
        if mat is not None:
            data.materials.append(mat)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    return ob


def _mesh_from_bm(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def _quad_mesh(name, verts, outward):
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new(v) for v in verts])
    f.normal_update()
    if f.normal.dot(Vector(outward)) < 0:
        f.normal_flip()
    return _mesh_from_bm(name, bm)


def _box_mesh(name, size, loc=(0, 0, 0)):
    bm = bmesh.new()
    m = Matrix.Translation(loc) @ Matrix.Diagonal((*size, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    return _mesh_from_bm(name, bm)


def _torus_mesh(name, R, r, matrix, seg=28, ring=10, r2=None):
    r2 = r if r2 is None else r2
    bm = bmesh.new()
    rows = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        row = []
        for j in range(ring):
            b = 2 * math.pi * j / ring
            p = Vector(((R + r * math.cos(b)) * math.cos(a),
                        (R + r * math.cos(b)) * math.sin(a),
                        r2 * math.sin(b)))
            row.append(bm.verts.new(matrix @ p))
        rows.append(row)
    for i in range(seg):
        for j in range(ring):
            a, b = rows[i], rows[(i + 1) % seg]
            bm.faces.new((a[j], b[j], b[(j + 1) % ring], a[(j + 1) % ring]))
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    return _mesh_from_bm(name, bm)


def _sphere_mesh(name, radius, loc):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=radius,
                              matrix=Matrix.Translation(loc))
    for f in bm.faces:
        f.smooth = True
    return _mesh_from_bm(name, bm)


def _bevel(ob, width=0.025, segments=4):
    for p in ob.data.polygons:
        p.use_smooth = True
    mod = ob.modifiers.new("Bevel", 'BEVEL')
    mod.width = width
    mod.segments = segments
    mod.limit_method = 'ANGLE'
    try:
        mod.harden_normals = True
    except Exception:
        pass


def _text(coll, name, body, size, mat, parent, loc, extrude, weight=0.0):
    cu = bpy.data.curves.new(name, type='FONT')
    font = _modern_font()
    if font:
        cu.font = font
    cu.body = body
    cu.offset = weight
    cu.size = size
    cu.extrude = extrude
    cu.bevel_depth = 0.004
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    return _new_obj(coll, name, cu, parent, loc, mat)



def _modern_font():
    """Inter ships inside Blender on every OS, so it renders the same on Mac and Windows."""
    font = bpy.data.fonts.get("Xmas Inter")
    if font:
        return font
    try:
        path = os.path.join(bpy.utils.system_resource('DATAFILES', path="fonts"), "Inter.woff2")
        if os.path.exists(path):
            font = bpy.data.fonts.load(path, check_existing=True)
            font.name = "Xmas Inter"
            return font
    except Exception:
        pass
    return None                      # falls back to Blender's built-in font


def _wrap(text, width=WRAP):
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    return lines


def _pick_greeting():
    global _last_greeting
    pool = [g for g in GREETINGS if g != _last_greeting] or list(GREETINGS)
    _last_greeting = random.choice(pool)
    return _last_greeting

# --------------------------------------------------------------------------
# the surprise
# --------------------------------------------------------------------------

def _build(scene, cube, view_rot):
    coll = bpy.data.collections.get(COLL_NAME)
    if coll is None:
        coll = bpy.data.collections.new(COLL_NAME)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)

    card = cube.active_material or _material("Xmas Cardboard", (0.8, 0.8, 0.8))
    box_mat = _material("Xmas Box Burgundy", (0.30, 0.012, 0.025), roughness=0.6)
    ribbon = _material("Xmas Satin Champagne", (0.85, 0.64, 0.36), metallic=0.6, roughness=0.3)
    ink = _material("Xmas Note White", (0.96, 0.94, 0.9), roughness=0.5)

    # root sits at the bottom centre of the cube
    base = cube.matrix_world @ Matrix.Translation((0, 0, -1))
    root = _new_obj(coll, "Xmas Box", None)
    root.empty_display_size = 0.01
    root.matrix_world = base

    def flap(name, parent, loc, verts, outward):
        ob = _new_obj(coll, name, _quad_mesh(name, verts, outward), parent, loc, card)
        mod = ob.modifiers.new("Cardboard", 'SOLIDIFY')
        mod.thickness = 0.04
        mod.offset = -1.0
        return ob

    sx = [(-1, 0, 0), (1, 0, 0), (1, 0, 2), (-1, 0, 2)]
    sy = [(0, -1, 0), (0, 1, 0), (0, 1, 2), (0, -1, 2)]
    flap("Xmas Bottom", root, (0, 0, 0),
         [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], (0, 0, -1))
    front = flap("Xmas Front", root, (0, -1, 0), sx, (0, -1, 0))
    back = flap("Xmas Back", root, (0, 1, 0), sx, (0, 1, 0))
    right = flap("Xmas Right", root, (1, 0, 0), sy, (1, 0, 0))
    left = flap("Xmas Left", root, (-1, 0, 0), sy, (-1, 0, 0))
    top = flap("Xmas Top", back, (0, 0, 2),
               [(-1, -2, 0), (1, -2, 0), (1, 0, 0), (-1, 0, 0)], (0, 0, 1))

    # the present: a rigid designer box with a slip-on lid and a flat satin bow
    gift = _new_obj(coll, "Xmas Gift", None, root)
    gift.empty_display_size = 0.01
    gift.scale = (0.001,) * 3
    body = _new_obj(coll, "Xmas Gift Body",
                    _box_mesh("Xmas Gift Body", (1.1, 1.1, 0.78), (0, 0, 0.39)), gift, mat=box_mat)
    _bevel(body, 0.03)
    for i, sz in enumerate(((1.112, 0.07, 0.6), (0.07, 1.112, 0.6))):
        _new_obj(coll, f"Xmas Gift Band {i}", _box_mesh("Xmas Band", sz, (0, 0, 0.3)), gift, mat=ribbon)

    lid = _new_obj(coll, "Xmas Gift Lid", None, gift, (0, 0, 0.6))
    lid.empty_display_size = 0.01
    lb = _new_obj(coll, "Xmas Lid Box",
                  _box_mesh("Xmas Lid", (1.16, 1.16, 0.26), (0, 0, 0.13)), lid, mat=box_mat)
    _bevel(lb, 0.035)
    for i, sz in enumerate(((1.172, 0.07, 0.272), (0.07, 1.172, 0.272))):
        _new_obj(coll, f"Xmas Lid Band {i}", _box_mesh("Xmas Band", sz, (0, 0, 0.135)), lid, mat=ribbon)
    top_z = 0.272
    for i, side in enumerate((-1, 1)):
        m = (Matrix.Translation((side * 0.15, 0, top_z + 0.055))
             @ Matrix.Rotation(side * -0.38, 4, 'Y')
             @ Matrix.Diagonal((1.0, 1.0, 0.42, 1.0))
             @ Matrix.Rotation(math.pi / 2, 4, 'X'))
        _new_obj(coll, f"Xmas Bow {i}",
                 _torus_mesh("Xmas Bow", 0.15, 0.01, m, r2=0.034), lid, mat=ribbon)
        tail = _new_obj(coll, f"Xmas Tail {i}",
                        _box_mesh("Xmas Tail", (0.07, 0.36, 0.012), (0, -0.18, 0)), lid,
                        (side * 0.02, -0.03, top_z + 0.008), ribbon)
        tail.rotation_euler.z = side * 0.42
        _bevel(tail, 0.004, 2)
    knot = _new_obj(coll, "Xmas Knot", _box_mesh("Xmas Knot", (0.11, 0.1, 0.07), (0, 0, top_z + 0.04)), lid, mat=ribbon)
    _bevel(knot, 0.025, 3)

    # the note, turned to face whoever clicked
    k = sum(cube.matrix_world.to_scale()) / 3.0
    start = cube.matrix_world @ Vector((0, 0, 0.6))
    end = cube.matrix_world @ Vector((0, 0, 3.0))
    txt = _new_obj(coll, "Xmas Message", None)
    txt.empty_display_size = 0.01
    txt.rotation_mode = 'QUATERNION'
    txt.rotation_quaternion = Quaternion(view_rot)
    txt.location = start
    txt.scale = (0.001,) * 3
    lines = _wrap(_pick_greeting())
    lh, gap, sig_h = 0.44, 0.2, 0.22
    y = (len(lines) * lh + gap + sig_h) / 2 - lh / 2
    for i, line in enumerate(lines):
        _text(coll, f"Xmas Greeting {i + 1}", line, 0.36, ink, txt, (0, y, 0), 0.03)
        y -= lh
    _text(coll, "Xmas Signature", SIGNATURE, 0.2, ribbon, txt, (0, y + lh / 2 - gap - sig_h / 2, 0), 0.01)

    cube.hide_viewport = True
    cube.hide_render = True

    return {
        "scene": scene.name, "cube": cube.name,
        "root": root.name, "base": base.copy(),
        "front": front.name, "back": back.name, "left": left.name,
        "right": right.name, "top": top.name,
        "gift": gift.name, "lid": lid.name,
        "txt": txt.name, "txt_start": start, "txt_end": end, "txt_k": k,
    }


def _apply(st, t):
    O = bpy.data.objects
    r90 = math.pi / 2

    # anticipation: squash, hop, land
    hop, sxy, sz = 0.0, 1.0, 1.0
    if t < 0.22:
        k = _ease_in_out(_seg(t, 0, 0.22))
        sxy, sz = 1 + 0.08 * k, 1 - 0.16 * k
    elif t < 0.62:
        k = _seg(t, 0.22, 0.62)
        hop = 4 * 0.45 * k * (1 - k)
        e = _ease_out_cubic(min(1, k * 2.5))
        sxy = 1.08 + (0.95 - 1.08) * e + (1 - 0.95) * k
        sz = 0.84 + (1.1 - 0.84) * e + (1 - 1.1) * k
    elif t < 0.8:
        k = _seg(t, 0.62, 0.8)
        w = math.sin(k * math.pi) * (1 - k)
        sxy, sz = 1 + 0.06 * w, 1 - 0.1 * w
    O[st["root"]].matrix_world = (st["base"] @ Matrix.Translation((0, 0, hop))
                                  @ Matrix.Diagonal((sxy, sxy, sz, 1.0)))

    # lid flips open, then the walls fall
    O[st["top"]].rotation_euler.x = -r90 * _ease_out_back(_seg(t, 0.78, 1.1), 1.4)
    for name, axis, sign, t0 in (("front", 0, 1, 1.0), ("right", 1, 1, 1.07),
                                 ("left", 1, -1, 1.14), ("back", 0, -1, 1.21)):
        O[st[name]].rotation_euler[axis] = sign * r90 * _ease_out_bounce(_seg(t, t0, t0 + 0.55))

    # present grows and spins up
    k = _seg(t, 1.45, 2.25)
    g = O[st["gift"]]
    s = max(0.001, _ease_out_back(k, 1.6))
    g.scale = (s, s, s)
    g.rotation_euler.z = -2 * math.pi * (1 - _ease_out_cubic(k))

    # lid pops
    k = _seg(t, 2.3, 2.75)
    lid = O[st["lid"]]
    lid.location.z = 0.6 + 0.95 * _ease_out_back(k, 2.2)
    lid.rotation_euler.x = 0.4 * _ease_out_cubic(k)
    lid.rotation_euler.y = -0.25 * _ease_out_cubic(k)

    # message rises out of the box
    k = _seg(t, 2.5, 3.2)
    txt = O[st["txt"]]
    s = max(0.001, _ease_out_back(k, 1.5) * st["txt_k"])
    txt.scale = (s, s, s)
    txt.location = st["txt_start"].lerp(st["txt_end"], _ease_out_cubic(k))


def _redraw():
    wm = bpy.context.window_manager
    for win in (wm.windows if wm else ()):
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _tick():
    global _anim
    if _anim is None:
        return None
    t = time.monotonic() - _anim["t0"]
    try:
        _apply(_anim, min(t, END_TIME))
    except (KeyError, ReferenceError):
        _anim = None                   # objects vanished (undo, delete...)
        return None
    _redraw()
    if t >= END_TIME:
        _anim = None
        return None
    return 1.0 / FPS


def _start(scene_name, cube_name, view_rot):
    global _anim
    scene = bpy.data.scenes.get(scene_name)
    cube = bpy.data.objects.get(cube_name)
    if scene is None or cube is None or _anim is not None:
        return None
    st = _build(scene, cube, view_rot)
    _apply(st, 0.0)
    st["t0"] = time.monotonic()
    _anim = st
    bpy.app.timers.register(_tick, first_interval=1.0 / FPS)
    return None


def rewrap():
    """Remove the surprise and bring the cube back."""
    global _anim
    _anim = None
    cube_names = set()
    coll = bpy.data.collections.get(COLL_NAME)
    for ob in [o for o in bpy.data.objects if o.get(TAG)]:
        data = ob.data
        bpy.data.objects.remove(ob)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Curve):
                bpy.data.curves.remove(data)
    if coll is not None:
        bpy.data.collections.remove(coll)
    font = bpy.data.fonts.get("Xmas Inter")
    if font is not None and font.users == 0:
        bpy.data.fonts.remove(font)
    for ob in bpy.data.objects:
        if ob.type == 'MESH' and ob.name.startswith("Cube") and ob.hide_viewport:
            ob.hide_viewport = False
            ob.hide_render = False
    _redraw()
    return None


# --------------------------------------------------------------------------
# triple-click detection
# --------------------------------------------------------------------------

def _inside(r, x, y):
    return r.x <= x < r.x + r.width and r.y <= y < r.y + r.height


def _viewport_under_mouse(window, x, y):
    for area in window.screen.areas:
        if area.type != 'VIEW_3D' or not _inside(area, x, y):
            continue
        main = None
        for region in area.regions:
            if region.width <= 1 or not _inside(region, x, y):
                continue
            if region.type == 'WINDOW':
                main = region
            else:
                return None, None      # header, toolbar, sidebar...
        return area, main
    return None, None


def _is_default_cube(ob):
    return (ob is not None and ob.type == 'MESH' and ob.name.startswith("Cube")
            and len(ob.data.vertices) == 8)


def _on_click(context, event):
    global _clicks
    if context.mode != 'OBJECT':
        return
    win = context.window
    x, y = event.mouse_x, event.mouse_y
    area, region = _viewport_under_mouse(win, x, y)
    if region is None or region.data is None:
        return

    now = time.monotonic()
    if _clicks and now - _clicks[-1] < DEDUPE:
        return
    _clicks = [c for c in _clicks if now - c < CLICK_WINDOW] + [now]
    if len(_clicks) < 3:
        return
    _clicks = []

    rv3d = region.data
    coord = (x - region.x, y - region.y)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)
    hit, _loc, _n, _i, ob, _m = context.scene.ray_cast(
        context.evaluated_depsgraph_get(), origin, direction)
    if not hit or ob is None:
        return
    ob = getattr(ob, "original", ob)

    # let the click finish selecting first, then do the magic
    if ob.get(TAG):
        bpy.app.timers.register(rewrap, first_interval=0.05)
    elif _is_default_cube(ob) and _anim is None:
        bpy.app.timers.register(
            functools.partial(_start, context.scene.name, ob.name,
                              tuple(rv3d.view_rotation)),
            first_interval=0.05)


class XMAS_OT_watch_clicks(bpy.types.Operator):
    bl_idname = "xmas.watch_clicks"
    bl_label = "Christmas Cube Watcher"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        self._win = context.window.as_pointer()
        _watched.add(self._win)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if _shutdown:
            _watched.discard(self._win)
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value in {'PRESS', 'DOUBLE_CLICK'}:
            try:
                _on_click(context, event)
            except Exception:
                traceback.print_exc()
        return {'PASS_THROUGH'}       # never get in the way


class XMAS_OT_rewrap(bpy.types.Operator):
    bl_idname = "xmas.rewrap"
    bl_label = "Re-wrap Christmas Cube"
    bl_description = "Remove the Christmas surprise and bring the default cube back"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rewrap()
        return {'FINISHED'}


def _menu(self, context):
    if bpy.data.collections.get(COLL_NAME):
        self.layout.separator()
        self.layout.operator(XMAS_OT_rewrap.bl_idname, icon='LOOP_BACK')


def _ensure_watchers():
    if _shutdown:
        return None
    wm = bpy.context.window_manager
    if wm is None:
        return 1.0
    alive = {w.as_pointer() for w in wm.windows}
    _watched.intersection_update(alive)
    for win in wm.windows:
        if win.as_pointer() in _watched or win.screen is None:
            continue
        try:
            with bpy.context.temp_override(window=win):
                bpy.ops.xmas.watch_clicks('INVOKE_DEFAULT')
        except Exception:
            pass
    return 1.0


@bpy.app.handlers.persistent
def _on_load(*_args):
    global _anim
    _anim = None
    _watched.clear()


classes = (XMAS_OT_watch_clicks, XMAS_OT_rewrap)


def register():
    global _shutdown
    _shutdown = False
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_object.append(_menu)
    bpy.app.handlers.load_post.append(_on_load)
    if not bpy.app.background:
        bpy.app.timers.register(_ensure_watchers, first_interval=0.5, persistent=True)


def unregister():
    global _shutdown, _anim
    _shutdown = True
    _anim = None
    if bpy.app.timers.is_registered(_ensure_watchers):
        bpy.app.timers.unregister(_ensure_watchers)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    bpy.types.VIEW3D_MT_object.remove(_menu)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    _watched.clear()
