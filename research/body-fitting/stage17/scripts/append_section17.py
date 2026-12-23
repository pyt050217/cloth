from __future__ import annotations
import json, html, shutil, os, sys
from pathlib import Path
ROOT = Path.home()/'workspace/ai-wardrobe/research/v16-asia-body-fitting'
REPO = Path('/home/pyt/projects/cloth')
DATA_SRC = ROOT/'out'
CLOUD = REPO/'reports/tryon-direction/cloud-data'
IMG_R = REPO/'reports/tryon-direction/img/cloud'
IMG_P = REPO/'project/frontend/public/tryon-report/img/cloud'
ASSETS = ROOT/'assets'

def esc(x): return html.escape(str(x))
def table(headers, rows):
    out = ['<div class="table-wrap"><table><thead><tr>' + ''.join(f'<th>{h}</th>' for h in headers) + '</tr></thead><tbody>']
    for r in rows: out.append('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>')
    out.append('</tbody></table></div>')
    return '\n'.join(out)
def md_table(headers, rows):
    out = ['| ' + ' | '.join(headers) + ' |', '|' + '|'.join(['---']*len(headers)) + '|']
    for r in rows: out.append('| ' + ' | '.join(str(c).replace('|','\\|').replace('\n',' ') for c in r) + ' |')
    return '\n'.join(out)
def fmt(x, n=2):
    return '—' if x is None else (f'{x:.{n}f}' if isinstance(x,(int,float)) else str(x))
def fig(src, alt, cap=None):
    return f'<figure><img src="img/cloud/{src}" alt="{esc(alt)}" loading="lazy" />' + (f'<figcaption>{cap}</figcaption>' if cap else '') + '</figure>'

# ---------- load data ----------
data = json.loads((DATA_SRC/'data/acquired_anthropometry.json').read_text())
dic = json.loads((DATA_SRC/'data/asia_data_dictionary.json').read_text())
ability = json.loads((DATA_SRC/'params/anny_ability_tests.json').read_text())
active_lc = json.loads((DATA_SRC/'params/active_lc_summary.json').read_text())
meas = json.loads((DATA_SRC/'measurement/measurement_validation.json').read_text())
matrix = json.loads((DATA_SRC/'matrix/matrix_summary.json').read_text())
stats = json.loads((DATA_SRC/'matrix/acceptance_stats.json').read_text())
baseline = json.loads((DATA_SRC/'baseline/baseline_record.json').read_text())
contract = json.loads((DATA_SRC/'avatar_contract_and_photo_interface.json').read_text())
testres = json.loads((DATA_SRC/'test_results.json').read_text())
by = {r['id']: r for r in matrix}

# ---------- 17.1 baseline table ----------
brows_h=[]; brows_md=[]
brows_h.append(['Git HEAD / 分支 / 工作区', f"<code>{baseline['git_head'][:12]}</code> / <code>{esc(baseline['branch'])}</code> / {esc(baseline['working_tree_status'] or 'clean')}"])
brows_md.append(['Git HEAD / 分支 / 工作区', f"`{baseline['git_head'][:12]}` / `{baseline['branch']}` / {baseline['working_tree_status'] or 'clean'}"])
for pkg,ver in baseline['versions'].items(): brows_h.append([f'依赖 {pkg}', ver]); brows_md.append([f'依赖 {pkg}', ver])
brows_h.append(['Python', esc(baseline['python'])])
brows_h.append(['Anny 模型文件（>100KB）', f"{len(baseline['anny_model_files'])} 个，哈希见 <code>s17_baseline_record.json</code>"])
brows_h.append(['v9 资产文件', f"{len(baseline['v9_assets'])} 个（哈希列表见云数据）"])
brows_h.append(['v9 变体网格（collider.obj）', '；'.join(f"{x['tag']}: {x['collider_verts']}v/{x['collider_faces']}f sha {x['collider_sha256'][:8]}" for x in baseline['v9_variant_meshes'] if x['collider_sha256'])])
brows_h.append(['磁盘（任务开始时）', 'WSL 可用 910G；Windows C: 可用 52G；工作区全部位于 WSL 内 <code>~/workspace/ai-wardrobe/research/v16-asia-body-fitting/</code>，未向 C 盘写临时文件'])
baseline_table = table(['项目','值'], brows_h)

# ---------- 17.2 data ----------
ai = data['acquired_datasets'][0]['items']
item_labels = [('height_cm','B1','身高'),('weight_kg','N1','体重'),('bust_cm','F5-2','胸围（静时，女性无胸罩）'),('waist_cm','F10','腰围（肋弓下缘-髂嵴中点）'),('min_waist_cm','F11','最小腰围（最小幅位）'),('hip_cm','F14','臀围（臀部最突出）'),('shoulder_breadth_cm','D7','肩峰幅（肩宽，卡尺）'),('hip_breadth_cm','D6','臀幅（髋最大宽）'),('waist_breadth_cm','D8','腰幅'),('waist_depth_cm','E3','腰厚（前後径）'),('thigh_cm','F17','大腿围'),('knee_cm','F19','膝围'),('calf_cm','F20','小腿最大围'),('ankle_cm','F21','踝最小围')]
drows_h=[]; drows_md=[]
for key,aid,cn in item_labels:
    it=ai[key]
    drows_h.append([f'{cn}', f'<code>{key}</code>', aid, it['N'], f"{it['mean']:.2f}", f"{it['sd']:.2f}", f"{it['p5']:.2f}", f"{it['p50']:.2f}", f"{it['p95']:.2f}", f"{it['min']:.1f}–{it['max']:.1f}"])
    drows_md.append([cn, f'`{key}`', aid, it['N'], f"{it['mean']:.2f}", f"{it['sd']:.2f}", f"{it['p5']:.2f}", f"{it['p50']:.2f}", f"{it['p95']:.2f}", f"{it['min']:.1f}–{it['max']:.1f}"])
aist_table = table(['指标','统一字段','AIST ID','N','均值','SD','P5','P50','P95','Min–Max'], drows_h)
aist_table_md = md_table(['指标','统一字段','AIST ID','N','均值','SD','P5','P50','P95','Min–Max'], drows_md)
access_rows_h=[]; access_rows_md=[]
for a in data['not_acquired']:
    access_rows_h.append([esc(a['source']), f"<code>{esc(a['url'])}</code>", esc(a['status']), esc(a['usable'])])
    access_rows_md.append([a['source'], f"`{a['url']}`", a['status'], a['usable']])
access_table = table(['来源','链接','实际访问结果','本轮处理'], access_rows_h)
access_table_md = md_table(['来源','链接','实际访问结果','本轮处理'], access_rows_md)

# ---------- 17.3 ability ----------
pheno_rows_h=[]; pheno_rows_md=[]
for p in ['gender','age','muscle','weight','height','proportions','cupsize','firmness','asian','caucasian','african']:
    ent=ability['phenotypes'].get(p)
    if not ent: continue
    for e in ent:
        m=e['measurements']
        pheno_rows_h.append([p, f"{e['value']:.2f}", f"{e['vertex_max_mm']:.1f}", fmt(m['height_cm'],1), fmt(m['bust_cm'],1), fmt(m['waist_cm'],1), fmt(m['hip_cm'],1), fmt(m['shoulder_width_cm'],1), fmt(m['thigh_cm'],1), '是' if e['mesh']['watertight'] else '否', e['mesh']['degenerate_faces']])
        pheno_rows_md.append([p, f"{e['value']:.2f}", f"{e['vertex_max_mm']:.1f}", fmt(m['height_cm'],1), fmt(m['bust_cm'],1), fmt(m['waist_cm'],1), fmt(m['hip_cm'],1), fmt(m['shoulder_width_cm'],1), fmt(m['thigh_cm'],1), e['mesh']['watertight'], e['mesh']['degenerate_faces']])
pheno_table = table(['参数','值','最大顶点位移 mm','身高 cm','胸围','腰围','臀围','肩宽','大腿围','水密','退化面'], pheno_rows_h)
pheno_table_md = md_table(['参数','值','最大顶点位移 mm','身高 cm','胸围','腰围','臀围','肩宽','大腿围','水密','退化面'], pheno_rows_md)

