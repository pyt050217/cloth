"""Build final appearance scene for one body shape + render variants (skin/hair)."""
import os, sys, json, subprocess, time
import numpy as np
import common as C
import build_appearance as BA

ROOT = C.ROOT
MPFB = '/home/pyt/work/avatar-param/mpfb_userdata_root/data'
CLOTH = '/home/pyt/workspace/ai-wardrobe/assets/clothing'
RB = '/mnt/e/ai-wardrobe-work/rocketbox'
BLENDER = '/home/pyt/work/avatar-param/blender-4.5.9-linux-x64/blender'

SKINS = {
    'light': {'tex': MPFB + '/skins/young_asian_female/young_lightskinned_female_diffuse3.png', 'tint': [1.0, 1.0, 1.0], 'label': '自然偏白（MPFB young_asian_female）'},
    'warm': {'tex': '/mnt/e/ai-wardrobe-work/skins01/skins/toigo_light_skin_with_natural_makeup/young_lightskinned_female_diffuse4.png', 'tint': [0.96, 0.92, 0.88], 'label': '暖肤色（toigo natural makeup）'},
    'tan': {'tex': MPFB + '/skins/young_african_female/young_darkskinned_female_diffuse.png', 'tint': [1.0, 1.0, 1.0], 'label': '深肤色（MPFB young_african_female，仅作可调范围）'},
}
HAIRS = {
    'short': {'obj': 'hair_short02.obj', 'tex': MPFB + '/hair/short02/short02_diffuse.png', 'label': '短发'},
    'bob': {'obj': 'hair_bob02.obj', 'tex': MPFB + '/hair/bob02/bob02_diffuse.png', 'label': '中短发'},
    'long': {'obj': 'hair_long01.obj', 'tex': MPFB + '/hair/long01/long01_diffuse.png', 'label': '长发'},
    'ponytail': {'obj': 'hair_ponytail01.obj', 'tex': MPFB + '/hair/ponytail01/ponytail01_diffuse.png', 'label': '马尾'},
}
HAIR_COLORS = {
    'black': [0.16, 0.14, 0.13], 'darkbrown': [0.34, 0.24, 0.17], 'brown': [0.50, 0.36, 0.24], 'chestnut': [0.42, 0.25, 0.16],
}

def offset_along_normals(pos, faces, offset):
    n = np.zeros_like(pos, dtype=np.float64)
    tri = []
    for cs in faces:
        ids = [c[0] for c in cs]
        for i in range(1, len(ids) - 1):
            tri.append([ids[0], ids[i], ids[i + 1]])
    tri = np.array(tri, dtype=np.int64)
    v0 = pos[tri[:, 0]]; v1 = pos[tri[:, 1]]; v2 = pos[tri[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    for k in range(3):
        np.add.at(n, tri[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-9)
    # ensure outward from body axis (x=0, y ~ centroid of body)
    c = np.array([0.0, float(pos[:, 1].mean()), 0.0])
    out = pos + n * offset
    # check orientation: majority should point away from centroid
    if np.sum(np.einsum('ij,ij->i', n, pos - c)) < 0:
        out = pos - n * offset
    return out

def build_scene(tag, ph, lc, rb_id='rb01'):
    scene_dir = os.path.join(ROOT, 'out', 'appearance', 'scenes', tag)
    info, bfull = BA.build_body_obj(scene_dir, ph, lc, rb_id)
    for nm, rel, off in [('tee', 'shirts01/clothes/joepal_crude_t-shirt_female/joepal_crude_t-shirt_female.mhclo', 0.010),
                         ('pants', 'pants01/clothes/toigo_wool_pants/toigo_wool_pants.mhclo', 0.004)]:
        pos, vts, fs = BA.fit_cloth_mhclo(os.path.join(CLOTH, rel), bfull)
        if off:
            pos = offset_along_normals(pos, fs, off)
        BA.write_fitted_mesh(os.path.join(scene_dir, nm + '.obj'), pos, vts, fs)
    for hn, h in HAIRS.items():
        pos, vts, fs = BA.fit_hair_mhclo(hn + '01' if hn != 'short' else 'short02', bfull)
        BA.write_fitted_mesh(os.path.join(scene_dir, h['obj']), pos, vts, fs)
    return scene_dir, info

def render(scene_dir, out_base, views, skin='light', hair='short', hair_color='black', res=(360, 540), samples=10, extra=None):
    job = {
        'scene_dir': scene_dir, 'out': out_base, 'views': views, 'res': list(res), 'samples': samples,
        'skin_tex': SKINS[skin]['tex'], 'skin_tint': SKINS[skin]['tint'],
        'head_tex': RB + '/rb01/f001_head_color.tga', 'head_nrm': RB + '/rb01/f001_head_normal.tga',
        'hair_tex': RB + '/rb01/f001_opacity_color.tga', 'rocketbox_hair': False,
        'use_rocketbox_head': True, 'eyes': False,
        'mpfb_hair_obj': HAIRS[hair]['obj'], 'mpfb_hair_tex': HAIRS[hair]['tex'], 'hair_tint': HAIR_COLORS[hair_color],
        'tee_obj': 'tee.obj', 'tee_tex': None, 'tee_color': [0.93, 0.93, 0.92], 'tee_tint': None,
        'pants_obj': 'pants.obj', 'pants_tex': None, 'pants_color': [0.14, 0.20, 0.36], 'pants_tint': None,
    }
    if extra: job.update(extra)
    os.makedirs(os.path.dirname(out_base), exist_ok=True)
    jf = out_base + '_job.json'; json.dump(job, open(jf, 'w'))
    subprocess.run([BLENDER, '-b', '-P', os.path.join(ROOT, 'scripts', 'render_appearance.py'), '--', jf], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return job

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'test'
    if mode == 'test':
        ph = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5, cupsize=0.5, firmness=0.5, african=0.0, asian=1.0, caucasian=0.0)
        scene_dir, info = build_scene('test', ph, {})
        print('built', scene_dir, info['height'])
        render(scene_dir, os.path.join(ROOT, 'out', 'appearance', 'test', 't_short_light'), ['front', 'side', 'back', 'face_front'], skin='light', hair='short', hair_color='darkbrown')
        print('done')
