"""Stage 19.1.2: measurement definitions: convex-hull envelope vs true section contour.

Compute both for key body cases with clear breakout of the largest hip gap (18.8 cm).
Clarify which is closer to a tape-measure body circumference definition.
"""
import os, sys, json
import numpy as np
import common as C

OUT = os.path.join(C.OUT, 'measure'); os.makedirs(OUT, exist_ok=True)
BASE = dict(gender=1.0, age=2/3, muscle=0.5, weight=0.5, height=0.5, proportions=0.5,
            cupsize=0.5, firmness=0.5, african=1/3, asian=1/3, caucasian=1/3)

def both(ph_over=None, lc=None):
    ph = dict(BASE); ph.update(ph_over or {})
    out, _, _ = C.forward(ph, lc or {})
    v = C.body_vertices(out).detach().numpy().astype(np.float64)
    faces = C.topology()['body_f']
    ex = C.exact_measure(v, out)
    z = v[:, 2]; z0, z1 = z.min(), z.max(); H = z1 - z0
    def at(f):
        loops = C._section_loops_np(v, faces, z0 + f * H)
        cand = [l for l in loops if abs(l['x_ctr']) < 0.04 and 0.15 < l['x_ext'] < 0.50]
        if not cand: return None
        return max(cand, key=lambda l: l['perim_m'])
    # details at selected levels
    details = {}
    for name, f in [('bust', ex.get('_bust_frac')), ('waist', ex.get('_waist_frac')), ('hip', ex.get('_hip_frac'))]:
        if f is None: continue
        l = at(float(f))
        if not l: continue
        p = l['pts']
        # width/depth and how many contour points lie inside the convex hull boundary, plus "notch" depth
        from scipy.spatial import ConvexHull
        h = ConvexHull(p)
        # approximate hull polygon edge distances: for each point, distance to hull edges
        q = p[h.vertices]
        # simple concavity measure: hull perimeter - contour perimeter
        details[name] = {'level_frac': round(float(f), 3), 'hull_cm': round(l['perim_m'] * 100, 2), 'contour_cm': round(l['contour_m'] * 100, 2),
                         'hull_minus_contour_cm': round((l['perim_m'] - l['contour_m']) * 100, 2),
                         'n_pts': int(len(p)), 'width_cm': round(l['x_ext'] * 100, 2), 'depth_cm': round(l['depth'] * 100, 2),
                         'y_min_cm': round(l['y_min'] * 100, 2), 'y_max_cm': round(l['y_max'] * 100, 2)}
    return ex, details