# local changes top 25 by dimensional delta
lc_top = sorted(active_lc, key=lambda x: -x['score'])[:25]
lrows_h=[]; lrows_md=[]
for x in lc_top:
    dl='; '.join(f"{k.replace('_cm','')} {v:+.2f}" for k,v in x['delta_at_plus0.3'].items())
    lrows_h.append([f"<code>{x['label']}</code>", f"{x['vertex_max_mm']:.1f}", dl])
    lrows_md.append([f"`{x['label']}`", f"{x['vertex_max_mm']:.1f}", dl])
lc_table = table(['local change（+0.3）','最大顶点位移 mm','主要尺寸变化 cm'], lrows_h)
lc_table_md = md_table(['local change（+0.3）','最大顶点位移 mm','主要尺寸变化 cm'], lrows_md)
meas_lc = [x for x in ability['local_changes'] if x.startswith('measure-')] if False else [{'label':k,'delta_at_plus0.3':v['delta_at_plus0.3'],'vertex_max_mm':v['entries'][2]['vertex_max_mm']} for k,v in ability['local_changes'].items() if k.startswith('measure-')]
mlc_h=[]; mlc_md=[]
for x in meas_lc:
    dl='; '.join(f"{k.replace('_cm','')} {v:+.2f}" for k,v in x['delta_at_plus0.3'].items()) or '对已测 8 项无 >0.05cm 影响（可能只影响上臂/前臂/颈/踝等未测围度）'
    mlc_h.append([f"<code>{x['label']}</code>", f"{x['vertex_max_mm']:.1f}", dl])
    mlc_md.append([f"`{x['label']}`", f"{x['vertex_max_mm']:.1f}", dl])
measure_lc_table = table(['measure-* local change（+0.3）','最大顶点位移 mm','已测尺寸变化 cm'], mlc_h)
measure_lc_table_md = md_table(['measure-* local change（+0.3）','最大顶点位移 mm','已测尺寸变化 cm'], mlc_md)

# ---------- 17.4 measurement validation ----------
mrows_h=[]; mrows_md=[]
mrows_h.append(['重复性（同一顶点 3 次）', '最大差 0（精确确定）；重跑 forward 3 次差 0', '见 JSON'])
mrows_h.append(['对网格分辨率敏感性', f"1 次中点细分（{meas['resolution']['base_verts']}→{meas['resolution']['sub1_verts']} 顶点，{meas['resolution']['base_faces']}→{meas['resolution']['sub1_faces']} 面）：最大围度差 {meas['resolution']['max_abs_girth_diff_cm']:.4f} cm"])
pose = meas['pose_sensitivity']
mrows_h.append(['姿态敏感性（上臂下放 15°）', '胸围 {bust_cm:+.2f} cm，肩宽 {shoulder_width_cm:+.2f} cm，腰/臀/大腿 0.00'.format(**pose['arms_down_15deg']['diff_cm_vs_base'])])
mrows_h.append(['姿态敏感性（上臂前伸 15°）', '胸围 {bust_cm:+.2f} cm，肩宽 {shoulder_width_cm:+.2f} cm'.format(**pose['arms_forward_15deg']['diff_cm_vs_base'])])
mrows_h.append(['姿态敏感性（大腿外展 10°）', '臀围 {hip_cm:+.2f} cm，大腿围 {thigh_cm:+.2f} cm（腿外展改变水平截面形状）'.format(**pose['leg_abduct_10deg']['diff_cm_vs_base'])])
mrows_h.append(['单位', f"height_cm={meas['units']['height_cm_reported']:.3f}，直接由 z 范围×100 得到：{meas['units']['consistent']}"])
mrows_h.append(['精确 vs 可微代理（{n} 组）'.format(n=meas['exact_vs_proxy']['n_cases']), '最大差 cm：' + ', '.join(f"{k} {v:.2f}" for k,v in meas['exact_vs_proxy']['max_abs_diff_cm'].items())])
mrows_h.append(['梯度检查（autograd vs 中心差分 eps=1e-3）', '；'.join(f"{t['param']}: {t['autograd']:.2f} vs {t['finite_diff']:.2f} (rel {t['rel_err']:.3f}{'' if t['ok'] else ', 未通过'})" for t in meas['gradient_check']['tests'])])
mrows_h.append(['与 clad-body 独立实现交叉核对（同一网格）', 'clad-body: ' + ', '.join(f"{k} {v:.2f}" for k,v in meas['clad_body_crosscheck']['clad_body'].items()) + '；本模块: ' + ', '.join(f"{k} {v:.2f}" for k,v in meas['clad_body_crosscheck']['our_exact'].items())])
for r in mrows_h: mrows_md.append([r[0], r[1].replace('<code>','`').replace('</code>','`')])
meas_table = table(['验证项','实测结果'], mrows_h)
meas_table_md = md_table(['验证项','实测结果'], mrows_md)
sec = meas['section_sensitivity']
sec_rows_h=[]; sec_rows_md=[]
for k in ['bust_vs_frac','waist_vs_frac','hip_vs_frac']:
    vals=[v for v in sec[k].values() if v is not None]
    sec_rows_h.append([k, f"扫描区间范围 {min(vals):.1f}–{max(vals):.1f} cm（极差 {max(vals)-min(vals):.1f} cm）；详见 JSON"])
    sec_rows_md.append([k, f"{min(vals):.1f}–{max(vals):.1f} cm (range {max(vals)-min(vals):.1f})"])
sec_table = table(['高度扫描','结果'], sec_rows_h)

# ---------- 17.5/17.6/17.7 matrix tables ----------
grp_order = ['M1_proportions','M2_height','M3_leg_torso','M4_shoulder_hip','M5_independent','M6_side_depth','M7_body_types','M8_partial','M9_unreachable','R_real_data_reference']
grp_names = {'M1_proportions':'M1 相同身高、不同胸腰臀比例','M2_height':'M2 相同三围、不同身高','M3_leg_torso':'M3 相同身高、不同腿长/躯干比例','M4_shoulder_hip':'M4 相同腰围、不同肩宽/臀宽','M5_independent':'M5 胸/腰/臀独立 ±6 cm','M6_side_depth':'M6 相同正面宽度、不同侧面厚度','M7_body_types':'M7 五种身材类型','M8_partial':'M8 部分参数缺失','M9_unreachable':'M9 不可达/越界目标（真实失败案例）','R_real_data_reference':'R 真实数据参考案例（AIST 边际统计组合，非真实个体）'}
case_rows_h=[]; case_rows_md=[]
for r in matrix:
    cid=r['id']; tgt=r['targets']
    def st(m):
        run=r['runs'].get(m)
        if not run: return '—'
        return ('达标' if run.get('all_pass') else '未达标')
    def errs(m):
        run=r['runs'].get(m)
        if not run: return '—'
        e=run.get('errors_cm',{})
        return '; '.join(f"{k.replace('_cm','')} {v:+.2f}" for k,v in e.items() if v is not None)
    case_rows_h.append([f"<code>{cid}</code>", grp_names[r['group']], esc(r['source_type']), esc('; '.join(f"{k.replace('_cm','')}={v}" for k,v in tgt.items())), st('A'), st('B'), st('C'), errs('C'), f"{r['runs'].get('C',{}).get('elapsed_s','—')}"])
    case_rows_md.append([f"`{cid}`", grp_names[r['group']], r['source_type'], '; '.join(f"{k.replace('_cm','')}={v}" for k,v in tgt.items()), st('A'), st('B'), st('C'), errs('C'), str(r['runs'].get('C',{}).get('elapsed_s','—'))])
case_table = table(['案例','组','来源类型','目标 cm','A','B','C','C 实测误差 cm','C 耗时 s'], case_rows_h)
case_table_md = md_table(['案例','组','来源类型','目标 cm','A','B','C','C 实测误差 cm','C 耗时 s'], case_rows_md)

