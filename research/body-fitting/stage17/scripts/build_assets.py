"""Compose Stage 17 report images from rendered matrix / param outputs."""
import os, json, sys, shutil
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import common as C

ROOT = C.ROOT
OUT = os.path.join(ROOT, 'assets')
os.makedirs(OUT, exist_ok=True)
FONT = '/mnt/c/Windows/Fonts/msyh.ttc'
def font(sz): return ImageFont.truetype(FONT, sz, index=0)
BG = (244, 245, 248)

def comp(p, bg=BG, size=None):
    im = Image.open(p).convert('RGBA')
    if size: im = im.resize(size, Image.LANCZOS)
    o = Image.new('RGBA', im.size, (*bg, 255)); o.alpha_composite(im); return o.convert('RGB')

def label(im, text, sz=16, pad=5, color=(20, 24, 30)):
    out = Image.new('RGB', (im.width, im.height + sz + 2 * pad), BG); out.paste(im, (0, sz + 2 * pad))
    ImageDraw.Draw(out).text((4, 2), text, fill=color, font=font(sz)); return out

def hcat(ims, gap=6, bg=BG):
    H = max(i.height for i in ims); W = sum(i.width for i in ims) + gap * (len(ims) - 1)
    out = Image.new('RGB', (W, H), bg); x = 0
    for i in ims: out.paste(i, (x, 0)); x += i.width + gap
    return out

def vcat(ims, gap=6, bg=BG):
    W = max(i.width for i in ims); H = sum(i.height for i in ims) + gap * (len(ims) - 1)
    out = Image.new('RGB', (W, H), bg); y = 0
    for i in ims: out.paste(i, (0, y)); y += i.height + gap
    return out

def save(im, name, q=82, maxw=1500):
    if im.width > maxw:
        im = im.resize((maxw, int(im.height * maxw / im.width)), Image.LANCZOS)
    p = os.path.join(OUT, name)
    im.save(p, 'WEBP', quality=q, method=5)
    return p

def view_row(case_id, methods=('A', 'B', 'C'), views=('front', 'side'), H=330, labels=None):
    """one row: for each method a front+side pair."""
    cells = []
    for m in methods:
        pair = []
        for v in views:
            p = os.path.join(C.OUT, 'matrix', 'renders', f'{case_id}_{m}_{v}.png')
            if os.path.exists(p):
                pair.append(comp(p))
        if not pair:
            continue
        im = hcat(pair, gap=2)
        sc = H / im.height
        im = im.resize((int(im.width * sc), H), Image.LANCZOS)
        lab = (labels or {}).get(m, {'A': 'A v9手工映射', 'B': 'B 无先验拟合', 'C': 'C AIST弱先验拟合'}[m])
        cells.append(label(im, lab, 15))
    if not cells:
        return None
    return hcat(cells, gap=10)

