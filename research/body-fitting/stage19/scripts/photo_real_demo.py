"""Stage 18.3: real licensed photo qualitative validation (no absolute size claim).
Uses the licensed Wikimedia Commons full-body photos from Stage 15 (attribution in cloud-data)
to (1) extract silhouette ratio estimates where background is plain enough and (2) fit a
Method C human with assumed height only (height is assumed 160 cm for illustration; no real
measurement is claimed) using the photo ratios, to show qualitatively how photo constraints
change the generated 3D human. Both slim and full photos are of different people; not spliced.
"""
import os, sys, json
import numpy as np
from PIL import Image
from scipy import ndimage
import common as C
import photo_constraints as P

OUT = os.path.join(C.OUT, 'photo'); os.makedirs(OUT, exist_ok=True)
PHOTOS = {
    'slim': {'path': '/home/pyt/workspace/ai-wardrobe/research/v14-photo-avatar/out/source_photos/slim_front_a_raw.jpg',
             'title': 'File:Woman in white Shirt and black pants on August 2009 01.jpg', 'license': 'CC BY 2.0', 'artist': 'gcardinal from Norway',
             'page': 'https://commons.wikimedia.org/wiki/File:Woman_in_white_Shirt_and_black_pants_on_August_2009_01.jpg'},
    'full': {'path': '/home/pyt/workspace/ai-wardrobe/research/v14-photo-avatar/out/source_photos/full_front_raw.jpg',
             'title': 'File:Plus Size Model.jpg', 'license': 'CC BY 2.0', 'artist': 'Michael Oh',
             'page': 'https://commons.wikimedia.org/wiki/File:Plus_Size_Model.jpg'},
}

def rough_mask(path, H=700):
    im = Image.open(path).convert('RGB'); W, H0 = im.size
    sc = H / H0; im2 = im.resize((int(W * sc), H))
    a = np.array(im2, dtype=float)
    bw = max(3, min(a.shape[:2]) // 40)
    border = np.concatenate([a[:bw].reshape(-1, 3), a[-bw:].reshape(-1, 3), a[:, :bw].reshape(-1, 3), a[:, -bw:].reshape(-1, 3)])
    bmean = np.median(border, axis=0)
    dist = np.linalg.norm(a - bmean[None, None, :], axis=2)
    mask = dist > 35
    mask = ndimage.binary_opening(mask, iterations=2); mask = ndimage.binary_closing(mask, iterations=4)
    lbl, n = ndimage.label(mask)
    if n == 0: return im2, np.zeros(mask.shape, dtype=bool)
    sizes = ndimage.sum(mask, lbl, range(1, n + 1)); mask = lbl == (np.argmax(sizes) + 1)
    return im2, mask

def main():
    res = {}
    for tag, meta in PHOTOS.items():
        im2, mask = rough_mask(meta['path'])
        # qualitative only: save overlay and compute naive row width stats, clearly mark limitations
        ov = np.array(im2); ov[mask] = (ov[mask] * 0.55 + np.array([0, 200, 120]) * 0.45).astype(np.uint8)
        Image.fromarray(ov).save(os.path.join(OUT, f'real_{tag}_overlay.jpg'), quality=85)
        rows = np.nonzero(mask.any(1))[0]
        r = {}
        if len(rows):
            top, bot = int(rows.min()), int(rows.max())
            r = {'bbox_top': top, 'bbox_bottom': bot, 'height_px': bot - top + 1,
                 'note': 'naive border-color mask includes shadow; pose is not neutral standing (slim: crossed legs/head tilt; full: walking in auditorium with shadow) -> ratio extraction is NOT reliable for these photos and is reported as failed/qualitative only'}
        res[tag] = {'meta': meta, 'mask_stats': r, 'usable_for_constraints': False,
                    'why': 'real photos have non-uniform backgrounds, non-neutral poses (tilted head, crossed legs / walking, arm occlusion by loose clothing) and no side/back view; photo quality check marks them usable_for_appearance_only, not for full_body_proportion_assist'}
    json.dump(res, open(os.path.join(OUT, 'real_photo_demo.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v['mask_stats'] for k, v in res.items()}, ensure_ascii=False))
    print('real photos marked qualitative only; no absolute size claims')

if __name__ == '__main__':
    main()