# method summary rows
def method_summary(m):
    runs=[r['runs'][m] for r in matrix if m in r['runs']]
    n=len(runs); p=sum(1 for x in runs if x.get('all_pass'))
    ts=[x.get('elapsed_s') for x in runs if x.get('elapsed_s') is not None]
    its=[x.get('iterations') for x in runs if x.get('iterations') is not None]
    return n,p, (sum(ts)/len(ts) if ts else 0), (sum(its)/len(its) if its else 0)
ms_rows_h=[]; ms_rows_md=[]
for m,label in [('A','Baseline A：v9 手工映射'),('B','Method B：Anny 可微拟合，无亚洲先验'),('C','Method C：Anny 可微拟合 + AIST 边际弱先验'),('C_direct','Method C 直接联合优化（8 案例对照子集）')]:
    n,p,t,it = method_summary(m)
    ms_rows_h.append([label, str(n), f"{p}/{n} ({p/n*100:.1f}%)", f"{t:.1f} s", f"{it:.1f}"])
    ms_rows_md.append([label, str(n), f"{p}/{n} ({p/n*100:.1f}%)", f"{t:.1f} s", f"{it:.1f}"])
method_table = table(['方法','执行案例数','全部已提供目标达标','平均耗时 s','平均迭代次数'], ms_rows_h)
method_table_md = md_table(['方法','执行案例数','全部已提供目标达标','平均耗时 s','平均迭代次数'], ms_rows_md)

# per-metric acceptance table
metric_labels={'height_cm':'身高','bust_cm':'胸围','waist_cm':'腰围','hip_cm':'臀围','shoulder_width_cm':'肩宽','thigh_cm':'大腿围','leg_length_cm':'腿长','torso_length_cm':'躯干长度','bust_depth_cm':'胸厚','waist_depth_cm':'腰厚','hip_depth_cm':'臀厚','bust_width_cm':'胸宽','waist_width_cm':'腰宽','hip_width_cm':'臀宽'}
acc_rows_h=[]; acc_rows_md=[]
for k in ['height_cm','bust_cm','waist_cm','hip_cm','shoulder_width_cm','thigh_cm','leg_length_cm','torso_length_cm','bust_depth_cm','waist_depth_cm','hip_depth_cm','bust_width_cm','waist_width_cm','hip_width_cm']:
    tol={'height_cm':0.5,'shoulder_width_cm':1.0}.get(k, 2.0 if 'depth' in k or 'width' in k else 1.5)
    row=[metric_labels[k], f"≤{tol}"]
    rowmd=[metric_labels[k], f"≤{tol}"]
    for m in ['A','B','C']:
        s=stats.get(m,{}).get(k)
        if not s: row.append('—'); rowmd.append('—'); continue
        fails=', '.join(f"{cid}({e:+.1f})" for cid,e in s['failures'][:3]) + (' …' if len(s['failures'])>3 else '')
        row.append(f"{s['pass_rate']*100:.0f}% | {s['mean']:.2f} / {s['median']:.2f} / {s['max']:.2f}" + (f"<br/><small>未达标: {esc(fails)}</small>" if fails else ''))
        rowmd.append(f"{s['pass_rate']*100:.0f}% | {s['mean']:.2f} / {s['median']:.2f} / {s['max']:.2f}" + (f" (未达标: {fails})" if fails else ''))
    acc_rows_h.append(row); acc_rows_md.append(rowmd)
acc_table = table(['指标','达标阈值 cm','Baseline A 达标率 | 平均/中位/最大 cm','Method B 达标率 | 平均/中位/最大 cm','Method C 达标率 | 平均/中位/最大 cm'], acc_rows_h)
acc_table_md = md_table(['指标','达标阈值 cm','Baseline A','Method B','Method C'], acc_rows_md)

# direct vs staged table
direct_rows_h=[]; direct_rows_md=[]
for r in matrix:
    if 'C_direct' in r['runs']:
        c=r['runs']['C']; d=r['runs']['C_direct']
        direct_rows_h.append([f"<code>{r['id']}</code>", f"{c.get('iterations')} 次 / {c.get('elapsed_s')} s / {'达标' if c.get('all_pass') else '未达标'}", f"{d.get('iterations')} 次 / {d.get('elapsed_s')} s / {'达标' if d.get('all_pass') else '未达标'}"])
        direct_rows_md.append([f"`{r['id']}`", f"{c.get('iterations')} / {c.get('elapsed_s')} s / {c.get('all_pass')}", f"{d.get('iterations')} / {d.get('elapsed_s')} s / {d.get('all_pass')}"])
direct_table = table(['案例','分阶段 C（默认 4 阶段）','直接联合 C_direct'], direct_rows_h)
direct_table_md = md_table(['案例','分阶段 C','直接联合 C_direct'], direct_rows_md)

# failure cases table
fail_rows_h=[]; fail_rows_md=[]
for r in matrix:
    for m in ['A','B','C']:
        run=r['runs'].get(m)
        if not run or run.get('all_pass'): continue
        fails={k:v for k,v in run.get('errors_cm',{}).items() if v is not None and abs(v) > ({'height_cm':0.5,'shoulder_width_cm':1.0}.get(k,2.0 if 'depth' in k or 'width' in k else 1.5))}
        if m in ('B','C') and r['group'] in ('M9_unreachable',) or (m=='C' and r['group'] in ('M9_unreachable','M2_height')) or (m=='A' and r['id'] in [x['id'] for x in matrix[:6]]):
            pass
        fail_rows_h.append([f"<code>{r['id']}</code>", m, esc('; '.join(f"{k} {v:+.2f}" for k,v in fails.items())), esc(r['note'])])
        fail_rows_md.append([f"`{r['id']}`", m, '; '.join(f"{k} {v:+.2f}" for k,v in fails.items()), r['note']])
# cap A failures table to representative list to keep readable (all still in JSON)
fail_full_count=len(fail_rows_h)
fail_rows_h=fail_rows_h[:40]; fail_rows_md=fail_rows_md[:40]
fail_table = table(['案例','方法','未达标目标误差 cm','说明'], fail_rows_h)
fail_table_md = md_table(['案例','方法','未达标目标误差 cm','说明'], fail_rows_md)

# geometry summary
geom_rows=[(r['id'],4,0) for r in matrix if all(r['runs'][m].get('geometry',{}).get('watertight') for m in r['runs'] if 'geometry' in r['runs'][m])]
nonwater=[(r['id'],m) for r in matrix for m in ['A','B','C'] if r['runs'].get(m) and not r['runs'][m].get('geometry',{}).get('watertight')]
total_geom=sum(1 for r in matrix for m in ['A','B','C'] if r['runs'].get(m))

# ---------- HTML ----------
html_parts = []
html_parts.append('''
<h2 id="section17">17. 亚洲女性参数化人体标定与个性化三维人体建模验证（2026-12-23）</h2>
<blockquote>
本轮目标不是继续纯技术调研，而是建立可运行、可测量、可重复验证的个性化三维人体建模系统：以 Anny 0.6.2 为几何引擎，<strong>实际取得</strong>可公开获取的东亚女性人类测量统计，构建不依赖旧椭圆近似的三维网格截面测量模块，实现基于自动微分的反向参数拟合，比较三种方案（v9 手工映射 / 无先验拟合 / AIST 边际统计弱先验拟合）并执行 32 个案例的受控与真实数据参考矩阵。<br/>
<strong>边界：</strong>新增付费 API 调用 0 次；PiAPI 余额保持 $3.171；剩余正式集成测试预算 $0.12 未动；未安装大型依赖/未下载模型权重；未修改生产数据库、未修改正式网站业务逻辑、未恢复正式试穿入口、保持 <code>TRYON_ENABLED = false</code>；未推送 main。所有结论为 Anny 合成网格的工程验证，不是医学级人体测量承诺，也不代表真实亚洲女性联合分布。
</blockquote>
''')

