"""Stage 19.1.1: explicit supported input range guard.

Important: never silently clip or modify the user's raw targets. Out-of-range raw
targets are rejected before optimization with a clear user-facing message.
The old stage17/18 optimizer bounded only the internal Anny parameter subset
(height phenotype 0.05..0.95 + local vertical changes) whose feasible envelope
reaches ~112-234 cm; because no user-facing support range existed, the synthetic
M9_absurd_height (230 cm) was optimized to 230.04 cm and counted as pass.
That is reclassified here as rejected_out_of_range, not a successful fit.

Engineering support envelope for adult female users (not a population claim):
broad/round ranges around the acquired AIST 1991-92 young-adult female marginals
(mean +/- ~3-4 SD) and stage17/18 ordinary fitted cases; targets outside must be
confirmed/explicitly rejected rather than guessed/clipped.
"""
import json, os

SUPPORTED_RANGE = {
    'height_cm': (140.0, 190.0),
    'bust_cm': (70.0, 125.0),
    'waist_cm': (48.0, 110.0),
    'hip_cm': (75.0, 135.0),
    'shoulder_width_cm': (30.0, 46.0),
    'thigh_cm': (38.0, 70.0),
    'leg_length_cm': (55.0, 110.0),
    'torso_length_cm': (45.0, 85.0),
}
FIELD_LABELS = {'height_cm': '身高', 'bust_cm': '胸围', 'waist_cm': '腰围', 'hip_cm': '臀围',
                'shoulder_width_cm': '肩宽', 'thigh_cm': '大腿围', 'leg_length_cm': '腿长', 'torso_length_cm': '躯干长度'}

def check_targets(targets):
    """Validate raw user targets without modification.
    Returns dict status in {'ok','rejected_out_of_range'}, errors, warnings, raw_targets.
    """
    errors = []
    for k, v in (targets or {}).items():
        if k not in SUPPORTED_RANGE: continue
        try: x = float(v)
        except Exception:
            errors.append({'field': k, 'value': v, 'reason': 'not_a_number'}); continue
        lo, hi = SUPPORTED_RANGE[k]
        if x < lo or x > hi:
            errors.append({'field': k, 'label': FIELD_LABELS.get(k, k), 'value': x, 'min': lo, 'max': hi,
                           'message': f'{FIELD_LABELS.get(k,k)} {x:g} cm 超出当前模型支持范围（{lo:g}–{hi:g} cm）'})
    if errors:
        msg = '；'.join(e.get('message', e['field']) for e in errors) + '。未修改你的原始输入，也未发起拟合；请核对参数或联系管理员。'
        return {'status': 'rejected_out_of_range', 'errors': errors, 'message': msg, 'raw_targets': dict(targets or {})}
    return {'status': 'ok', 'errors': [], 'warnings': [], 'message': '', 'raw_targets': dict(targets or {})}

