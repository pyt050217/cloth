"""Stage 18.2/18.5: render appearance variants (skin/hair) and selected body shapes using fitted stage17 final params."""
import os, sys, json, time
import numpy as np
import common as C
import fit as F
import build_look as BL

ROOT = C.ROOT
OUT = os.path.join(ROOT, 'out', 'appearance')
os.makedirs(OUT, exist_ok=True)

def scene_for_case(cid, rows):
    by = {r['case']: r for r in rows}
    r = by[cid]
    x = np.array(r['staged']['final_x'], dtype=float)
    ph_over, lc = F.vec_to_params(x)
    ph = dict(F.BASE_PH_C); ph.update(ph_over)
    scene_dir, info = BL.build_scene(cid, ph, lc)
    return scene_dir, info, ph, lc

if __name__ == '__main__':
    rows = json.load(open(os.path.join(ROOT, 'out', 'efficiency', 'efficiency_summary.json')))
    which = sys.argv[1] if len(sys.argv) > 1 else 'all'
    # 1) appearance variants on hourglass body (M1_a): skins x hair and hair colors
    if which in ('all', 'variants'):
        scene_dir, info, ph, lc = scene_for_case('M1_a_hourglass', rows) if False else (None, None, None, None)
        # build once (reuse scene dir from primary if exists)
        sd = os.path.join(OUT, 'scenes', 'M1_a_hourglass')
        if not os.path.exists(os.path.join(sd, 'info.json')):
            sd, info, ph, lc = scene_for_case('M1_a_hourglass', rows)
        joblist = os.path.join(OUT, 'variant_jobs.json')
        jobs = []
        # skins
        for sk in ['light', 'warm', 'tan']:
            jobs.append({'tag': f'skin_{sk}', 'skin': sk, 'hair': 'short', 'hc': 'black'})
        # hair styles
        for hn in ['short', 'bob', 'long', 'ponytail']:
            jobs.append({'tag': f'hair_{hn}', 'skin': 'light', 'hair': hn, 'hc': 'black'})
        # hair colors (long hair so visible well)
        for hc in ['black', 'darkbrown', 'brown', 'chestnut']:
            jobs.append({'tag': f'haircolor_{hc}', 'skin': 'light', 'hair': 'long', 'hc': hc})
        for j in jobs:
            out_base = os.path.join(OUT, 'variants', f"{j['tag']}")
            BL.render(sd, out_base, ['front', 'face_front'], skin=j['skin'], hair=j['hair'], hair_color=j['hc'], res=(300, 450), samples=8)
            print('variant rendered', j['tag'], flush=True)

    # 2) body shapes primary renders (8-12 shapes)
    if which in ('all', 'shapes'):
        sel = ['M1_a_hourglass', 'M1_c_pear', 'M1_d_inverted', 'M2_h152', 'M2_h168', 'M3_short_torso_long_legs',
               'M4_wide_shoulder_wide_hip', 'M5_bust_plus6', 'M5_hip_plus6', 'M6_deep', 'M7_apple', 'M7_hourglass']
        for cid in sel:
            sd = os.path.join(OUT, 'scenes', cid)
            if not os.path.exists(os.path.join(sd, 'info.json')):
                sd, info, ph, lc = scene_for_case(cid, rows)
            out_base = os.path.join(OUT, 'shapes', cid)
            if os.path.exists(out_base + '_front.png'):
                continue
            BL.render(sd, out_base, ['front', 'side', 'back', 'quarter', 'face_front'], skin='light', hair='short', hair_color='black', res=(300, 450), samples=8)
            print('shape rendered', cid, flush=True)