# 17.1
v9_ref = baseline['v9_baseline_measurements_reference']
v9_rows_h=[['身高','165.43','—（旧口径网格高度约 168.6；clad-body 口径 165.4，已在第 16 节说明）','—'],['胸围','88.13','87.55','精确截面（本模块）'],['腰围','76.49','75.58',''],['臀围','88.21','91.60','本模块对 v9 collider 网格用臀最大周长，比旧报告大 3–4 cm'],['肩宽','38.79','40.24','本模块为 0.82H 全身体表宽，与旧肩宽定义不同']]
html_parts.append(f'''
<h3 id="s17-1">17.1 基线与工作区保护（任务 17.1）</h3>
<p>读取 AGENTS.md / CLAUDE.md、<code>project/docs/brief.md</code>、<code>project/docs/cloud-tryon-integration-plan.md</code>、报告第 13–16 节、第 16 节云数据及 v9 建模脚本（<code>/mnt/e/ai-wardrobe-work/research/v9-fit/scripts/</code>）。旧版已验收资产未覆盖或删除。独立工作区：<code>~/workspace/ai-wardrobe/research/v16-asia-body-fitting/</code>（WSL 内）。</p>
{baseline_table}
<p>v9 基线渲染（正面/侧面/背面/45°，来自同一个旧 v9 collider 网格）与旧已有渲染的副本保存在 <code>out/baseline/</code>，未修改源代码或资产。旧 v9 基准身高/三围来自第 13 节存档与旧网格测量：</p>
{table(['指标','第 13 节旧存档（cm）','本模块对 v9 base collider 实测（cm）','差异说明'], v9_rows_h)}
<p>说明：旧 v9 collider 实测必须区分定义：本模块在 0.82H 测全身体表宽、臀取 0.47–0.56H 闭轮廓凸包最大周长（含臀沟前的双腿合并轮廓）；旧报告 88.21 为 clad-body ISO 8559-1 口径。两套口径不混用。</p>
{fig('s17_v9_baseline_4views.webp','v9 baseline 4 views','v9 旧版默认人体基线（未改动旧资产副本；正面/侧面/背面/45°同一网格）')}
''')

# 17.2
dict_rows_h=[[f"<code>{d['field']}</code>", esc(d['definition']), esc(d['unit']), esc(d['source_field'] or '缺失')] for d in dic]
dict_rows_md=[[f"`{d['field']}`", d['definition'], d['unit'], d['source_field'] or 'missing'] for d in dic]
dict_table=table(['统一字段','定义','单位','来源字段（AIST）'], dict_rows_h)
dict_table_md=md_table(['统一字段','定义','单位','来源字段（AIST）'], dict_rows_md)
html_parts.append(f'''
<h3 id="s17-2">17.2 实际取得的亚洲人体数据与整理（任务 17.2）</h3>
<p><strong>实际取得：</strong>日本产业技术综合研究所 <em>AIST 人体寸法データベース 1991-92</em> 的公开统计表（18–29 岁女性青年组；Martin 式直接测量；每指标 N≈202–203，部分 D/E 组 N≈190–217）。公开页面与 GIF 统计表无需申请即可访问（已保存 123 张原始 GIF 于 <code>out/data/aist_gif/</code>），官方引用要求：河内まき子・持丸正明 (2005) AIST Anthropometric Database, H100PRO 287。该数据为<strong>边际汇总统计</strong>：只有每项 N / 均值 / SD / 百分位 / 极值，没有个体行、没有协方差/相关系数、没有联合分布、没有三维网格。</p>
<p><strong>未取得（未绕过限制）：</strong>中国 GB/T 10000-2023、GB/T 1335.2-2008 官方摘要无数值且正文版权受限未购买；Size Korea 第 8 次公开页面可访问但报告/数据下载端点返回 HTTP 401 未登录（需网站注册并同意条款）；AIST 个体数据需邮件申请+问卷+使用同意书（未申请）；SizeChina 商业授权未购买。</p>
{access_table}
<p><strong>统一字段字典（{len(dic)} 项，缺失字段明确标注）：</strong></p>
{dict_table}
<p><strong>实际取得数据摘要（AIST 1991-92 年轻女性，单位 cm / kg）：</strong></p>
{aist_table}
<p>局限：①不是中国女性数据，也不能代表全部东亚；②采集于 1991–92，仅东京学生样本一段；③只有边际统计，本报告<strong>不</strong>假设各参数独立，<strong>不</strong>拼接不同国家/年龄段数据成“标准亚洲女性”，也<strong>不</strong>声称建立真实联合分布；④腿长/躯干长度在已取得 AIST 表中缺失，未编造。AIST 的 F5-2 胸围明确为“女性不戴胸罩静时乳頭位胸围”，与 Anny 截面测量定义也不同（后者为闭轮廓凸包最大周长）。</p>
''')

# 17.3
html_parts.append(f'''
<h3 id="s17-3">17.3 Anny 参数能力实测（任务 17.3）</h3>
<p>使用 Anny 0.6.2 <code>Anny(topology='makehuman', rig='makehuman', local_changes='all', phenotypes='all')</code>（11 phenotype + 256 个 local-change 标签，其中 20 个为正式 <code>measure-*</code>）。以成年女性基线 <code>gender=1.0, age=2/3（young 锚点）, african=asian=caucasian=1/3</code>（等同于旧 v9 默认模型，顶点差 6.6e-12 m）为中心，逐参数低/中/高取值重建 13380 顶点基础人体并测量（详细数值见云数据 <code>s17_anny_ability_tests.json</code>；每参数给出最大顶点位移、8 项尺寸与网格完整性）。</p>
<p><strong>关键实测事实：</strong></p>
<ul>
<li><strong>gender 语义</strong>：Anny 源码 <code>PHENOTYPE_VARIATIONS['gender'] = ['male','female']</code>，且几何实测 <code>gender=0</code> 身高 165.4 cm / 胸围 86.9 / 肩宽 38.3 为男性骨架，<code>gender=1</code> 身高 153.8 cm / 胸围 76.9（但胸廓-下胸围差 14.6 cm，乳腺显著）/ 肩宽 32.1 为女性。旧 v9 <code>DEFAULT_PHENO</code> 写 <code>gender=0.0</code> 实际取到的是<strong>男性端</strong>（这是旧 v9 的隐藏问题之一）；本阶段所有女性实验改用 <code>gender=1.0</code>。</li>
<li><strong>race 权重</strong>：<code>asian/caucasian/african</code> 为归一化权重（模型内部除以三者之和）；旧默认模型（<code>phenotypes='default'</code>，仅暴露 6 个 phenotype）实际等价于三者各 1/3（与 <code>phenotypes='all'</code> + 1/3:1/3:1/3 最大顶点差 6.6e-12 m）。<code>asian=1</code> 相对等权使女性基线由 176.9→167.3 cm、胸围 92.1→87.4、腰围 71.6→67.8、臀围 101.4→95.2。这是 MPFB 的宏目标混合，<strong>不是</strong>亚洲人体测量标定；不能作为民族身份推断依据。</li>
<li><strong>cupsize/firmness 仅在女性 <code>gender=1</code> 激活</strong>：<code>gender=0</code> 时 cupsize 0→1 顶点差 0.0 mm；<code>gender=1</code> 时 cupsize 0→1 使胸围 68.5→87.2 cm（胸厚 17.2→22.5 cm），firmness 最大顶点位移 16.5 mm。这解释了第 16 节在旧默认模型上测得 cupsize 无效的原因。</li>
<li><strong>age</strong> 是形态年龄（newborn→old），女性 young 锚点 2/3 对应 167.3 cm（asian=1）；<code>age=0.5</code> 只有 153.8 cm（过渡段），不是成年点。旧 v9 的 <code>age=0.5</code> + <code>gender=0</code> 组合恰在旧 v9 上得到 165.4 cm，但语义上是男/过渡。</li>
<li><strong>proportions</strong> 0→1：肩宽 43.8→32.9 cm，腿长 85.2→79.4 cm，躯干 62.1→63.6 cm；<strong>height</strong> phenotype 0.5→0.7 使所有围度同比例放大（胸+7.2/腰+5.4/臀+8.1 cm），即 height 不是纯拉伸，与围度强耦合。</li>
<li><strong>local changes</strong>：+0.3 时 254 个中有 221 个最大顶点位移 >1 mm；但对尺寸有显著影响的集中在下表；20 个 <code>measure-*</code> 中 <code>measure-bust/waist/hips/shoulder/thigh</code> 是主控，而 arm/calf/ankle/wrist/neck 等在本阶段 8 项测量里不可见（只影响未测部位）；<code>measure-thigh-circ-incr</code> 对大腿围影响很小而显著改变臀宽（见下表）。</li>
<li>所有扫描参数在 +0.3 时网格均保持 watertight、Euler=2、退化面 0（完整数据见 JSON）。</li>
</ul>
{fig('s17_param_strip_1.webp','param strip 1','关键 phenotype 低/中/高 视觉对照（每格左=正面 右=侧面；同网格同相机）')}
{fig('s17_param_strip_2.webp','param strip 2','cupsize / race / bust / waist local changes 低中高视觉对照')}
{fig('s17_param_strip_3.webp','param strip 3','hips / shoulder / thigh / depth / torso-vert / legs-height local changes 视觉对照')}
<details><summary>展开：phenotype 低/中/高 实测表（最大顶点位移与 8 项尺寸）</summary>
{pheno_table}
</details>
<details><summary>展开：对尺寸影响最大的 25 个 local changes（+0.3）</summary>
{lc_table}
</details>
<details><summary>展开：全部 20 个 measure-* local changes 在 +0.3 的实测</summary>
{measure_lc_table}
</details>
''')