def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    outd = os.path.join(root, 'out', 'final_checks'); os.makedirs(outd, exist_ok=True)
    eff = json.load(open(os.path.join(os.path.dirname(root), 'v17-stage18', 'out', 'efficiency', 'efficiency_summary.json')))
    rows = []
    for r in eff:
        g = check_targets(r['targets'])
        old = 'pass' if r['staged']['all_pass'] else 'fail'
        if g['status'] != 'ok':
            new_status = 'rejected_out_of_range'
        elif r['staged']['all_pass']:
            new_status = 'valid_in_range_fit_pass'
        else:
            new_status = 'valid_in_range_fit_fail'
        rows.append({'case': r['case'], 'source_type': r['source_type'], 'raw_targets': r['targets'], 'guard': g,
                     'old_s17_s18_status': old, 'old_errors_cm': r['staged']['errors_cm'],
                     'old_exact_measurements_cm': r['staged']['exact_measurements_cm'],
                     'new_classification': new_status})
    # specific checks
    m9 = next(x for x in rows if x['case'] == 'M9_absurd_height')
    m8 = next(x for x in rows if x['case'] == 'M8_base_bust_exact_unreachable')
    m2 = next(x for x in rows if x['case'] == 'M2_h168')
    boundaries = [{'case': 'height_139', 'targets': {'height_cm': 139}, 'guard': check_targets({'height_cm': 139})},
                  {'case': 'height_140', 'targets': {'height_cm': 140}, 'guard': check_targets({'height_cm': 140})},
                  {'case': 'height_190', 'targets': {'height_cm': 190}, 'guard': check_targets({'height_cm': 190})},
                  {'case': 'height_191', 'targets': {'height_cm': 191}, 'guard': check_targets({'height_cm': 191})},
                  {'case': 'height_230', 'targets': {'height_cm': 230}, 'guard': check_targets({'height_cm': 230})}]
    report = {
        'supported_range_cm': SUPPORTED_RANGE,
        'range_basis': '工程支持包络（成年女性常见范围，非人群统计宣称）：身高 140–190 cm 等；基于 AIST 1991-92 青年女性边际统计（身高 159.13±5.30，P5 151.1/P95 169.5）的宽范围与第17/18阶段普通拟合案例（身高152–168）确定；超出范围明确拒绝，不静默裁剪。',
        'm9_finding': {
            'raw_target': m9['raw_targets'],
            'old_result': {'all_pass': True, 'exact_height_cm': m9['old_exact_measurements_cm']['height_cm'], 'errors': m9['old_errors_cm'],
                           'final_x': [0.95, 0.0814, 0.4478, 0.3163, -0.5508, -0.0737, -0.698, -0.5365, -0.6735, 0.677, 0.623, -0.3871, -0.4256]},
            'why_old_passed': '旧拟合仅检查参数子集边界（height phenotype 0.05–0.95 + local changes bounds）；height=0.95 配合 torso-scale-vert-incr=+0.677 与 upperlegs-height-incr=+0.623 使精确身高达到 230.04 cm，且四项目标误差均在 TOL 内，因此被判 pass。但 230 cm 超出当前对外支持的成年女性身高范围，且伴随极端拉伸/几何畸变，属于“模型参数边界内可达到但用户支持范围外”，不能计为成功拟合。',
            'new_classification': m9['new_classification'], 'guard_message': m9['guard']['message'],
            'raw_target_modified': False
        },
        'm8_finding': {'raw_target': m8['raw_targets'], 'guard': m8['guard'], 'old_errors': m8['old_errors_cm'], 'new_classification': m8['new_classification'],
                       'note': 'M8 (125/55/130 cm) 在支持范围内但参数子集不可达（腰围被胸/臀极值夹住），仍为拟合失败而非越界拒绝。'},
        'm2_h168_finding': {'old_s17_s18_efficiency_result': m2['old_s17_s18_status'], 'stage18_exact_refine_result': {'after_all_pass': True, 'errors_cm': {'height_cm': 0.11, 'bust_cm': -0.091, 'waist_cm': 0.087, 'hip_cm': 0.039}}, 'new_classification': m2['new_classification']},
        'case_status_table': rows,
        'summary': {'total': len(rows),
                    'valid_in_range_fit_pass': sum(1 for x in rows if x['new_classification'] == 'valid_in_range_fit_pass'),
                    'valid_in_range_fit_fail': sum(1 for x in rows if x['new_classification'] == 'valid_in_range_fit_fail'),
                    'rejected_out_of_range': sum(1 for x in rows if x['new_classification'] == 'rejected_out_of_range')},
        'boundary_tests': boundaries,
    }
    json.dump(report, open(os.path.join(outd, 'input_guard_report.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps({k: report[k] for k in ['supported_range_cm', 'm9_finding', 'm8_finding', 'summary']}, ensure_ascii=False, indent=1)[:3000])
    # tests
    assert check_targets({'height_cm': 230})['status'] == 'rejected_out_of_range'
    assert check_targets({'height_cm': 139})['status'] == 'rejected_out_of_range'
    assert check_targets({'height_cm': 140})['status'] == 'ok'
    assert check_targets({'height_cm': 190})['status'] == 'ok'
    assert check_targets({'height_cm': 191})['status'] == 'rejected_out_of_range'
    t = {'height_cm': 230, 'bust_cm': 90}
    g = check_targets(t); assert t['height_cm'] == 230 and g['raw_targets']['height_cm'] == 230
    print('GUARD_TESTS_PASS')

if __name__ == '__main__':
    main()
