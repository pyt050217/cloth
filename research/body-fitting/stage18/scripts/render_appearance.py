"""Stage 18.2: Blender EEVEE render for complete female appearance scene.

Usage: blender -b -P scripts/render_appearance.py -- <job.json>
job: {scene_dir, out, views:[...], res:[w,h], skin_tex, skin_tint:[r,g,b], head_tex, head_nrm, hair_tex, hair_tint:[r,g,b],
      tee_tex (or null), tee_color, pants_tex (or null), pants_color, eye_tex, brow_tex, lash_tex, hair_obj (default hair.obj), head_hair_obj}
Renders studio-lit grey backdrop floor, SAME orthographic/persp cameras for all bodies.
"""
import bpy, os, sys, math, json

def import_obj(path, name, mat, smooth=True):
    if not path or not os.path.exists(path):
        return None
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=path, forward_axis='Y', up_axis='Z', use_split_objects=False, use_split_groups=False)
    new = [o for o in bpy.data.objects if o not in before]
    if not new:
        return None
    ob = new[0]; ob.name = name
    if smooth:
        for p in ob.data.polygons: p.use_smooth = True
    ob.data.materials.clear(); ob.data.materials.append(mat)
    return ob

def mat_tex(name, tex_path, roughness=0.5, spec=0.35, alpha=False, two_sided=True, tint=None,
            normal_path=None, fallback=(0.8, 0.7, 0.6, 1.0), uv_scale=None):
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = roughness
    if 'Specular IOR Level' in bsdf.inputs:
        bsdf.inputs['Specular IOR Level'].default_value = spec
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    if tex_path and os.path.exists(tex_path):
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(tex_path)
        t.image.colorspace_settings.name = 'sRGB'
        if tint is not None and tuple(tint) != (1.0, 1.0, 1.0):
            mix = nt.nodes.new('ShaderNodeMixRGB'); mix.blend_type = 'MULTIPLY'; mix.inputs['Fac'].default_value = 1.0
            mix.inputs['Color2'].default_value = (*tint, 1.0)
            nt.links.new(t.outputs['Color'], mix.inputs['Color1'])
            nt.links.new(mix.outputs['Color'], bsdf.inputs['Base Color'])
        else:
            nt.links.new(t.outputs['Color'], bsdf.inputs['Base Color'])
        if alpha:
            nt.links.new(t.outputs['Alpha'], bsdf.inputs['Alpha'])
            mat.blend_method = 'HASHED'
    else:
        bsdf.inputs['Base Color'].default_value = fallback
    if normal_path and os.path.exists(normal_path):
        bt = nt.nodes.new('ShaderNodeTexImage'); bt.image = bpy.data.images.load(normal_path)
        bt.image.colorspace_settings.name = 'Non-Color'
        nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = 0.55
        nt.links.new(bt.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    mat.use_backface_culling = not two_sided
    return mat

def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    job = json.load(open(argv[0]))
    scene_dir = job['scene_dir']; out_base = job['out']
    views = job.get('views', ['front', 'side', 'back', 'quarter'])
    rx, ry = job.get('res', [480, 720])
    bpy.ops.wm.read_factory_settings(use_empty=True)

    skin_tex = job.get('skin_tex')
    skin_tint = job.get('skin_tint', [1.0, 1.0, 1.0])
    body_mat = mat_tex('body_skin', skin_tex, roughness=0.46, spec=0.35, two_sided=False, tint=skin_tint,
                       fallback=(0.76, 0.62, 0.54, 1.0))
    head_tex = job.get('head_tex'); head_nrm = job.get('head_nrm')
    head_mat = mat_tex('head_skin', head_tex, roughness=0.48, spec=0.35, two_sided=False,
                       normal_path=head_nrm if head_nrm != '-' else None, fallback=(0.76, 0.62, 0.54, 1.0))
    hair_tex = job.get('hair_tex')
    hair_mat = mat_tex('head_hair', hair_tex or head_tex, roughness=0.55, spec=0.2, alpha=True, two_sided=True,
                       fallback=(0.12, 0.1, 0.09, 1.0))
    # MPFB hair (separate mesh, own diffuse with alpha)
    mpfb_hair_tex = job.get('mpfb_hair_tex')
    hair_tint = job.get('hair_tint', [1.0, 1.0, 1.0])
    hair_overlay_mat = mat_tex('mpfb_hair', mpfb_hair_tex, roughness=0.55, spec=0.2, alpha=True, two_sided=True, tint=hair_tint)
    # MPFB eyes
    eye_mat = mat_tex('eyes', job.get('eye_tex'), roughness=0.2, spec=0.5, two_sided=False, fallback=(0.35, 0.25, 0.2, 1))
    brow_mat = mat_tex('brows', job.get('brow_tex'), roughness=0.8, spec=0.2, alpha=True, two_sided=True)
    lash_mat = mat_tex('lashes', job.get('lash_tex'), roughness=0.8, spec=0.2, alpha=True, two_sided=True)
    tee_mat = mat_tex('tee', job.get('tee_tex'), roughness=0.86, spec=0.22, two_sided=True,
                      tint=job.get('tee_tint', [1.0, 1.0, 1.0]), fallback=tuple(job.get('tee_color', [0.92, 0.92, 0.91])) + (1.0,))
    pants_mat = mat_tex('pants', job.get('pants_tex'), roughness=0.84, spec=0.28, two_sided=True,
                        tint=job.get('pants_tint', [1.0, 1.0, 1.0]), fallback=tuple(job.get('pants_color', [0.13, 0.2, 0.36])) + (1.0,))
    shoes_mat = mat_tex('shoes', None, roughness=0.6, spec=0.2, two_sided=True, fallback=tuple(job.get('shoes_color', [0.88, 0.88, 0.86])) + (1.0,))

    body_file = 'body_uncut.obj' if not job.get('use_rocketbox_head', True) else 'body_full.obj'
    import_obj(os.path.join(scene_dir, body_file), 'Body', body_mat)
    if job.get('use_rocketbox_head', True):
        import_obj(os.path.join(scene_dir, 'head_skin.obj'), 'HeadSkin', head_mat)
        if job.get('rocketbox_hair', False):
            import_obj(os.path.join(scene_dir, 'head_hair.obj'), 'HeadHair', hair_mat)
    # always hide rocketbox hair by default; MPFB hair overlay chosen by mpfb_hair_obj
    if job.get('mpfb_hair_obj'):
        import_obj(os.path.join(scene_dir, job['mpfb_hair_obj']), 'HairOverlay', hair_overlay_mat)
    print('[DBG objects]', [o.name for o in bpy.data.objects if o.type=='MESH'], flush=True)
    if job.get('eyes', False):
        import_obj(os.path.join(scene_dir, 'eyes.obj'), 'Eyes', eye_mat)
        import_obj(os.path.join(scene_dir, 'brows.obj'), 'Brows', brow_mat)
        import_obj(os.path.join(scene_dir, 'lashes.obj'), 'Lashes', lash_mat)
    if job.get('cloth_obj'):
        cpath = job['cloth_obj']
        # single full clothing mesh with its own texture when suit
        suit_mat = mat_tex('suit', job.get('suit_tex'), roughness=0.86, spec=0.22, two_sided=True, tint=job.get('suit_tint', [1,1,1]))
        import_obj(os.path.join(scene_dir, cpath), 'ClothMain', suit_mat)
    if job.get('tee_obj', 'tee.obj'):
        import_obj(os.path.join(scene_dir, job.get('tee_obj', 'tee.obj')), 'Tee', tee_mat)
    if job.get('pants_obj', 'pants.obj'):
        import_obj(os.path.join(scene_dir, job.get('pants_obj', 'pants.obj')), 'Pants', pants_mat)
    if job.get('shoes_obj'):
        import_obj(os.path.join(scene_dir, job['shoes_obj']), 'Shoes', shoes_mat)

    s = bpy.context.scene
    s.render.engine = 'BLENDER_EEVEE_NEXT'
    try: s.eevee.taa_render_samples = job.get('samples', 24)
    except Exception: pass
    s.view_settings.view_transform = 'AgX'
    s.view_settings.look = 'AgX - Punchy'
    w = bpy.data.worlds.new('W'); w.use_nodes = True; s.world = w
    w.node_tree.nodes['Background'].inputs[0].default_value = (0.86, 0.87, 0.90, 1)
    w.node_tree.nodes['Background'].inputs[1].default_value = 0.85
    bpy.ops.mesh.primitive_plane_add(size=16, location=(0, 0, 0))
    floor = bpy.context.active_object; floor.name = 'Floor'
    fm = bpy.data.materials.new('FloorMat'); fm.use_nodes = True
    fm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.62, 0.63, 0.66, 1)
    fm.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 0.92
    floor.data.materials.append(fm)

    def area(n, loc, rot, e, size, c):
        o = bpy.data.objects.new(n, bpy.data.lights.new(n, 'AREA'))
        s.collection.objects.link(o)
        o.location = loc; o.rotation_euler = rot; o.data.energy = e; o.data.size = size; o.data.color = c
    area('key', (2.2, -2.8, 2.8), (1.02, 0, 0.65), 560, 2.8, (1.0, 0.97, 0.93))
    area('fill', (-2.4, -1.9, 1.8), (1.28, 0, -0.90), 210, 3.2, (0.93, 0.96, 1.0))
    area('rim', (0.4, 2.9, 2.6), (1.95, 0, 3.0), 300, 2.4, (1.0, 0.99, 0.98))

    cam = bpy.data.objects.new('C', bpy.data.cameras.new('C'))
    s.collection.objects.link(cam); s.camera = cam
    info = json.load(open(os.path.join(scene_dir, 'info.json')))
    H = info['height']
    cz = H * 0.52
    dist = 2.35 * H
    # head positions: face camera target at ~H-0.115
    head_z = H - 0.115
    CAM = {
        'front': ((0, -dist, cz), (math.pi / 2, 0, 0), 74, 480, 720),
        'side': ((dist, 0, cz), (math.pi / 2, 0, math.pi / 2), 74, 480, 720),
        'back': ((0, dist, cz), (math.pi / 2, 0, math.pi), 74, 480, 720),
        'quarter': ((dist * 0.72, -dist * 0.72, cz), (math.pi / 2, 0, math.pi / 4), 74, 480, 720),
        'face_front': ((0, -0.80, head_z), (math.pi / 2, 0, 0), 85, 480, 560),
        'face_side': ((0.80, 0, head_z), (math.pi / 2, 0, math.pi / 2), 85, 480, 560),
        'face_quarter': ((0.57, -0.57, head_z), (math.pi / 2, 0, math.pi / 4), 85, 480, 560),
        'face_back': ((0, 0.86, head_z + 0.02), (math.pi / 2, 0, math.pi), 85, 480, 560),
        'neck': ((0, -0.70, head_z - 0.19), (math.pi / 2, 0, 0), 110, 480, 420),
        'torso': ((0, -1.35, H * 0.70), (math.pi / 2, 0, 0), 85, 480, 480),
        'hips': ((0, -1.35, H * 0.55), (math.pi / 2, 0, 0), 85, 480, 480),
    }
    os.makedirs(os.path.dirname(out_base) or '.', exist_ok=True)
    for v in views:
        loc, rot, lens, dx, dy = CAM[v]
        cam.location = loc; cam.rotation_euler = rot; cam.data.lens = lens
        s.render.resolution_x = rx; s.render.resolution_y = ry
        s.render.filepath = f'{out_base}_{v}.png'
        bpy.ops.render.render(write_still=True)
        print('[ra] rendered', v, flush=True)
    print('DONE')

if __name__ == '__main__':
    main()