# 17.4
html_parts.append(f'''
<h3 id="s17-4">17.4 可靠三维人体测量模块（任务 17.4）</h3>
<p>新建 <code>scripts/common.py</code> 的精确测量模块（numpy/scipy）与可微代理（PyTorch），不再使用旧版固定高度椭圆近似。基础测量对象为 Anny 基础人体网格（13380 顶点/26756 三角形，排除 helper-hair/tights/skirt/genital/teeth/eyes 等全部附属网格；clad-body 只在交叉核对时使用）。</p>
<p><strong>定义：</strong></p>
<ul>
<li><strong>height</strong>：基础人体网格 z 轴总高度（脚底到头顶），单位 m→×100 cm。</li>
<li><strong>bust</strong>：对 0.680–0.735H 每 0.005H 做 z 平面切割，按网格拓扑连接成闭合截面环，取躯干环（|x中心|&lt;0.04 m 且宽 15–42 cm）中前向最突出（y_min 最小）那一层，测量该环凸包（scipy ConvexHull）周长。避开手臂环：手臂在身前/侧方与躯干分离，按拓扑连通分量自然隔离，不再依赖容易出错的 x 宽度阈值。<strong>并非</strong>单一固定高度。</li>
<li><strong>waist</strong>：0.570–0.660H 内躯干环凸包周长最小值。</li>
<li><strong>hip</strong>：0.470–0.560H 内躯干环凸包周长最大值（当两腿尚未分开时为单环；当腿部环出现时由 x 中心与宽度过滤）。</li>
<li><strong>shoulder_width</strong>：0.82H 全身体表截面的 x 跨度（体表宽近似，非肩峰点卡尺宽）。</li>
<li><strong>thigh</strong>：0.43H 左腿环（x_center&gt;0.02 m）凸包周长（与身高比例固定，使拟合/验收同定义）。</li>
<li><strong>leg_length</strong>：Anny 骨架 <code>upperleg01</code> L/R 尾端（会阴/裆点）z 均值 − 网格脚底 z；<strong>torso_length</strong>：<code>neck01</code> 骨头端 z − 裆点 z。两者来自 Anny 骨架（不是外部测量标准定义）。</li>
<li>宽度/厚度：对应层躯干环的 x 跨度 / y 跨度。</li>
</ul>
<p><strong>可微代理：</strong>优化期使用同一平面切割的边-平面交点（可微），周长用 48 方向支撑函数 logsumexp 积分近似凸包周长（β=1500）；精确验收始终用独立 numpy/scipy 凸包实现，二者不共用代码路径。验证结果：</p>
{meas_table}
{fig('s17_measurement_slices.webp','measurement slices','R_aist_mean_marginals 案例 Method C 的实测胸/腰/臀截面闭合轮廓（比例尺各不相同）')}
<p><strong>对网格分辨率敏感性：</strong>1 次中点细分后最大围度差 {meas['resolution']['max_abs_girth_diff_cm']:.4f} cm。旧版按 x 跨度过滤的实现在细分/高身高时会因环被拆分而出现 16 cm 误差，已改为拓扑连通分量+无闭合桥接，修复后为 0。姿态敏感性：上臂下放/前伸 15° 胸围变化 −0.39/+0.15 cm（因腋下胸壁轮廓随上臂位置略变），臀/腰不受影响；大腿外展 10° 臀围 −2.54 cm（水平截面形状改变，属定义固有敏感性；产品中要求自然 A-pose/自然站姿）。梯度检查：8 组 autograd vs 有限差分中 7 组相对误差 ≤3%，<code>muscle</code> 在 0.5 锚点处因 Anny 插值锚点开关不可微（见 17.5 说明，不用于可微优化核心）。</p>
''')

# 17.5 optimization
html_parts.append('''
<h3 id="s17-5">17.5 人体参数反向优化系统（任务 17.5）</h3>
<p><strong>流程：</strong>接收目标尺寸（任意子集）→ 初始化（C 用 AIST 身高均值映射到 height phenotype；其余按基线）→ Anny 前向（makehuman 拓扑、all phenotype、all local changes）→ 可微代理测量 → 归一化误差损失 + 参数正则 → Adam 优化 → 精确测量验收 → 几何完整性检查（trimesh watertight/Euler/体积/退化面）→ 输出可复现参数向量。</p>
<p><strong>优化参数子集（13 维）：</strong>phenotypes：height, weight, muscle, proportions（bounds 0.05–0.95 / 0.10–0.90 / 0.20–0.80）；local changes：measure-bust-circ-incr、measure-waist-circ-incr、measure-hips-circ-incr、measure-shoulder-dist-incr、measure-thigh-circ-incr（−0.8–1.0），torso-scale-vert-incr、upperlegs-height-incr（−0.6–0.9），torso-scale-depth-incr、hip-scale-depth-incr（−0.8–1.0）。<strong>不</strong>同时释放 254 个 local changes；该子集由 17.3 的灵敏度/耦合扫描选出（其余 241 个或仅影响脸/手/脚/颈，或与主控参数强共线）。</p>
<p><strong>目标函数：</strong>Σ_k w_k (proxy_k − target_k)²，w_k = 1/TOL_k²（TOL 见 17.8）；+ 0.004·Σ lc²（局部形变正则，防止无意义极端局部变化）；+ 0.002·Σ (pheno − center)²；C 额外 +0.002·(weight_phenotype − 0.5)² 作为弱 AIST 先验（仅限制其偏离，不把体重 kg 等同于模型 weight 参数）。所有参数裁剪到 bounds；梯度范数裁剪 5.0。</p>
<p><strong>分阶段：</strong>① height phenotype → ② 围度与 weight/muscle/thigh local changes → ③ 躯干纵向/腿部纵向/深度与 proportions → ④ 全参数联合微调；每阶段 Adam（lr 0.035→0.023），早停：所有已提供目标 proxy 误差 ≤0.35×TOL 且迭代≥8 后。与直接联合优化（单阶段 80 次迭代）的对比见 17.6 / 17.7 表。</p>
<p><strong>失败与边界处理：</strong>不可达目标（如 M8 极端 125/55/130 cm、M9 230 cm）不强行外推、不隐藏失败：输出参数触边界（<code>final_x</code> 可见）与真实残差，并在表格/图片保留。体重：用户 <code>weight_kg</code> 只记录与用于初始化/辅助（本阶段未把其作为拟合目标；因为 weight phenotype 与真实质量没有标定关系，且网格体积×密度 980 kg/m³ 只是几何估算，误差未知；输出仅提供 <code>mass_volume_980_kg_m3</code> 供参考，不宣称拟合真实体重）。</p>
<p><strong>非唯一性：</strong>同一组三围可由不同参数组合达到（例如 torso-scale-depth-incr 与 hip-scale-depth-incr 在腰/臀上的耦合；M2_h168 失败也说明 height 与围度同时固定时存在局部目标冲突）。本系统输出完整参数向量保证可重复，并建议未来用更多用户尺寸（厚度/宽度/腿长/躯干）或照片约束选择解。</p>
''')

