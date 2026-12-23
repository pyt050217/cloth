"""Stage 18.2: head option renders: Rocketbox female heads rb01/rb08/rb13/rb17 on the same female Anny body
with neutral base clothing and no MPFB hair overlay (Rocketbox own hair card included).
Also checks neck/skin consistency and head-body proportions. No scaling of body."""
import os, sys, json
import common as C
import build_look as BL

ROOT = C.ROOT
RB_DIR = '/mnt/e/ai-wardrobe-work/rocketbox'
TAGS = {'rb01': 'f001', 'rb08': 'f008', 'rb13': 'f013', 'rb17': 'f017'}
# note: rb13 folder contains f013 and f019 textures; prep_rb_head used head.obj generated from one FBX. Check which textures match.
# From meta tag: rb13 tag f019; rb17 tag f006; rb08 f008; rb01 f001. Use meta tag to select.
import glob
def tag_for(rb):
    m = json.load(open(f'/mnt/e/ai-wardrobe-work/research/v7-head/scenes/head_rb_{rb}/head_meta.json'))
    return m['tag']

def main():
    ph = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5, cupsize=0.5, firmness=0.5, african=0.0, asian=1.0, caucasian=0.0)
    out = {}
    for rb in ['rb01', 'rb08', 'rb13', 'rb17']:
        sd = os.path.join(ROOT, 'out', 'appearance', 'scenes', 'head_' + rb)
        if not os.path.exists(os.path.join(sd, 'info.json')):
            sd, info = BL.build_scene('head_' + rb, ph, {}, rb)
        else:
            info = json.load(open(os.path.join(sd, 'info.json')))
        tag = tag_for(rb)
        base = os.path.join(RB_DIR, rb)
        head_tex = f'{base}/{tag}_head_color.tga'; head_nrm = f'{base}/{tag}_head_normal.tga'; hair_tex = f'{base}/{tag}_opacity_color.tga'
        for f in (head_tex, head_nrm, hair_tex):
            if not os.path.exists(f):
                # fallbacks: rb13 has f019/f013; rb17 f006/f017
                alt = {'rb13': ['f019', 'f013'], 'rb17': ['f006', 'f017']}.get(rb, [])
                found = None
                for a in alt:
                    cand = f'{base}/{a}_{f.split("_", 1)[1]}'
                    if os.path.exists(cand): found = cand; break
                if found: 
                    if 'head_color' in f: head_tex = found
                    elif 'normal' in f: head_nrm = found
                    else: hair_tex = found
        extra = {'head_tex': head_tex, 'head_nrm': head_nrm, 'hair_tex': hair_tex, 'rocketbox_hair': True, 'mpfb_hair_obj': None}
        outbase = os.path.join(ROOT, 'out', 'appearance', 'head_options', rb)
        BL.render(sd, outbase, ['front', 'side', 'back', 'face_front', 'face_side', 'neck'], skin='light', hair='short', hair_color='black', res=(300, 450), samples=8, extra=extra)
        out[rb] = {'scene': sd, 'info': info, 'textures': {'head_tex': head_tex, 'head_nrm': head_nrm, 'hair_tex': hair_tex}, 'tag': tag}
        print('head render', rb, tag, head_tex, flush=True)
    json.dump(out, open(os.path.join(ROOT, 'out', 'appearance', 'head_options.json'), 'w'), indent=1)

if __name__ == '__main__':
    main()