def main():
    rows = [json.loads(l) for l in open(os.path.join(C.OUT, 'matrix', 'matrix_results.jsonl'))]
    by = {r['case']['id']: r for r in rows}

    # 1. param strips (already composed): copy to assets
    for i in (1, 2, 3):
        src = os.path.join(C.OUT, 'params', 'composed', f'param_strip_{i}.jpg')
        if os.path.exists(src):
            im = Image.open(src).convert('RGB'); save(im, f's17_param_strip_{i}.webp', q=84, maxw=1462)

    # 2. v9 baseline 4 views
    bdir = os.path.join(C.OUT, 'baseline', 'v9_mesh_renders')
    ims = []
    for v, lab in [('front', '正面'), ('side', '侧面'), ('back', '背面'), ('quarter', '45°')]:
        p = os.path.join(bdir, f'v9_base_{v}.png')
        if os.path.exists(p):
            ims.append(label(comp(p).resize((240, 360), Image.LANCZOS), f'v9 base {lab}', 15))
    if ims: save(hcat(ims, gap=8), 's17_v9_baseline_4views.webp')

    # 3. group overview sheets: each row case with A/B/C front+side
    groups_order = [
        ('M1_proportions', 'M1 相同身高/不同胸腰臀比例（各案例目标见报告表格）：'),
        ('M2_height', 'M2 相同三围 84/68/92、不同身高 152 / 160 / 168 cm：'),
        ('M3_leg_torso', 'M3 相同身高 160、不同腿长/躯干比例：'),
        ('M4_shoulder_hip', 'M4 相同腰围 72、不同肩宽与臀宽：'),
        ('M5_independent', 'M5 胸/腰/臀独立 ±6 cm：'),
        ('M6_side_depth', 'M6 相同正面宽度、不同侧面厚度：'),
        ('M7_body_types', 'M7 五种身材类型（苹果/梨/沙漏/矩形/倒三角）：'),
        ('M8_partial', 'M8 部分参数缺失：'),
        ('M9_unreachable', 'M9 不可达/越界目标（失败案例保留）：'),
        ('R_real_data_reference', 'R 真实数据参考案例（AIST 1991-92 女性边际统计组合，非真实个体）：'),
    ]
    for gi, (grp, title) in enumerate(groups_order, 1):
        block = []
        for r in rows:
            if r['case']['group'] != grp: continue
            cid = r['case']['id']
            row = view_row(cid, methods=('A', 'B', 'C'), views=('front', 'side'), H=310)
            if row is None: continue
            tgt = r['case']['targets']
            tstr = ', '.join(f'{k.replace("_cm", "")}={v}' for k, v in tgt.items())
            c = r['runs'].get('C', {})
            cerr = c.get('errors_cm', {})
            cmax = max([abs(v) for v in cerr.values() if v is not None], default=0)
            status = 'C达标' if c.get('all_pass') else f'C未达标(max|err|={cmax:.2f}cm)'
            block.append(label(row, f'{cid} 目标: {tstr}  [{status}]', 16, pad=6))
        if block:
            save(vcat(block, gap=10), f's17_group_{gi}.webp', q=80, maxw=1400)
            print('group', gi, grp, len(block))

    # 4. M1 five-shape/matrix comparison in one row only front+C? already covered group_1

    # 5. failure renders: M2_h168 C, M8 unreachable C, M9 absurd C 4 views
    fail_cases = ['M2_h168', 'M8_base_bust_exact_unreachable', 'M9_absurd_height']
    blocks = []
    for cid in fail_cases:
        ims = []
        for v, lab in [('front', '正面'), ('side', '侧面'), ('back', '背面'), ('quarter', '45°')]:
            p = os.path.join(C.OUT, 'matrix', 'renders', f'{cid}_C_{v}.png')
            if os.path.exists(p): ims.append(label(comp(p).resize((220, 330), Image.LANCZOS), lab, 14))
        if ims:
            r = by[cid]; errs = r['runs']['C'].get('errors_cm', {})
            blocks.append(label(hcat(ims, gap=6), f"{cid}  Method C（未达标：{', '.join(f'{k}={v:+.2f}cm' for k, v in errs.items() if abs(v) > (0.5 if k == 'height_cm' else 1.0 if k == 'shoulder_width_cm' else 1.5))}）", 15))
    if blocks: save(vcat(blocks, gap=8), 's17_failures.webp')

    # 6. direct joint vs staged comparison rows: C staged vs C_direct for cases with direct
    # (no separate mesh for direct; show table only)

    # 7. measurement section illustration: slice contours at bust/waist/hip of C base R_aist_mean_marginals
    mesh_p = os.path.join(OUT, 's17_measurement_slices.webp')
    v = np.load(os.path.join(C.OUT, 'matrix', 'meshes', 'R_aist_mean_marginals_C.npy')).astype(np.float64)
    faces = C.topology()['body_f']
    z = v[:, 2]; z0, z1 = z.min(), z.max(); H = z1 - z0
    def loop_at(frac):
        loops = C._section_loops_np(v, faces, z0 + frac * H)
        cand = [l for l in loops if abs(l['x_ctr']) < 0.04 and 0.15 < l['x_ext'] < 0.42]
        return max(cand, key=lambda l: l['perim_m']) if cand else None
    r = by['R_aist_mean_marginals']['runs']['C']['exact_all_fields']
    levels = [('bust', r['_bust_frac'] if '_bust_frac' in r else None)]
    # exact fields don't include frac; recompute by matching miny / min / max
    def find_levels():
        best_b = None; best_w = None; best_h = None
        for f in np.arange(0.68, 0.7351, 0.005):
            l = loop_at(f)
            if l and (best_b is None or l['y_min'] < best_b[0]['y_min']): best_b = (l, f)
        for f in np.arange(0.57, 0.6601, 0.005):
            l = loop_at(f)
            if l and (best_w is None or l['perim_m'] < best_w[0]['perim_m']): best_w = (l, f)
        for f in np.arange(0.47, 0.5601, 0.005):
            l = loop_at(f)
            if l and (best_h is None or l['perim_m'] > best_h[0]['perim_m']): best_h = (l, f)
        return [('bust', best_b), ('waist', best_w), ('hip', best_h)]
    lv = find_levels()
    W, Hh = 360 * 3, 420
    sheet = Image.new('RGB', (W, Hh), BG); dr = ImageDraw.Draw(sheet)
    for idx, (name, pair) in enumerate(lv):
        if not pair: continue
        l, f = pair
        pts = l['pts']
        xmin, xmax = pts[:, 0].min(), pts[:, 0].max(); ymin, ymax = pts[:, 1].min(), pts[:, 1].max()
        sc = min(300 / (xmax - xmin), 260 / (ymax - ymin))
        ox = idx * 360 + 180 - (xmin + xmax) / 2 * sc; oy = 230 - (ymin + ymax) / 2 * sc
        poly = [(float(ox + px * sc), float(oy + py * sc)) for px, py in pts]
        dr.polygon(poly, outline=(60, 90, 140))
        # closed line
        dr.line(poly + [poly[0]], fill=(40, 90, 160), width=2)
        dr.text((idx * 360 + 12, 10), f'{name} 高度 {f:.3f}H', fill=(20, 24, 30), font=font(16))
        dr.text((idx * 360 + 12, 36), f'周长 {l["perim_m"]*100:.1f} cm  宽 {l["x_ext"]*100:.1f}  厚 {l["depth"]*100:.1f}', fill=(60, 70, 85), font=font(14))
    sheet.save(mesh_p, 'WEBP', quality=85)

    # 8. example head-to-head of same-subject matrix M5 (independent changes) & M6 (depth) as high-res
    for cid in ['M5_base', 'M5_bust_plus6', 'M5_waist_plus6', 'M5_hip_plus6', 'M6_shallow', 'M6_deep']:
        ims = []
        for m in ('A', 'C'):
            for vw in ('front', 'side'):
                p = os.path.join(C.OUT, 'matrix', 'renders', f'{cid}_{m}_{vw}.png')
                if os.path.exists(p): ims.append(comp(p))
        if ims: save(hcat(ims, gap=4), f's17_case_{cid}.webp', q=82, maxw=1100)

    print('assets written', sorted(os.listdir(OUT)))

if __name__ == '__main__':
    main()