# 17.6 compare methods
html_parts.append(f'''
<h3 id="s17-6">17.6 三种人体建模方案对照（任务 17.6）</h3>
<ul>
<li><strong>Baseline A（旧 v9 手工参数映射）：</strong>旧默认模型（<code>gender=0, age=0.5, race=1/3 each</code>）+ v9 五类身材 preset local changes（apple/pear/hourglass/rectangle/inverted 及 bust_up/waist_up/hip_up/base，来自 <code>run_bodies.py</code>）；height phenotype 二分搜索匹配目标身高；按目标三围/身高误差选择最近 preset。旧映射<strong>没有</strong>独立肩宽/大腿/腿长/躯干长度/深度控制，故这些目标基本不可达。用同一测量模块和同一验收标准评估。</li>
<li><strong>Method B：</strong>上述 Anny 可微拟合，初始化在等权 race 女性基线，不使用 Asian 统计先验。</li>
<li><strong>Method C：</strong>Anny 可微拟合，<code>asian=1</code> 女性基线初始化、height 目标映射到 AIST 均值 159.13 cm 附近、加弱 weight phenotype 居中先验；仅使用已核实的 AIST 1991-92 女性边际统计，因此只是一个<strong>部分先验</strong>（无联合分布、无中国数据、非完整标定）。</li>
</ul>
<p>三方案使用相同目标尺寸、相同测量定义（17.4）、相同 A-pose 基础姿态、相同渲染相机视角（Blender workbench 正交正面/侧面/背面/45°）和相同验收方法（精确测量 vs TOL）。以下表为 32 个案例的实际结果：</p>
{method_table}
<p>说明：A 的 <code>elapsed_s</code> 含多次 height 二分和 preset 评估；B/C 为完整可微拟合耗时。<code>C_direct</code> 仅在第一轮设定的 8 个代表案例上运行（见下）。</p>
<p><strong>分阶段 vs 直接联合（8 案例对照子集）：</strong></p>
{direct_table}
<p>结论：直接联合在已收敛的 8 例中更快（平均 8.7 s vs 12.8 s），因为无需经历 4 个阶段重复的 Adam 预热；分阶段在大部分案例上仍达到相近精度且更易解释每个阶段在动什么。两者在困难案例（M2_h168）都受参数子集/边界限制；本阶段保留分阶段作为默认实现（可解释、可检查中间态），并提供直接联合选项。</p>
''')

# 17.7 matrix details
html_parts.append(f'''
<h3 id="s17-7">17.7 完整实验矩阵与多视角实际人体渲染（任务 17.7）</h3>
<p>共执行 <strong>{len(matrix)}</strong> 个案例：受控合成目标 27 个（M1–M8 及不可达 M9）、真实数据参考 3 个（R_*，由 AIST 1991-92 女性边际均值/P25/P50/P75 组合构造，<strong>非真实个体、非联合观测</strong>；已与合成案例分开标注）。每个案例均运行 A / B / C 三方法；8 个案例额外运行 C_direct；共保存 96 个唯一网格、每网格 4 视角（正面/侧面/背面/45°）共 384 张渲染（+31 张 A/B/C 代表性对比构图）。所有案例（含失败）记录于 <code>s17_matrix_summary.json</code> / <code>matrix_results.jsonl</code>。</p>
<p>参数取值依据：受控目标的数值由 17.3 实测可达范围与合理几何约束选在 Anny 可达域边缘内（非编造某真人测量）；真实数据参考案例使用 AIST 公开均值/百分位。每个案例的输入参数、参数来源、初始人体尺寸（B/C 从基线初始化；A 从旧默认模型）、优化后实测尺寸、各绝对误差、迭代次数、收敛状态、耗时、最终参数、4 视角渲染和几何检查结果均可从 <code>s17_matrix_summary.json</code> 逐项追溯。</p>
{case_table}
<p>完整 32 案例表格保留全部误差；<code>s17_matrix_summary.json</code> 与 <code>s17_matrix_results.jsonl</code> 含全部失败记录。失败与不可达案例小结（完整列表见 JSON）：</p>
{fail_table}
<p>共 {fail_full_count} 条未达标记录（A 在很多合成目标上未达标属预期，因为旧映射只有 5 个 preset；B 有 11 个案例未全部达标（21/32）；C 只有 3 个案例未全达标：M2_h168、M8_base_bust_exact_unreachable、M9_absurd_height）。M2_h168（同一身高 168 cm 下目标胸围 84 / 腰 68 / 臀 92）：C 精确胸围 85.91（+1.91 cm 未达 ≤1.5），因 height phenotype 放大胸围而 bust local change 下限 −0.8 不足以抵消；若要进一步达标需扩展参数子集或增加负向胸围控制（留作下阶段）。M8/M9 是刻意选择的不可达/越界目标，如实保留为失败案例。</p>
<p><strong>几何完整性：</strong>{total_geom} 个方法-案例输出全部 watertight={all(r['runs'][m].get('geometry',{}).get('watertight') for r in matrix for m in ['A','B','C'] if r['runs'].get(m))}，Euler=2，退化面 0；<code>mass_volume_980_kg_m3</code> 仅作为体积×假想密度 980 kg/m³ 参考列出，不作为真实体重拟合。所有正面/侧面/背面渲染均来自<strong>同一</strong> 3D 网格。</p>
''')

# visual sheets
html_parts.append('<h3 id="s17-7v">17.7 视觉对照（A 手工映射 / B 无先验 / C AIST 弱先验；颜色仅区分方法）</h3>')
for gi in range(1, 11):
    nm=f's17_group_{gi}.webp'
    if os.path.exists(str(ASSETS/nm)):
        html_parts.append(fig(nm, f'group {gi}', f'矩阵分组 {gi}：每行一个案例；A（黄）/ B（蓝）/ C（棕），每方法 正面+侧面'))
html_parts.append(fig('s17_failures.webp','failures','失败案例保留：M2_h168、M8 unreachable、M9 absurd height 的 Method C 四视角'))
for cid in ['M5_base','M5_bust_plus6','M5_waist_plus6','M5_hip_plus6','M6_shallow','M6_deep']:
    html_parts.append(fig(f's17_case_{cid}.webp', cid, f'{cid}：A（左两图）vs C（右两图）正面/侧面'))

# 17.8 acceptance
html_parts.append(f'''
<h3 id="s17-8">17.8 人体尺寸误差与验收统计（任务 17.8）</h3>
<p>验收目标（工程验证目标，不是医学级人体测量承诺）：身高 ≤0.5 cm；胸/腰/臀 ≤1.5 cm；肩宽 ≤1.0 cm；大腿围/腿长/躯干长度 ≤1.5 cm；深度/宽度目标 ≤2.0 cm。逐项给出达标率、平均/中位/最大绝对误差与未达标案例：</p>
{acc_table}
<p><strong>Method C 汇总：</strong>32 个案例中 29 个全部已提供目标达标（90.6%）；已提供目标总计 138 项中达标 132 项（95.7%）。身高 100%（均值 {stats['C']['height_cm']['mean']} cm，最大 {stats['C']['height_cm']['max']} cm）；胸/腰/臀均值 {stats['C']['bust_cm']['mean']}/{stats['C']['waist_cm']['mean']}/{stats['C']['hip_cm']['mean']} cm；肩宽 100%；大腿围/腿长/躯干 100%；深度/宽度 100%（<code>M9_absurd_height</code> 的胸/臀目标本身是越界参数空间的诚实残差，<code>M8</code> 是刻意不可达）。<strong>Baseline A</strong> 仅 4/32 全部达标（身高 96.9% 达标但围度 46–52%，无肩宽/大腿等控制）；<strong>Method B</strong> 21/32 全部达标（65.6%），主要失败在胸围在部分苹果/倒三角目标偏大 1.6–2.1 cm、以及不可达案例。C 相对 B 的提升来自初始化（asian=1 + AIST 均值高度）和弱先验：在同样的迭代预算下胸围达标率由 57% 提升到 86%（不含刻意不可达案例后更高）。</p>
<p><strong>非唯一性：</strong>同一组三围可由多个不同参数组合达到（例如 M1_a 与 M5_base 目标相近时 final_x 仍有差异，且 torso-scale-depth-incr / hip-scale-depth-incr 同时影响腰臀），系统输出完整可复现参数向量，但不应宣称唯一解；保留额外参数（厚度/宽度/腿长/躯干）和未来照片用于约束。</p>
<p><strong>方法优劣（证据基础）：</strong></p>
<ul>
<li>Baseline A：无需优化、瞬时；但只有 5 个离散 preset、无深度/肩宽/大腿/腿长控制、旧默认模型实际为男性端 sex phenotype，在现代目标上大面积不达标。仅适合作为历史对照/回退。</li>
<li>Method B：不依赖任何亚洲统计，通用；在胸围上多次超过 1.5 cm 容差（多数 +1.6–2.1），需要更多迭代或扩展参数；全部 32 例 watertight、耗时 12.7 s。</li>
<li>Method C：使用公开可得的 AIST 1991-92 女性边际统计做初始化/弱先验，达标率最高（29/32），耗时与 B 持平；但先验仅为日本青年女性单一来源边际，不是中国标定，也不是联合分布；<code>calibration_version</code> 必须如实标为 <code>aist1991-92-female-marginal-prior-v0</code> 而非“完成亚洲标定”。</li>
</ul>
''')