def main():
    cases = [
        ('neutral_female', {}, {}),
        ('height0.6', {'height': 0.6}, {}),
        ('weight0.1', {'weight': 0.1}, {}),
        ('weight0.9', {'weight': 0.9}, {}),
        ('muscle0.9', {'muscle': 0.9}, {}),
        ('cup1', {'cupsize': 1.0}, {}),
        ('hips+0.8', {}, {'measure-hips-circ-incr': 0.8}),
    ]
    rows = {}
    for name, ph, lc in cases:
        ex, det = both(ph, lc)
        rows[name] = {'details': det,
                      'hull_cm': {'bust': round(float(ex['bust_cm']), 2), 'waist': round(float(ex['waist_cm']), 2), 'hip': round(float(ex['hip_cm']), 2)},
                      'contour_cm': {'bust': round(float(ex.get('bust_contour_cm', float('nan'))), 2), 'waist': round(float(ex.get('waist_contour_cm', float('nan'))), 2), 'hip': round(float(ex.get('hip_contour_cm', float('nan'))), 2)}}
        for k in ['bust', 'waist', 'hip']:
            rows[name]['hull_minus_contour_cm'] = {k: round(rows[name]['hull_cm'][k] - rows[name]['contour_cm'][k], 2) for k in ['bust', 'waist', 'hip']}
        print(name, 'bust h/c %.2f/%.2f (Δ%+.2f)' % (rows[name]['hull_cm']['bust'], rows[name]['contour_cm']['bust'], rows[name]['hull_minus_contour_cm']['bust']),
              'waist h/c %.2f/%.2f (Δ%+.2f)' % (rows[name]['hull_cm']['waist'], rows[name]['contour_cm']['waist'], rows[name]['hull_minus_contour_cm']['waist']),
              'hip h/c %.2f/%.2f (Δ%+.2f)' % (rows[name]['hull_cm']['hip'], rows[name]['contour_cm']['hip'], rows[name]['hull_minus_contour_cm']['hip']), flush=True)
    out = {'definitions': {
        'hull_envelope': '凸包周长（convex hull perimeter）：对截面上所有轮廓点取凸包再求周长。等于“软尺绕过所有外凸点但忽略内凹”的外包络上限；会跨过臀沟/会阴/腋褶的凹陷。',
        'true_contour': '真实闭合截面轮廓折线周长（contour length）：按网格拓扑连通顺序闭合折线求周长。反映截面皮肤实际轮廓（包括内凹）。',
        'closer_to_real_tape': '真实人体软尺围度（ISO 8559-1 等）是软尺紧贴体表并允许贴合自然凹陷（只要软尺不悬空跨过深凹槽）。腰围：两种定义几乎一致（差 0.05 cm），均可靠。胸围：真实软尺经过乳房前方与背部，腋下/乳侧褶皱处皮肤不形成深凹槽，凸包与真实轮廓差约 1.5 cm（cup1 时 6.3 cm，因极值 cupsize 使乳房与胸壁截面出现深区域凹陷）；贴体软尺测量更接近真实轮廓，但解剖标准（过乳头水平）与任意最大周长仍有差异。臀围：标准臀围在臀部最突出处水平绕过，真实软尺路径是皮肤表面轮廓；在臀沟/会阴/大腿根内侧处网格截面轮廓形成深凹（尤其肌肉量高/腿根分开时），凸包会跨过该凹陷，因此肌肉0.9 时凸包 98.7 cm vs 真实轮廓 117.5 cm（差 18.8 cm），凸包绝对不应被当作软尺臀围。结论：真实截面折线轮廓（contour）更接近软尺围度定义；凸包只能作为保守外包络上界，用于代理/拟合的稳定近似，验收时应以真实轮廓（contour）为主要围度或明确标注口径。',
        'stage17_18_used': '第 17–18 阶段拟合/验收实际使用的是凸包口径（stage17 定义即 convex hull；stage18 已同时输出 contour 列但对外叙述仍沿用凸包“达标/误差”）。本阶段不重做全部标定，但资产契约/产品说明必须明确：bust_cm/waist_cm/hip_cm 为凸包外包络口径；bust_contour_cm/waist_contour_cm/hip_contour_cm 为真实截面轮廓口径；二者在腰几乎一致、胸约 1.5 cm（常规）至 6.3 cm（极端杯型）、臀约 3–7 cm（常规）至 18.8 cm（高肌肉/腿根深凹）。'},
        'recommended_product_statement': '资产契约将使用 measurement_caliber 字段：{ "girth_definition": "section_contour_cm (true contour, closer to tape) + hull_envelope_cm (upper bound)", "bust_level": "most anterior chest protrusion in 0.670–0.775H", "waist_level": "min perimeter in 0.570–0.660H", "hip_level": "max perimeter in 0.470–0.560H" }；产品说明不得将凸包口径数值直接称为“真实三围/医学测量”。用户输入尺寸（软尺围度）与模型真实轮廓口径比较时，臀围应优先看 contour（更接近软尺），凸包差（最高 18.8 cm）必须单列披露而非隐藏在平均误差。',
        'cases': rows,
        'stage17_18_saved_contour_range': {'bust_hull_minus_contour_range_cm': [-6.27, -0.10], 'waist_range_cm': [-0.15, -0.01], 'hip_range_cm': [-18.83, -2.69]}}
    json.dump(out, open(os.path.join(OUT, 'measure_definition_report.json'), 'w'), ensure_ascii=False, indent=1)
    print('written')

if __name__ == '__main__':
    main()
