"""Stage 18.3: photo quality check prototype (no heavy model; PIL/numpy/scipy only).

Metrics: resolution, brightness, contrast, sharpness (Laplacian variance), colorfulness,
border uniformity (plain background), central foreground subject extent (single-person heuristic),
face-skin-like region visibility (simple YCbCr color mask, NOT face recognition),
presence of multiple disconnected person-sized components (single-person heuristic),
estimated occupancy. All thresholds are transparent heuristics; outputs warnings not hard rejects
unless no image/person. Returns fields matching 17.10 interface.
"""
import os, sys, json
import numpy as np
from PIL import Image, ImageFilter, ImageStat
from scipy import ndimage

OUT = os.path.join(os.environ.get('STAGE18_OUT', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'out')), 'photo')
os.makedirs(OUT, exist_ok=True)

def laplacian_variance(gray):
    g = gray.astype(np.float64)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())

def skin_mask(rgb):
    r, g, b = rgb[..., 0].astype(np.float64), rgb[..., 1].astype(np.float64), rgb[..., 2].astype(np.float64)
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return (y > 60) & (cb > 77) & (cb < 127) & (cr > 133) & (cr < 173) & (r > g) & (g > b * 0.7)

def analyze(path, max_side=512):
    im = Image.open(path).convert('RGB')
    W, H = im.size
    sc = max_side / max(W, H)
    small = im.resize((max(1, int(W * sc)), max(1, int(H * sc))), Image.BILINEAR) if sc < 1 else im
    a = np.asarray(small, dtype=np.float64)
    gray = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    lapv = laplacian_variance(gray)
    # border stats
    bw = max(2, min(a.shape[0], a.shape[1]) // 30)
    border = np.concatenate([a[:bw].reshape(-1, 3), a[-bw:].reshape(-1, 3), a[:, :bw].reshape(-1, 3), a[:, -bw:].reshape(-1, 3)])
    bstd = float(border.std(axis=0).mean()); bmean = border.mean(axis=0)
    # foreground mask via difference from border mean (rough) OR saturation/darkness below border
    dist = np.linalg.norm(a - bmean[None, None, :], axis=2)
    fg = dist > 35
    fg = ndimage.binary_opening(fg, iterations=2)
    fg = ndimage.binary_closing(fg, iterations=3)
    lbl, n = ndimage.label(fg)
    sizes = ndimage.sum(fg, lbl, range(1, n + 1)) if n else np.array([])
    main_frac = float(sizes.max() / fg.size) if len(sizes) else 0.0
    big_comps = int((sizes > 0.03 * fg.size).sum()) if len(sizes) else 0
    ys, xs = np.nonzero(fg)
    if len(ys):
        top_frac = float(ys.min() / fg.shape[0]); bot_frac = float(ys.max() / fg.shape[0])
        left_frac = float(xs.min() / fg.shape[1]); right_frac = float(xs.max() / fg.shape[1])
        aspect_fg = float((ys.max() - ys.min() + 1) / max(1, xs.max() - xs.min() + 1))
    else:
        top_frac = bot_frac = left_frac = right_frac = 0.0; aspect_fg = 0.0
    full_body = bool(len(ys) and top_frac < 0.08 and bot_frac > 0.90)
    sk = skin_mask(a)
    skin_frac = float(sk.mean())
    # skin visibility in upper central region (face proxy)
    h, w = sk.shape
    upper_center = sk[: int(h * 0.45), int(w * 0.25): int(w * 0.75)]
    face_skin_frac = float(upper_center.mean())
    # colorfulness (Hasler-Susstrunk)
    rg = a[..., 0] - a[..., 1]; yb = 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    colorfulness = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    # blur metric: edge density
    gx = np.abs(np.diff(gray, axis=1)).mean(); gy = np.abs(np.diff(gray, axis=0)).mean()
    edge_strength = float(gx + gy)
    checks = {
        'is_single_person_heuristic': {'value': big_comps, 'ok': big_comps <= 1, 'note': 'foreground component count heuristic; fails for complex/cluttered backgrounds'},
        'full_body_in_frame': {'value': full_body, 'top_frac': round(top_frac, 3), 'bottom_frac': round(bot_frac, 3), 'ok': full_body, 'note': 'requires foreground reaching near top and bottom; full-body check unreliable for sitting/cropped/close-up photos'},
        'occlusion': {'value': 'not_detected', 'ok': True, 'note': 'no occlusion detector in this light prototype; must be confirmed by user'},
        'camera_angle': {'value': 'not_detected', 'ok': True, 'note': 'requires manual/user confirmation or pose estimation model (not installed)'},
        'pose': {'value': 'not_detected', 'ok': True, 'note': 'standing/arms/legs check requires pose model; manual confirmation only'},
        'clothing_looseness': {'value': 'not_detected', 'ok': True, 'note': 'requires segmentation/pose; warn user to wear fitted clothing; not measured'},
        'sharpness': {'value': round(lapv, 1), 'ok': lapv >= 40, 'note': 'Laplacian variance on <=512px image; threshold heuristic'},
        'face_visible_heuristic': {'value': round(face_skin_frac, 4), 'ok': face_skin_frac >= 0.01, 'note': 'YCbCr skin-color area in upper center, NOT face detection/recognition'},
        'perspective_distortion': {'value': 'not_detected', 'ok': True, 'note': 'no lens/pose model; user should use eye-level camera, full body, minimal tilt'},
        'resolution': {'value': [W, H], 'ok': min(W, H) >= 400, 'note': 'min side >= 400 px heuristic'},
        'brightness': {'value': round(float(gray.mean()), 1), 'ok': 40 <= float(gray.mean()) <= 235},
        'border_uniformity_std': {'value': round(bstd, 1), 'ok': bstd < 45, 'note': 'plain background likely if low'},
        'colorfulness': {'value': round(colorfulness, 1)},
        'main_foreground_fraction': round(main_frac, 4),
        'foreground_height_width_aspect': round(aspect_fg, 2),
        'skin_fraction': round(skin_frac, 4),
        'edge_strength': round(edge_strength, 2),
    }
    warnings = []
    if not full_body: warnings.append('未检测到完整全身（可能裁切/近景/坐姿）；仅可用于外观参考，不可用于全身比例约束')
    if big_comps > 1: warnings.append('检测到多个前景连通区域（可能是多人或杂乱背景）；需用户确认单人')
    if lapv < 40: warnings.append('清晰度偏低')
    if not (40 <= float(gray.mean()) <= 235): warnings.append('亮度异常')
    if face_skin_frac < 0.01: warnings.append('上半身中央未检测到肤色区域（人脸可能不可见或非正面）')
    warnings += ['遮挡/拍摄角度/姿态/衣物宽松度/透视畸变：本轻量原型未自动检测，需用户确认']
    summary = 'pass' if full_body and big_comps <= 1 and lapv >= 40 and min(W, H) >= 400 else ('usable_for_appearance_only' if lapv >= 25 else 'poor')
    return {'path': path, 'image_size': [W, H], 'checks': checks, 'warnings': warnings, 'summary': summary,
            'allowed_use': 'appearance_reference_only' if summary != 'pass' else 'full_body_proportion_assist', 'auto_reject': False}

def main():
    files = sys.argv[1:]
    out = {}
    for f in files:
        r = analyze(f)
        out[os.path.basename(f)] = r
        print(os.path.basename(f), r['summary'], 'full_body', r['checks']['full_body_in_frame']['value'], 'sharp', r['checks']['sharpness']['value'], 'single', r['checks']['is_single_person_heuristic']['value'], 'face_skin', r['checks']['face_visible_heuristic']['value'])
    json.dump(out, open(os.path.join(OUT, 'photo_quality_results.json'), 'w'), ensure_ascii=False, indent=1)

if __name__ == '__main__':
    main()
