"""Head/body connection and skin consistency checks for Rocketbox heads applied to the female Anny body.
Measures: neck radius match, head-top/height proportion, loop vs body cut circumference, color difference
between head texture and body skin texture at neck region (sampled patches)."""
import os, json
import numpy as np
from PIL import Image
import common as C

ROOT = C.ROOT
OUT = os.path.join(C.OUT, 'appearance'); os.makedirs(OUT, exist_ok=True)

def load_obj_v(p):
    return np.array([[float(x) for x in l.split()[1:4]] for l in open(p) if l.startswith('v ')])

def main():
    res = {}
    for rb in ['rb01', 'rb08', 'rb13', 'rb17']:
        sd = os.path.join(ROOT, 'out', 'appearance', 'scenes', 'head_' + rb)
        info = json.load(open(os.path.join(sd, 'info.json')))
        body = load_obj_v(os.path.join(sd, 'body_full.obj'))
        head = load_obj_v(os.path.join(sd, 'head_skin.obj'))
        # body top (cut plane) circumference from body vertices near cut_z
        cz = info['cut_z']
        sel = body[np.abs(body[:, 2] - cz) < 0.015]
        body_x = float(sel[:, 0].max() - sel[:, 0].min()); body_y = float(sel[:, 1].max() - sel[:, 1].min())
        # head neck loop: vertices near stub_z (head_skin bottom ring)
        sz = info['stub_z']
        hsl = head[np.abs(head[:, 2] - sz) < 0.02]
        head_x = float(hsl[:, 0].max() - hsl[:, 0].min()) if len(hsl) else None
        head_y = float(hsl[:, 1].max() - hsl[:, 1].min()) if len(hsl) else None
        # head top height
        top = float(head[:, 2].max()); H = float(info['height'])
        # head height proxy: top - neck loop center z
        neck_z = float(info['cut_z'])
        head_height = top - neck_z
        res[rb] = {
            'rb_id': rb, 'body_height_m': round(H, 3), 'head_top_m': round(top, 3),
            'head_top_minus_body_height_mm': round((top - H) * 1000, 2),
            'cut_z_m': round(cz, 4), 'stub_z_m': round(sz, 4),
            'body_neck_ring_width_cm': round(body_x * 100, 2), 'body_neck_ring_depth_cm': round(body_y * 100, 2),
            'head_stub_width_cm': None if head_x is None else round(head_x * 100, 2),
            'head_stub_depth_cm': None if head_y is None else round(head_y * 100, 2),
            'head_height_m': round(head_height, 3),
            'head_to_height_ratio': round(head_height / H, 4),
            'head_to_body_height_percent': round(head_height / H * 100, 1),
            'head_bbox_cm': [round(float(x) * 100, 2) for x in list(head.min(0)) + list(head.max(0))],
            'body_scaled': False,
            'note': 'Head translated only (no scaling); stub extends 6 cm below cut plane and is inflated 1.04x inside collar. Head-to-height ratio varies by Rocketbox head source (all ~23-24% incl. neck stub/cut at H-0.286m).'
        }
        # texture color: neck patch of head color texture vs body skin texture face/neck patch
        tag = info['rb_id']
        hc = f'/mnt/e/ai-wardrobe-work/rocketbox/{rb}/' + (json.load(open(f'/mnt/e/ai-wardrobe-work/research/v7-head/scenes/head_rb_{rb}/head_meta.json'))['tag']) + '_head_color.tga'
        try:
            im = Image.open(hc).convert('RGB'); a = np.array(im)
            # neck area in Rocketbox texture is lower center-ish; sample central band
            h, w = a.shape[:2]
            patch = a[int(h * 0.72):int(h * 0.80), int(w * 0.42):int(w * 0.58)].reshape(-1, 3).mean(0)
            res[rb]['head_tex_neck_patch_rgb'] = [round(float(x), 1) for x in patch]
        except Exception as e:
            res[rb]['head_tex_neck_patch_rgb'] = None
    # body skin texture patch statistics (three available skins)
    skins = {'light': '/home/pyt/work/avatar-param/mpfb_userdata_root/data/skins/young_asian_female/young_lightskinned_female_diffuse3.png',
             'warm': '/mnt/e/ai-wardrobe-work/skins01/skins/toigo_light_skin_with_natural_makeup/young_lightskinned_female_diffuse4.png',
             'tan': '/home/pyt/work/avatar-param/mpfb_userdata_root/data/skins/young_african_female/young_darkskinned_female_diffuse.png'}
    sp = {}
    for k, p in skins.items():
        a = np.array(Image.open(p).convert('RGB')); h, w = a.shape[:2]
        # torso/neck region patch (central)
        patch = a[int(h * 0.22):int(h * 0.32), int(w * 0.42):int(w * 0.58)].reshape(-1, 3).mean(0)
        sp[k] = [round(float(x), 1) for x in patch]
    # color match evaluation: pick best skin for each head by L2 on neck patch vs head patch (very rough, texture layouts differ)
    for rb, v in res.items():
        if v.get('head_tex_neck_patch_rgb'):
            hp = np.array(v['head_tex_neck_patch_rgb'])
            dists = {k: round(float(np.linalg.norm(np.array(p) - hp)), 1) for k, p in sp.items()}
            v['skin_texture_l2_to_head_patch'] = dists
            v['closest_skin_by_texture_average'] = min(dists, key=dists.get)
    json.dump({'heads': res, 'skin_patches_rgb': sp,
               'note': 'Texture patch comparison is rough; actual rendered neck seam assessed visually (s4_head_options). Body region rendered with skin texture; Rocketbox head uses own head color texture; color consistency depends on selected skin (warm tint darker than rb01 light blonde).'},
              open(os.path.join(OUT, 'head_skin_check.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:2500])

if __name__ == '__main__':
    main()