# 17.9 interactive page
html_parts.append(f'''
<h3 id="s17-9">17.9 独立交互式人体建模实验页面（任务 17.9）</h3>
<p>独立本地研究页（<strong>不替换正式网站个人形象页</strong>，未上线正式站）：<code>~/workspace/ai-wardrobe/research/v16-asia-body-fitting/web/</code>，依赖本地 three.js（从项目前端已有 <code>node_modules/three</code> 复制到研究目录 <code>web/vendor/</code>，未新增 npm 依赖、未改项目前端）。</p>
<ul>
<li>左侧输入：身高（必填）与基础参数体重（仅辅助记录，页面明确标注“辅助/初始化”）、胸围、腰围、臀围；高级参数肩宽、大腿围、腿长、躯干长度（虚线框留空=估计值，结果表对未提供项标注“估计”）。</li>
<li>右侧：真实 3D 预览（WebGL 渲染实际拟合网格，顶点与面来自 <code>/api/fit</code>，不是静态图片/预设切换）；可拖拽旋转、滚轮缩放；工具条：正面 / 侧面 / 背面 / 45° / 重置视角；可切换“新拟合模型 / v9 手工映射 / 并排对比”。</li>
<li>底部：逐项目标尺寸、新拟合实测、误差、达标与否、v9 基线实测/误差、迭代次数、拟合耗时、总耗时、优化状态、网格水密性；并列显示最终 Anny 参数向量与缺失估计字段列表。</li>
<li>本地启动：<code>cd ~/workspace/ai-wardrobe/research/v16-asia-body-fitting &amp;&amp; PYTHONPATH=scripts ~/workspace/ai-wardrobe/research/v6-direction/venv/bin/python scripts/research_server.py 8765</code>，浏览器打开 <code>http://127.0.0.1:8765/</code>。页面仅监听 127.0.0.1，不对外暴露；<code>POST /api/fit</code> 每次真实运行 Anny 前向 + 自动微分拟合并返回新网格（实测 10–30 s CPU）；另有预计算示例 <code>web/data/sample_fit.json</code> 供初始打开即展示真实拟合结果（示例参数 160/55/88/69/93/37/51/77/61，C 全部达标，误差最大 0.42 cm）。已通过 HTTP 实测：<code>/</code> 200 text/html、vendor 200 text/javascript、sample 200、<code>POST /api/fit</code> 返回 200 且 all_pass=true。</li>
<li>边界说明：研究页只调用本地拟合引擎，不发送图片/参数到第三方；页面底部注明“基于 Anny 合成网格，不是医学级人体测量；缺失参数为估计值”。</li>
</ul>
<p>独立可打包副本在 <code>assets/interactive_body_research/</code>（含 vendor 与示例数据；实时 POST 拟合需本地研究服务）。本报告部署时仅提供静态示例与截图/说明，不把本地服务上线为正式功能。</p>
''')

# 17.10 photo interface + 17.11 contract
flow_rows_h=[[f"{s['step']}", esc(s['name']), esc(', '.join(s['outputs'])), '已实现' if s.get('implemented') else '仅设计，未实现'] for s in contract['photo_estimation_interface_designed_not_implemented']['data_flow']]
flow_table=table(['步骤','接口','输出字段','状态'], flow_rows_h)
html_parts.append(f'''
<h3 id="s17-10">17.10 为真实照片驱动人体建模预留接口（任务 17.10）</h3>
<blockquote><strong>状态声明：</strong>本阶段未安装任何照片人体重建模型（SHAPY/HMR/SMPLer-X/PIFU/ICON/ECON 等均未安装、未调用），以下仅为接口与数据流设计，<strong>不能标记为已完成功能</strong>。禁止从单张穿宽松衣物照片直接宣称得到真实三围；禁止根据照片外貌推断民族身份。</blockquote>
{flow_table}
<p>五种来源必须区分并随资产保存：①用户真实提供的身体参数（user_provided_actual，权威优先）；②照片估计的身体比例（photo_estimated_proportion，只给肩臀相对比例、腿长/躯干相对比例、正面/侧面轮廓宽度曲线，不给绝对三围）；③人体统计先验（population_prior_weak，目前仅 AIST 1991-92 女性边际，非联合）；④优化生成的几何尺寸（optimized_geometry，来自 Anny 拟合）；⑤用户最终确认参数（user_final_confirmed）。未来照片触发顺序：照片质量检查（模糊/曝光/全身在框/衣物宽松警告/分辨率，未实现）→ 比例/轮廓估计（未实现）→ 用户手动测量表单（已实现后端拟合，未做产品 UI）→ 参数优化（研究引擎已实现）→ 用户预览确认（未实现）。隐私：真实照片在获得用户授权、说明处理政策与保留期、采用 HTTPS + 短期签名 URL 或官方安全上传之前，不得提交第三方 API 或公开静态目录；研究测试素材仅使用公开许可图片。</p>

<h3 id="s17-11">17.11 最终人体资产契约（任务 17.11）</h3>
<p>在 <code>out/avatar_contract_and_photo_interface.json</code> 设计并验证了未来每位用户唯一人体资产的数据契约（仅研究环境 JSON，<strong>未修改生产数据库、未创建迁移</strong>）：</p>
{table(['字段','说明'], [[f'<code>{k}</code>', esc(v['description'] if isinstance(v,dict) and 'description' in v else str(v)[:160])] for k,v in contract['avatar_asset_contract']['required_fields'].items()])}
<p>关键约束：<code>avatar_version</code> 任何参数/照片/标定变更都递增；未来写实形象与虚拟试穿必须绑定同一个 <code>avatar_version</code>；<code>calibration_version</code> 如实标注（当前为 <code>aist1991-92-female-marginal-prior-v0</code> 或未标定 <code>anny-default-uncalibrated</code>）；缺失字段估计值必须标记并允许修正；用户确认前 <code>user_confirmed=false</code> 不得被试穿消费；历史试穿结果保留并标记旧版本。</p>
''')

# 17.12 resources
html_parts.append(f'''
<h3 id="s17-12">17.12 CPU、内存、磁盘与运行耗时；下一阶段照片身份融合方案（任务交付 12/13）</h3>
<ul>
<li><strong>硬件/环境：</strong>WSL2，无 GPU，纯 CPU（torch 2.16.0+cpu，默认 10 线程）；工作全程在 WSL 内部 <code>~/workspace/ai-wardrobe/research/v16-asia-body-fitting/</code>，未占用 Windows C 盘临时目录（C 盘开始时仅 52G 可用）。</li>
<li><strong>磁盘：</strong>研究 venv 复用既有 <code>v6-direction/venv</code>（1.7 GB，未新增安装）；Anny 包 108 MB 未重下；工作区输出：out/ 约 100 MB（其中 renders 约 102 MB 含 436 张 PNG；meshes 12 MB；baseline 18 MB；params 47 MB），assets 约 2.5 MB（含交互页 1.3 MB）。</li>
<li><strong>耗时（实测，CPU）：</strong>Anny 模型首次加载 3–10 s；单次 forward 约 0.05–0.2 s；单次精确测量 0.05–0.8 s；单次 proxy 测量 0.03–0.09 s；单次 proxy 前向+反向 0.10–0.12 s；Method C 单案例 4 阶段平均 12.8 s（25–46 s 含 A 基线/渲染/进程启动），最快 2.2 s（height_waist 直接联合），最慢约 46 s；32 案例矩阵总运行约 30 分钟。</li>
<li><strong>内存：</strong>Anny 模型 + 优化图峰值 RSS 约 0.4–1.0 GB（单进程）；Blender workbench 渲染每张 0.14 s（批量启动 ~2 s）。无 GPU、无大型下载、无新增安装。</li>
<li><strong>可复现测试：</strong><code>scripts/test_all.py</code> 5 项全部通过（确定性顶点、waist 单调、proxy-exact &lt;2.5 cm、网格 watertight、单位一致），结果 <code>out/test_results.json</code>。</li>
<li><strong>下一阶段照片身份融合方案（建议，尚未实施）：</strong>①保持 Anny 参数拟合为几何核心（本阶段 Method C 作为起点）；②未来接入合规照片估计仅提供比例约束（肩/臀相对宽、腿/躯干相对长、正面/侧面轮廓曲线），作为拟合目标或正则而非绝对三围；③尝试用用户提供的实测身高/三围作为强约束修正照片估计；④写实个人形象仍须单独通过“同一人物多套服装”视觉验收，且不得用照片估计推断民族；⑤任何照片估计模型安装前需单独评估许可（多数研究模型依赖非商用 SMPL 或需申请许可）与算力/内存。</li>
</ul>
''')

# 17.13 code/tests/results/git
html_parts.append(f'''
<h3 id="s17-13">17.13 代码、测试、结果文件与 Git 提交清单（任务交付 14）</h3>
<p>研究工作区（WSL，本地，不随网站部署）：<code>~/workspace/ai-wardrobe/research/v16-asia-body-fitting/</code></p>
<ul>
<li><code>scripts/common.py</code>：Anny 加载、精确测量模块（拓扑截面环凸包）、可微代理测量。</li>
<li><code>scripts/test_params.py</code> → <code>out/params/anny_ability_tests.json</code>：17.3 低/中/高参数能力扫描（11 phenotype + 254 local changes）。</li>
<li><code>scripts/validate_measurement.py</code> → <code>out/measurement/measurement_validation.json</code>：17.4 重复性/分辨率/姿态/单位/代理一致/梯度/与 clad-body 交叉核对。</li>
<li><code>scripts/fit.py</code>：17.5 可微分阶段/联合拟合引擎与 Baseline A；<code>scripts/run_matrix.py</code> → <code>out/matrix/matrix_results.jsonl</code>、<code>matrix_summary.json</code>、<code>acceptance_stats.json</code>、<code>meshes/</code>、<code>renders/</code>：17.6/17.7 32 案例矩阵。</li>
<li><code>scripts/render_blender.py</code>：Blender 4.5.9 workbench 正交多视角渲染（240×360 / 360×540）；<code>scripts/build_data.py</code>：17.2 数据归档；<code>scripts/build_assets.py</code>：报告图合成；<code>scripts/append_section17.py</code>：报告追加。</li>
<li><code>scripts/research_server.py</code> + <code>web/</code>：17.9 本地研究交互页（127.0.0.1:8765）。</li>
<li><code>scripts/test_all.py</code> → <code>out/test_results.json</code>：5 项最小可复现测试（全部通过）。</li>
<li><code>out/avatar_contract_and_photo_interface.json</code>：17.10/17.11 接口与资产契约设计。</li>
<li><code>out/baseline/baseline_record.json</code>：Git HEAD、依赖版本、61 个 v9 资产与 24 个 Anny 模型文件哈希、旧 v9 网格哈希、磁盘记录。</li>
</ul>
<p>仓库提交（仅 <code>origin/mvp/two-day</code>，未推送 main）：<code>docs(reports): add Asian female parametric body calibration and fitting experiments (section 17)</code>（报告 HTML/Markdown、云数据副本、s17_* 图片与 CHANGELOG）；详见文末提交信息与部署版本。</p>
<p><strong>边界复核：</strong>新增付费 API 调用 0 次；PiAPI 余额保持 $3.171；剩余正式集成测试预算 $0.12 未动；未安装大型依赖/未下载大模型权重；未修改生产数据库；未修改正式网站业务逻辑；<code>TRYON_ENABLED = false</code>；未推送 main；旧版已验收人体资产未改动。</p>
''')

HTML_SECTION = '\n'.join(p for p in html_parts if p)
(ROOT/'out'/'section17.html').write_text(HTML_SECTION, encoding='utf-8')

# Markdown section
md = []
md.append('## 17. 亚洲女性参数化人体标定与个性化三维人体建模验证（2026-12-23）\n')
md.append('> 本轮建立可运行、可测量、可重复的个性化三维人体建模系统。新增付费 API 调用 0 次；未修改生产数据库/正式网站业务逻辑；TRYON_ENABLED=false；未推送 main。所有结论为 Anny 合成网格的工程验证，非医学级人体测量承诺。\n')
md.append('### 17.1 基线\n')
md.append(f"- Git HEAD `{baseline['git_head'][:12]}` 分支 `{baseline['branch']}` 干净；Anny 0.6.2 / clad-body 0.6.1 / torch {baseline['versions']['torch']}；v9 资产 {len(baseline['v9_assets'])} 文件哈希见 `s17_baseline_record.json`；工作区 `~/workspace/ai-wardrobe/research/v16-asia-body-fitting/`。\n")
md.append('### 17.2 数据与字段字典\n')
md.append('实际取得 AIST 1991-92 女性 18–29 岁边际统计（GIF 表 123 张）。未取得 GB/T 10000-2023 / Size Korea（401 未登录）等。\n')
md.append(aist_table_md + '\n')
md.append(dict_table_md + '\n')
md.append(access_table_md + '\n')
md.append('### 17.3 Anny 参数能力\n')
md.append('- gender: 0=male 1=female（实测）。旧 v9 DEFAULT_PHENO gender=0 实际为男性端。\n- race 为归一化权重；旧 default 模型等价 1/3 each。cupsize/firmness 仅在 gender=1 生效（0→1 胸围 68.5→87.2 cm）。\n- local changes +0.3 时 221/254 顶点位移>1 mm；尺寸主控见下表。\n')
md.append(lc_table_md + '\n')
md.append(measure_lc_table_md + '\n')
md.append('### 17.4 测量验证\n')
md.append(meas_table_md + '\n')
md.append('### 17.5–17.7 拟合、方法对照与矩阵\n')
md.append(method_table_md + '\n')
md.append(case_table_md + '\n')
md.append('直接联合 vs 分阶段（8 案例）：\n\n' + direct_table_md + '\n')
md.append('### 17.8 验收统计\n')
md.append(acc_table_md + '\n')
md.append('### 17.9–17.11 交互页、照片接口与资产契约\n')
md.append('本地研究页 `web/`（three.js 真实 3D 拟合网格 + A/C 对比 + 参数输入 + 实时拟合 API）：`scripts/research_server.py 8765`。照片估计与资产契约仅设计（`out/avatar_contract_and_photo_interface.json`），未实现照片估计、未改生产数据库。\n')
md.append('### 17.12–17.13 资源、复现与提交\n')
md.append('CPU 无 GPU；单案例 Method C 平均 12.8 s；32 案例约 30 分钟；`scripts/test_all.py` 5 项通过。\n')
(ROOT/'out'/'section17.md').write_text('\n'.join(md), encoding='utf-8')
print('section HTML chars', len(HTML_SECTION), 'MD chars', len('\n'.join(md)))
