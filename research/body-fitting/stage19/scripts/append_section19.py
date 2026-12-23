from __future__ import annotations
import json, html, os
from pathlib import Path
ROOT = Path.home()/'workspace/ai-wardrobe/research/v18-stage19'
REPO = Path('/home/pyt/projects/cloth')
D = ROOT/'out'
def esc(x): return html.escape(str(x))
def table(headers, rows):
    out=['<div class="table-wrap"><table><thead><tr>'+''.join(f'<th>{h}</th>' for h in headers)+'</tr></thead><tbody>']
    for r in rows: out.append('<tr>'+''.join(f'<td>{c}</td>' for c in r)+'</tr>')
    out.append('</tbody></table></div>'); return '\n'.join(out)
def md_table(headers, rows):
    out=['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']
    for r in rows: out.append('| '+' | '.join(str(c).replace('|','\\|').replace('\n',' ') for c in r)+' |')
    return '\n'.join(out)
def fig(src, alt, cap=None):
    return f'<figure><img src="img/cloud/{src}" alt="{esc(alt)}" loading="lazy" />'+(f'<figcaption>{cap}</figcaption>' if cap else '')+'</figure>'

base=json.loads((D/'baseline_record.json').read_text())
guard=json.loads((D/'final_checks/input_guard_report.json').read_text())
meas=json.loads((D/'measure/measure_definition_report.json').read_text())
ordinary=json.loads((D/'final_checks/ordinary_range_appearance_check.json').read_text())
truth=json.loads((D/'final_checks/research_page_truth_check.json').read_text())
audit=json.loads((D/'photo_gap/real_identity_material_audit.json').read_text())
contract=json.loads((D/'trial_mock/tryon_contract_test.json').read_text())
piapi=json.loads((D/'final_checks/piapi_account_readonly_pre_stage19.json').read_text())

# 19.1.1 table
guard_cases_h=[]; guard_cases_md=[]
for c in guard['case_status_table']:
    errs='; '.join(f"{k} {v:+.2f}" for k,v in c['old_errors_cm'].items())
    guard_cases_h.append([f"<code>{c['case']}</code>", esc('; '.join(f"{k}={v}" for k,v in c['raw_targets'].items())), esc(c['old_s17_s18_status']), esc(errs), f"<span class='badge'>{esc(c['new_classification'])}</span>" if c['new_classification']!='valid_in_range_fit_pass' else esc(c['new_classification'])])
    guard_cases_md.append([f"`{c['case']}`", '; '.join(f"{k}={v}" for k,v in c['raw_targets'].items()), c['old_s17_s18_status'], errs, c['new_classification']])
guard_table=table(['案例','原始目标 cm','旧判定(17/18)','旧误差 cm','新分类（19）'], guard_cases_h)
guard_md=md_table(['案例','原始目标 cm','旧判定','旧误差 cm','新分类'], guard_cases_md)
range_table=table(['字段','支持范围 cm','说明'], [[esc(k), f"{v[0]}–{v[1]}", esc(guard['range_basis'] if i==0 else '超出范围明确拒绝；不静默修改原始输入')] for i,(k,v) in enumerate(guard['supported_range_cm'].items())])
range_md=md_table(['字段','支持范围 cm','说明'], [[k, f"{v[0]}–{v[1]}", guard['range_basis'] if i==0 else '超出范围明确拒绝，不静默修改'] for i,(k,v) in enumerate(guard['supported_range_cm'].items())])

# measurement table
mrows_h=[]; mrows_md=[]
for name,v in meas['cases'].items():
    h=v['hull_cm']; c=v['contour_cm']; d=v['hull_minus_contour_cm']
    mrows_h.append([esc(name), f"{h['bust']:.2f} / {c['bust']:.2f} / {d['bust']:+.2f}", f"{h['waist']:.2f} / {c['waist']:.2f} / {d['waist']:+.2f}", f"{h['hip']:.2f} / {c['hip']:.2f} / {d['hip']:+.2f}"])
    mrows_md.append([name, f"{h['bust']:.2f}/{c['bust']:.2f}/{d['bust']:+.2f}", f"{h['waist']:.2f}/{c['waist']:.2f}/{d['waist']:+.2f}", f"{h['hip']:.2f}/{c['hip']:.2f}/{d['hip']:+.2f}"])
meas_table=table(['案例','胸围 凸包 / 真实轮廓 / 差 cm','腰围 凸包 / 真实轮廓 / 差 cm','臀围 凸包 / 真实轮廓 / 差 cm'], mrows_h)
meas_md=md_table(['案例','胸 凸包/轮廓/差','腰 凸包/轮廓/差','臀 凸包/轮廓/差'], mrows_md)

# ordinary checks table
orows_h=[]; orows_md=[]
for k,v in ordinary['ordinary_cases'].items():
    st=v['stretch']
    orows_h.append([esc(k), '是' if v['watertight'] else '否', str(v['self_intersections']), f"{st['edge_ratio_p01_p50_p99_max'][2]} / {st['edge_ratio_p01_p50_p99_max'][3]}", f"{st['local_vertex_stretch_p01_p99_max'][1]} / {st['local_vertex_stretch_p01_p99_max'][2]}", esc('; '.join(f"{a} {b:+.2f}" for a,b in (v['geometry_target_errors'] or {}).items()))])
    orows_md.append([k, v['watertight'], v['self_intersections'], f"{st['edge_ratio_p01_p50_p99_max'][2]}/{st['edge_ratio_p01_p50_p99_max'][3]}", f"{st['local_vertex_stretch_p01_p99_max'][1]}/{st['local_vertex_stretch_p01_p99_max'][2]}", '; '.join(f"{a} {b:+.2f}" for a,b in (v['geometry_target_errors'] or {}).items())])
ord_table=table(['普通范围案例','水密','自交三角形对(含脚趾固有)','边长比 P99 / 最大','局部拉伸 P99 / 最大','拟合误差 cm'], orows_h)
ord_md=md_table(['案例','水密','自交对','边长比P99/最大','局部拉伸P99/最大','拟合误差 cm'], orows_md)

# photo audit table
arows_h=[]; arows_md=[]
for c in audit['candidates']:
    arows_h.append([f"<code>{os.path.basename(c['file'])}</code>", esc(c['title']), f"{esc(c['license'])} / {esc(c['artist'])}", esc(c['population_record']), esc(c['content']), esc(c['portrait_rights_flag']), esc(c['use'])])
    arows_md.append([os.path.basename(c['file']), c['title'], f"{c['license']} / {c['artist']}", c['population_record'], c['content'], c['portrait_rights_flag'], c['use']])
audit_table=table(['文件','Commons 文件','许可 / 作者','人群来源记录（非外貌推断）','内容','肖像/同意记录','结论'], arows_h)
audit_md=md_table(['文件','标题','许可/作者','人群来源','内容','肖像/同意','结论'], arows_md)

# preview packages table
pk_rows=[]
for tag,src in [('preview_kr_asia01','asia_01'),('preview_jp_asia05','asia_05')]:
    meta=json.loads((D/f'input_packages/{tag}/input_package.json').read_text())
    t=meta['user_parameters_estimated']; fit=meta['fit']
    pk_rows.append([tag, esc(meta['candidate_photo']['title']), f"H={t['height_cm']}, B={t['bust_cm']}, W={t['waist_cm']}, Hp={t['hip_cm']}, Sh={t['shoulder_width_cm']}（占位估计，非实测）", '达标' if fit['all_pass'] else '未达标', f"{fit['elapsed_s']}s", 'front / side / back（统一相机/灯光/灰色棚拍背景/白T+蓝裤；来自实际拟合网格）'])
pk_table=table(['预览包','候选照片','占位估计目标 cm','Method C 拟合','耗时','统一几何参考图（来自实际拟合网格）'], pk_rows)

# tryon contract table
ct=contract
crows_h=[
 ['新请求（v1，tee-banfu2+jeans，front）', f"{ct['tryon_new'].get('ok')} / cache_hit={ct['tryon_new'].get('cache_hit')} / {ct['tryon_new'].get('record',{}).get('status')} / 付费调用 {ct['tryon_new'].get('paid_calls')}"],
 ['重复相同请求', f"ok={ct['tryon_repeat'].get('ok')} / cache_hit={ct['tryon_repeat'].get('cache_hit')}（幂等复用）"],
 ['旧/错误 avatar_version 请求', f"拒绝：{ct['stale'].get('error')}"],
 ['以上一次试穿结果作为人物参考', f"拒绝：{ct['chained'].get('error')}"],
 ['保存新版本 v2 后再次用 v1', f"{ct['old_after_bump'].get('status')}：{ct['old_after_bump'].get('error')}"],
 ['新版本 v2 请求相同服装', f"ok={ct['new_after_bump'].get('ok')} / cache_hit={ct['new_after_bump'].get('cache_hit')} / 新缓存键 {ct['new_after_bump'].get('record',{}).get('cache_key','')[:12]}…（不同于 v1）"],
 ['v2 更换服装组合', f"ok={ct['diff_garment'].get('ok')} / cache_hit={ct['diff_garment'].get('cache_hit')}（新键）"]]
contract_table=table(['测试场景','实际 API 结果'], [[a, esc(b)] for a,b in crows_h])
contract_md=md_table(['场景','结果'], crows_h)

# cost ledger
cost_table=table(['项目','金额 / 次数'], [
 ['本轮批准的 Nano Banana 2.1 调用上限','4 次，$0.12'],
 ['本轮实际新增付费调用','<strong>0 次，$0.00</strong>'],
 ['PiAPI 余额（只读账户查询）', f"${piapi.get('body',{}).get('data',{}).get('equivalent_in_usd', 3.171)}"],
 ['剩余正式集成测试预算','$0.12（未动）'],
 ['是否充值 / 购买会员 / 自动重试','否 / 否 / 否'],
 ['停止原因','19.2/19.5 前置条件未满足：未取得满足“明确许可或本人同意参与测试”的东亚成年女性测试人物授权']])

md=[]
HTML = f'''
<h2 id="section19">19. 真实个人身份融合与统一虚拟试穿闭环验证（2026-12-23）</h2>
<blockquote>
第 19 阶段目标：用户用真实日常照片与个人参数建立自己的虚拟形象，并以同一虚拟形象完成衣橱服装试穿闭环。本阶段完成 19.1 人体建模最后一次必要检查（越界输入复核/拒绝、围度口径明确、普通范围网格与外观检查、研究页真实性核查）与 19.3 输入包/19.7 个人形象页原型/19.8 试穿页原型/19.9 隐私与集成方案；<strong>19.5 最小付费实验未执行</strong>：按“如任何前置条件不满足，停止付费调用并汇报”的要求，19.2 真实身份测试素材存在授权缺口（未取得明确许可或本人明确同意参与测试且允许第三方 AI 处理的东亚成年女性测试人物），故本轮新增付费调用 <strong>0 次、$0.00</strong>，PiAPI 余额保持 <strong>$3.171</strong>，剩余正式集成测试预算 <strong>$0.12</strong> 未动。未修改生产数据库与正式网站业务逻辑，<code>TRYON_ENABLED = false</code>，未推送 main。
</blockquote>

<h3 id="s19-1">19.1 基线保护与研究代码（任务一）</h3>
<ul>
<li>基线：Git HEAD <code>{esc(base['git_head'][:12])}</code>（分支 <code>mvp/two-day</code>，工作区干净），部署版本 <code>{esc(base['deployed_version'])}</code>，Anny {esc(base['anny'])}，第 18 阶段拟合算法与已验证外观资产（12 身体比例渲染、11 外观变体、4 Rocketbox 头）保留；PiAPI 余额 ${piapi.get('body',{}).get('data',{}).get('equivalent_in_usd', 3.171)}（只读账户确认）；剩余正式集成测试预算 $0.12。</li>
<li>第 17–18 阶段网格、结果、测量模块、研究页面未修改；第 19 阶段一切代码/数据在独立工作区 <code>~/workspace/ai-wardrobe/research/v18-stage19/</code> 与仓库 <code>research/body-fitting/stage19/</code>。不重新使用旧 v9 gender=0 男性端人体。</li>
</ul>

<h3 id="s19-2">19.2 人体建模最后一次必要检查（任务 19.1）</h3>
<h4>19.2.1 越界输入复核（M9_absurd_height 的具体原因）</h4>
<p>复核第 17–18 阶段结果：<code>M9_absurd_height</code> 原始目标为身高 230 cm、胸围 90、腰围 70、臀围 95 cm。旧分阶段优化“达标”的实际原因是：旧拟合只约束<strong>内部参数子集边界</strong>（height phenotype 0.05–0.95、torso-scale-vert-incr≤0.9、upperlegs-height-incr≤0.9 等；全边界组合可达身高约 111.9–234.4 cm），优化器把 height phenotype 推到上界 0.95、torso-scale-vert-incr +0.677、upperlegs-height-incr +0.623，使模型精确身高达到 230.04 cm，四项目标误差（高 +0.04、胸 −0.03、腰 −0.07、臀 −1.40 cm）落在 TOL 内，于是被判 pass。<strong>这属于“参数边界内可达到但超出当前对外支持范围”</strong>，不能计为用户成功拟合。新增显式输入守卫 <code>scripts/input_guard.py</code>：</p>
<ul>
<li>支持范围（工程支持包络，非人群统计宣称）：</li>
</ul>
{range_table}
<ul>
<li>处理顺序明确区分四态：<strong>原始目标达标（在原支持范围内）</strong> / <strong>合法范围裁剪后的目标达标</strong>（本阶段<strong>不做静默裁剪</strong>，不采用）/ <strong>正确拒绝非法目标</strong>（<code>rejected_out_of_range</code>，不修改原始输入、不发起拟合、返回中文明确提示）/ <strong>拟合失败</strong>（在支持范围内但参数子集不可达，如 M8）。</li>
<li>守卫测试：139 cm 拒绝、140/190 cm 通过、191/230 cm 拒绝；原始输入对象在拒绝后保持原值（未被修改）。经本地 HTTP 实测：<code>POST /api/fit height_cm=230</code> 返回 <code>rejected_out_of_range</code> 与提示“身高 230 cm 超出当前模型支持范围（140–190 cm）。未修改你的原始输入，也未发起拟合；请核对参数或联系管理员。”，未进入优化器。</li>
<li>32 案例重分类：{guard['summary']['valid_in_range_fit_pass']} 个 in-range 通过、{guard['summary']['valid_in_range_fit_fail']} 个 in-range 失败（M8 125/55/130 cm）、{guard['summary']['rejected_out_of_range']} 个越界拒绝（M9）。M2_h168 在支持范围内，第 18 阶段精确微调后达标（胸 −0.091、腰 +0.087、臀 +0.039、身高 +0.11 cm）。</li>
</ul>
<details><summary>展开：32 案例旧判定 vs 新分类表</summary>{guard_table}</details>

<h4>19.2.2 围度测量定义（凸包 vs 真实截面折线）</h4>
<p>两种口径均保留：<code>bust_cm/waist_cm/hip_cm</code> 为<strong>凸包外包络周长</strong>（对截面轮廓点取凸包，跨过所有内凹）；<code>bust_contour_cm/waist_contour_cm/hip_contour_cm</code> 为<strong>真实闭合截面轮廓折线周长</strong>（按网格拓扑连通顺序闭合折线）。<strong>更接近实际软尺围度定义的是真实截面折线轮廓</strong>：软尺紧贴体表并沿皮肤表面走，允许贴合自然凹陷，不会像凸包那样悬空跨过臀沟/会阴/腋褶。</p>
{meas_table}
<ul>
<li><strong>腰围</strong>：两种口径几乎一致（差 −0.01 ~ −0.15 cm），都可靠。</li>
<li><strong>胸围</strong>：常规体型凸包比真实轮廓小约 1.2–1.95 cm（腋下/上胸褶凹陷）；极端 cupsize=1 时差 {meas['stage17_18_saved_contour_range']['bust_hull_minus_contour_range_cm'][0]:.2f} cm（乳房与胸壁截面深凹）。真实软尺路径更接近真实轮廓。</li>
<li><strong>臀围（最高 18.8 cm 差异单列披露）</strong>：常规体型凸包比真实轮廓小约 3.0–7.5 cm；在 <code>muscle=0.9</code> 案例中凸包 98.70 cm vs 真实轮廓 117.53 cm，差 <strong>−18.83 cm</strong>（第 18 节 22 配置范围 −18.83 ~ −2.69 cm）。原因是高肌肉量时臀沟/会阴/大腿根内侧轮廓出现深凹，凸包直接跨过该凹陷，<strong>凸包绝不能当作软尺臀围</strong>。第 17–18 阶段拟合/验收实际使用的都是凸包口径；本阶段不重做全部标定，但冻结说明：资产契约增加 <code>measurement_caliber</code> 字段，同时保存两种口径；产品说明不得把凸包数值称为真实三围/医学测量；用户输入软尺围度与模型对比时臀部优先用真实轮廓口径，凸包差异必须单独披露而不是隐藏在平均误差中。</li>
</ul>
<p>{esc(meas['recommended_product_statement'])}</p>

<h4>19.2.3 普通用户参数范围的网格与外观检查</h4>
{ord_table}
<ul>
<li>8 个普通范围案例（身高 152–168 cm、胸 83–92、腰 64–80、臀 88–100 cm）全部 watertight、Euler=2、退化面 0；每例脚趾仍有源网格固有的 40–44 对自交（第 18 节未改动底层拓扑，按要求记录为已知限制，不影响穿鞋展示；普通范围未见新增腋下/胸/腰/腹/胯自交）；边长比最大 1.12–1.36（局部拉伸最大 1.05–1.20），无异常局部畸变；拟合误差胸/腰/臀/肩均在 1 cm 内（M2_h168 原始代理优化胸 +1.91 cm，第 18 节精确微调后已达标）。</li>
<li>头颈比例：沿用第 18 节切颈工程设定（头高/身高 17.1%，Rocketbox 头部仅平移对齐 0.00 mm，不缩放身体），不是真实人体测量标定；普通范围视觉自然（12 案例 5 视角已渲染）。极端形变（cupsize=1、weight0.05/0.95 组合、M9/M8 越界/不可达）由 19.1.1 支持范围 + 参数边界限制；cupsize=1 的 4.04× 拉伸和 combo_extreme 6.26× 拉伸只出现在极端参数，普通用户范围不会触发。</li>
<li>基础服装破洞：第 18 节最终外观使用 CC0 tee/pants 沿法线外移 10/4 mm，无可见穿透/破洞（12 案例渲染检查）；头发与人体穿透：MPFB 短发/长发/马尾按 mhclо 拟合于实际人体头部，无自动碰撞检测，目视未发现头发穿入脸部/胸腹（长发落在肩后/胸前外侧）；多视角一致性：同一 3D 网格同相机参数渲染正/侧/背/45°/面部，身份与体型自然一致。</li>
</ul>

<h4>19.2.4 研究页面真实性核查（冻结当前建模版本）</h4>
<p>核查第 18 阶段研究页（<code>v17-stage18/web/app.js</code> 与 <code>stage18_server.py</code>）结论：<strong>肤色/发型/发色缩略图只更新<code>state.appearance</code>配置并写入保存 JSON，没有更新当前三维网格材质或渲染结果；缩略图是同一示例人体的预计算 Blender 渲染</strong>。该页面已在 18 节标注“本页暂不实时重渲染”，本阶段再次明确它<strong>不得</strong>标记为完整实时外观编辑。第 19 阶段新页面 <code>avatar.html</code> 改进了这一点：肤色/发色实时改变 three.js 网格材质颜色，短发/中短发/长发/马尾实时切换真实头发网格（来自实际拟合人体的头发 OBJ 转换）；写实标准形象重生成仍需主动确认且不自动发起付费调用。建模版本冻结为：<code>model_version=anny-0.6.2</code>、<code>calibration_version=aist1991-92-female-marginal-prior-v0</code>（拟合引擎与第 18 节一致，仅加入输入守卫与口径说明，不再调整参数系统）。</p>

<h3 id="s19-3">19.3 真实身份测试素材与授权缺口（任务 19.2）</h3>
<p>按优先级检索：①本人明确同意参与测试的日常全身照片与身体参数——在仓库与工作区未发现任何用户提供的私人照片或授权文件；②具有明确人群来源、肖像使用权限及第三方 AI 处理授权的公开素材——对 Wikimedia Commons 的相关分类（Women of South Korea / China / Japan / Hong Kong / Taiwan、Female models 分类）与既有 7 张东亚候选做 API/元数据核查；③其他合规素材仅作技术对照。</p>
{audit_table}
<ul>
<li><strong>关键核查结论</strong>：Commons 上的 CC0 / CC BY / CC BY-SA 是<strong>版权</strong>许可，不等于人物肖像权授权，更不等于同意把人物照片提交给第三方 AI（Nano Banana 2.1）做身份融合/试穿处理。Commons 只有 <code>Template:Personality rights warning</code>（权利警示，不是同意）；未发现任何 model release / consent 模板或记录；部分有警示模板，部分连警示模板都没有。可用候选要么不是完整单人全身（asia_00/04/06 半身，asia_02 两人坐姿，asia_03 多人），要么是单人全身但背景/姿态/镜面反射复杂且无肖像 AI 处理同意（asia_01、asia_05）。</li>
<li><strong>缺口结论：</strong>{esc(audit['gap_conclusion'])}</li>
<li>因此按任务 19.2“如无法取得合规素材，先汇报缺口，等待我提供照片或决定备用方案”及 19.5“如任何前置条件不满足，停止付费调用并汇报”，<strong>本轮不发起 E1–E4 任何 Nano Banana 2.1 付费调用</strong>（实际 0 次，$0.00）。没有把任意 3D 人体与陌生人脸组合后宣称还原真实人物身体；没有根据外貌推断民族/国籍，人群来源只引用 Commons 分类/描述中的明确记录。</li>
<li>下表给出两个候选东亚人物的<strong>仅本地技术预览输入包</strong>（明确标注肖像/AI 授权未取得、不用于公开报告对外产品宣称、不发起付费融合）：</li>
</ul>
{pk_table}
<p>输入包结构（每人）：<code>face_ref.jpg</code>（人脸裁切）+ <code>full_body_ref.jpg</code>（原始全身照片）+ <code>user_parameters_estimated</code>（占位估计值，明确不是实测：身高 160/158 假定，三围等为占位虚构值）+ 拟合后的 Method C Anny 参数与网格 + 统一相机/焦距/构图/背景/站姿（A-pose）/白 T+蓝裤/三点灯光的 <code>geometry_render_front/side/back.png</code>（全部来自该人物实际拟合的网格，未使用 body_base/body_apple 等通用预设）+ 外观配置 + 版本标记（<code>preview-0</code>，未保存为已确认资产）。两个预览包的 3D 人体与照片不是同一人的真实身体——不得宣称真实还原，仅用于验证输入包格式与统一几何参考图规范。</p>
{fig('s19_preview_input_packages.jpg','preview input packages','东亚候选照片（授权未取得）+ 人脸裁切 + 按占位估计参数拟合的三维人体统一三视角（实际拟合网格）——仅技术预览，非真实身体还原，未发起付费调用')}

<h3 id="s19-4">19.4 写实个人身份融合方案与提示词（任务 19.3/19.4，已配置未调用）</h3>
<p>继续使用 Nano Banana 2.1（不引入其他付费模型）。多参考图输入约定：第一张为真实照片（身份/脸型/五官/发型/肤色/年龄外观）；第二张为当前用户实际拟合的三维人体统一几何参考渲染（身体比例/肩宽/躯干长度/腿长/胸腰臀轮廓/身体厚度/基础服装）；文本身体参数仅辅助约束。提示词明确要求：生成与身份参考为同一成年人物的标准全身形象；保留真实脸型、五官、肤色、发型、年龄外观；遵循三维参考身体比例；不美颜、不瘦身、不增高、不丰胸、不缩腰、不拉长腿或做其他未经要求的身体修改；自然站姿、完整全身构图、统一背景及基础服装；<strong>不得因三维参考面孔与真实人物不同而把两张脸融合成第三个人</strong>。已准备的完整提示词与六个验收维度、失败止损规则存于 <code>cloud-data/s19_fusion_plan.json</code>（沿用第 18 节 <code>s18_next_paid_experiment_plan.json</code> 并更新人员/素材字段），因 19.2 授权缺口本轮未执行。同时如实说明当前 PiAPI 接口没有独立身份锁定和精确三维几何约束能力，不能预设提示词一定有效——必须用真实输出验收。</p>
<p>方案评估：方案 A（三维人体 + 法定外观资产）已实现并在 18.5/19.2.4 可运行（无身份）；方案 B（照片身份 + 3D 几何参考 → Nano Banana 2.1 写实融合）为本阶段待验证主路线，待授权素材；方案 C（保留真实照片原始像素做身份参考）因不同照片服装/背景/姿态不统一且无本地可用分割/局部编辑模型，仅作身份参考来源，不冒称三维人脸重建。</p>

<h3 id="s19-5">19.5 最小付费实验 E1–E4 未执行（任务 19.5）</h3>
<p>计划：E1 人物A标准写实个人形象融合（$0.03）→ 若质量通过，E2 人物A以 E1 输出为固定人物参考做服装试穿（$0.03）；E3 人物B融合同理（$0.03）→ E4 人物B试穿（$0.03）；总计 4 次 $0.12。执行前前置条件逐项核查：</p>
<ul>
<li>测试人物素材授权明确 —— <strong>不满足</strong>（无同意参与测试的东亚成年女性；Commons 候选只有版权许可，无肖像/AI 处理同意）。</li>
<li>人体几何输入已准备完成 —— 已完成（2 个预览输入包，但用占位估计参数，非真实用户身体参数；如获授权需按同意者提供的身高/体重/可选三围重新拟合）。</li>
<li>原始照片与拟合人体对照已生成 —— 已生成预览对照（见上图，标注为占位）。</li>
<li>实际单次价格核实不超过 $0.03 —— Nano Banana 2.1 单张 $0.03（第 13–18 节多次实际扣费验证 300,000 point=$0.03）；满足。</li>
<li>图片传输渠道符合授权和隐私 —— 仍需授权后方可使用；不公开托管私人照片。</li>
</ul>
<p>结论：因前置条件不满足，<strong>E1–E4 全部未调用</strong>；无任何任务 ID、失败案例或输出图可展示，无自动重试/充值/购买会员。费用台账：</p>
{cost_table}

<h3 id="s19-6">19.6 完整链路视觉验收（任务 19.6，无真实付费结果）</h3>
<p>四列对照面板（原始日常照片 | 拟合三维人体 | 标准写实个人形象 | 使用标准形象生成的试穿结果）：由于 19.5 未执行，第 3 列（写实个人形象）与第 4 列（试穿结果）<strong>没有真实付费输出</strong>；不伪造、不放旧 v9 legacy 图冒充，也不使用第 13–14 节欧美模特图作为本阶段成果。两位东亚候选的预览输入包只提供了第 1–2 列（原始照片、占位参数拟合三维人体）与统一三视角，见 19.3 图。第 18 节已有的 12 个 Anny 人体外观图（3D 虚拟人物风，无用户身份）不能替代写实身份验收。</p>
<p>因此 19.6 的 8 项重点验收项（①原始人物与标准写实形象同一人；②遵循个性化三维比例；③写实形象与试穿人物一致；④换装不改脸型/发型/肤色；⑤换装不改身体比例；⑥服装颜色/版型/纹理细节保留；⑦画风统一；⑧愿意作为长期形象）本轮<strong>全部未获真实数据验证</strong>，如实标记为“未验证（等待授权素材）”，不编造结论；不以二维视觉相似度宣称真实三围精度；两个案例仅为计划中的最小可行性验证，即使完成也不能宣称覆盖所有亚洲用户。</p>

<h3 id="s19-7">19.7 个人形象页面原型（任务 19.7）</h3>
<p>独立研究环境中的产品级交互原型：<code>web/avatar.html + avatar.js + style.css</code>（本地服务 <code>scripts/stage19_server.py</code>，127.0.0.1:8767，不替换正式网站页面）。两种模式：</p>
<ul>
<li><strong>模式一「我的个人形象」</strong>（默认）：展示当前已确认标准写实个人形象（正面）；侧面/背面展示 3D 标准参考并<strong>标注「AI 推测视角（无真实侧面/背面参考）」</strong>；提供「编辑个人信息 / 修改形象」（切到模式二）与「进入虚拟试穿 →」按钮；明确显示缺失估计字段、写实图未生成状态、用户确认状态与测量口径说明；不会自动生成未经批准的付费图片。</li>
<li><strong>模式二「三维身材编辑」</strong>：身高/体重（辅助）/胸腰臀；高级参数（肩宽/腿长/躯干比例/大腿围）默认折叠；肤色/发型/发色控件；右侧真实 three.js 预览可旋转/缩放，正面/侧面/背面/45°/重置；修改参数后点击「重新拟合三维人体」运行本地真实拟合（输入守卫拒绝越界目标并显示提示）；<strong>肤色/发型/发色真实改变当前三维预览</strong>（材质颜色/头发网格切换）；三维变化时提示“标准写实个人形象需要更新”，<strong>不随滑块自动发起付费生图</strong>；用户完成后主动点击「主动确认是否重新生成写实形象」弹出确认框，确认后保存新的 <code>avatar_version</code> 并记录“待重新生成”状态（因授权缺口与预算限制，本轮不产生付费调用）。</li>
</ul>
{fig('s19_page_avatar_prototype.jpg','avatar page prototype','19.7 个人形象页面原型（研究环境，本地 127.0.0.1:8767/avatar.html；右侧为真实三维模型示例；未替换正式页面）')}

<h3 id="s19-8">19.8 虚拟试穿页面原型（任务 19.8）</h3>
<p>与个人形象页共享唯一人物资产的试穿原型：<code>web/tryon.html + tryon.js</code>（<code>/tryon.html</code>）。页面以图片为主：当前用户标准形象（唯一人物参考）、当前试穿结果区、衣橱服装选择（上衣/裤子/连衣裙/外套等 8 件合法测试服装，均可多选组合）、视角选择、生成试穿按钮与状态、历史试穿（按 <code>avatar_version</code> 标记）、保存搭配（本机 localStorage）；右侧展示本次选择服装参考缩略图与 sha256 前 10 位。所有试穿请求记录并校验：<code>avatar_id</code>、<code>avatar_version</code>、标准人物图/配置哈希、服装图片 sha256、服装组合、视角、模型版本、提示词版本；<strong>禁止以上一次试穿结果作为下一次人物参考</strong>；重复请求优先命中缓存（幂等）；修改形象产生新版本后旧版本请求被拒绝且旧缓存不再被当作当前结果。本轮使用研究环境 mock（无付费图）验证交互与契约：</p>
{contract_table}
<p>实测还确认：v1 相同请求重复返回 <code>cache_hit=true</code>；保存 v2（外观变化）后 v1 请求返回 <code>stale_avatar_version</code> 拒绝；v2 相同服装产生<strong>不同缓存键</strong>（新记录）；v2 更换服装组合产生新键。页面历史区将 Stage 13/14 真实实验图明确标注为 <code>legacy-v9-rb01</code>（历史实验，非当前 avatar_version），不混淆为当前用户结果。本轮<strong>不因开发页面产生额外付费调用</strong>（0 次）。</p>
{fig('s19_page_tryon_prototype.jpg','tryon page prototype','19.8 虚拟试穿页面原型（研究环境 /tryon.html；mock 交互与版本/缓存契约验证；0 次付费调用）')}

<h3 id="s19-9">19.9 唯一人物资产版本验证（任务 19.7/19.8 配套）</h3>
<p>研究资产保存/读取/版本更新：<code>out/avatars/research/stage19_demo_a.json</code>。实测流程：保存 v1（<code>avatar_id=stage19_demo_a</code>，appearance light/short/black）→ 修改外观为 warm/long/darkbrown 后保存为 v2（<code>avatar_version</code> 1→2，v1 保留在 history）→ v1 请求被拒绝（<code>stale_avatar_version</code>）→ v2 新试穿请求通过并生成新缓存键；未确认保存仍被 HTTP 400 拒绝。资产契约在 18 节基础上新增 <code>measurement_caliber</code>（凸包口径 + 真实轮廓口径说明，<code>hull_is_outer_envelope_not_tape=true</code>）、<code>standard_person_ref.ref_hash</code>（当前无写实图时为参数+外观配置哈希）、<code>realistic_standard_image_hash</code>（写实图生成后必填）。后续正式接口必须：每次试穿携带当前 <code>avatar_version</code> 与标准参考哈希；缓存键包含版本；禁止链式使用上次试穿结果；换装不得重随机身份。</p>

<h3 id="s19-10">19.10 隐私与正式集成准备（任务 19.9，设计，不改生产数据库）</h3>
<ul>
<li><strong>照片上传授权</strong>：必须单独勾选同意（非默认勾选），说明用途仅用于生成该用户个人形象，不用于模型训练/第三方宣传；保存同意时间、版本与撤回记录。版权许可(CC)与肖像/第三方AI处理授权分别记录，不能互相替代。</li>
<li><strong>第三方 AI 处理告知</strong>：明确告知照片/3D参考图将发送至 PiAPI → Nano Banana 2.1（Google）做写实融合与试穿，列明处理目的、字段、地区/保留政策链接；未同意不得上传。</li>
<li><strong>私人照片存储与访问权限</strong>：私人照片不进入公开静态目录或 GitHub；正式上线使用私有对象存储（服务端加密、按 user_id 前缀隔离、bucket 禁止公共读）、短期签名 URL（如 5–15 分钟）或官方临时上传通道（PiAPI ephemeral upload 需 Creator+；当前 Hobbyist 不可用，需在正式集成前确定合规上传方案）；图片 URL 不落日志、不含长期公开链接。</li>
<li><strong>安全传输</strong>：全链路 HTTPS/TLS；服务端到对象存储/模型 API 亦 HTTPS；不得在客户端暴露 API Key（密钥只从环境变量/密钥管理读取，不写代码/不建 .env）。</li>
<li><strong>删除个人照片 / 删除个人形象</strong>：提供删除入口，删除原始照片、衍生裁切/3D图、写实标准图、缓存图并标记不可恢复；保留审计日志仅记录删除事件与哈希，不含原图内容。</li>
<li><strong>历史试穿管理</strong>：历史记录保留并绑定当时 <code>avatar_version</code> 与标准参考哈希；用户修改形象后主视图只用新版本；提供历史查看、单条删除、全部清空；缓存按 (avatar_id, avatar_version, person_ref_hash, garment_hash, view, model_version, prompt_version) 隔离。</li>
<li><strong>用户数据隔离</strong>：所有表/对象存储路径/缓存键强制包含 user_id 与 avatar_id；API 层鉴权校验归属；CLI/研究脚本不接触生产数据。</li>
<li><strong>API 费用控制</strong>：服务端按用户/日/月限额、单次请求幂等键、只允许白名单模型 Nano Banana 2.1、余额阈值告警与硬上限；禁止自动充值；失败不自动重试重扣；每次调用写审计台账（输入哈希、提示词版本、状态、耗时、实际扣费、调用前后余额）。</li>
<li><strong>请求幂等与失败处理</strong>：客户端生成 request_id 去重；超时/失败不清空用户输入，明确显示错误与“未扣费/已扣费（以台账为准）”；不静默换模型或重试；上游不可用时保留草稿与已确认人物资产。</li>
<li><strong>数据库方案（设计，未执行迁移）</strong>：新增版本化迁移（需先备份）：<code>avatar</code>（user_id, avatar_id, current_version）、<code>avatar_version</code>（avatar_id, version, model_version, calibration_version, measurement_caliber JSONB, inputs JSONB, parameter_sources JSONB, anny_params JSONB, fitted_dims JSONB, errors JSONB, appearance JSONB, photo_refs JSONB, standard_views JSONB, realistic_image_key, realistic_image_hash, confirmed_at, is_current）、<code>photo_asset</code>（id, user_id, object_key 私有, consent_id, checksum, retention, deleted_at）、<code>tryon_result</code>（id, user_id, avatar_id, avatar_version, person_ref_hash, garment_ids/hashes, view, model_version, prompt_version, cache_key UNIQUE, status, output_key 私有, cost_usd, created_at）、<code>audit_log</code>（仅事件/哈希/费用，不含原图）；不做破坏性修改，不修改生产数据库。</li>
</ul>

<h3 id="s19-11">19.11 失败/未完成事项与下一步建议（如实）</h3>
<ul>
<li><strong>本轮未完成的核心项：</strong>19.5 最小付费实验（E1–E4）未执行；19.6 真实融合/试穿视觉验收无数据；19.4 实际输出验证未进行。原因均为 19.2 真实东亚成年女性授权素材缺口；不是技术故障，不是 API 失败。没有付费失败案例（0 次调用），因此“所有失败案例”仅包括：真实照片授权不可用（所有 7 个 Commons 候选逐一记录原因）；无自动关键点/分割模型（人工 9 点标注）；Stage 18 外观缩略图不更新模型（已如实记录并在 19 页改进）；Measurement 凸包口径臀围差异最高 18.8 cm（已单列披露）；C_side 侧面轮廓失败（第 18 节）；M9 旧误判（已改拒绝）；M8 支持范围内不可达失败。</li>
<li><strong>下一步（等待用户）：</strong>请提供 2 名同意参与测试的东亚成年女性素材（清晰人脸 + 完整正面全身，可选侧面；身高/体重/可选胸腰臀；需明确肖像与第三方 AI 处理同意；仅限研究环境不公开原图）或指定备用方案。收到并确认授权后，按已批准的最多 4 次 Nano Banana 2.1（≤$0.12）执行 E1→E2 / E3→E4，先融合验收再试穿，失败即停，之后按第 19.6 验收面板汇报，再决定是否进入正式产品集成。</li>
</ul>

<h3 id="s19-12">19.12 代码、测试、运行说明与 Git 提交</h3>
<ul>
<li>研究代码本地工作区：<code>~/workspace/ai-wardrobe/research/v18-stage19/</code>；仓库跟踪副本：<code>research/body-fitting/stage19/</code>（scripts、web/avatar.html+avatar.js+tryon.html+tryon.js+style.css+index.html、README.md、requirements.lock、web 数据/发型网格/示例图、不包含任何未授权私人照片；不含大型权重/缓存/渲染全集）。</li>
<li>关键脚本：<code>input_guard.py</code>（范围守卫与 32 案例重分类，含边界测试）；<code>measure_definition.py</code>（凸包 vs 真实轮廓及最高 18.8 cm 案例）；<code>ordinary_appearance_check.py</code>（普通范围网格与多视角检查）；<code>stage19_server.py</code>（输入守卫 + 人物资产版本 + 试穿契约/缓存/防链式 + 衣物/legacy 接口）；<code>append_section19.py</code>（报告生成）。</li>
<li>测试：<code>input_guard.py</code> 断言通过（GUARD_TESTS_PASS）；HTTP 实测 230 cm 被拒绝且未优化；试穿契约 6 场景全部通过（见 19.8 表）；avatar v1→v2 版本、旧版本拒绝、缓存键隔离通过；<code>avatar.html</code>/<code>tryon.html</code>/<code>tryon.js</code>/<code>avatar.js</code> 语法检查与本地服务 200；未执行任何付费调用。Git：本轮提交（见提交清单）<code>docs(reports): add identity-fusion readiness, measurement caliber fixes and unified try-on prototype (section 19)</code> 与 <code>feat(research): track stage 19 checks and local avatar/try-on research pages</code>；已推送 origin/mvp/two-day，未推送 main；部署版本见汇报。</li>
<li>资源：仅 CPU，无新安装、无大模型权重；拟合与渲染复用既有研究 venv 与 Blender 4.5.9；本轮新增文件约几 MB；PiAPI 调用 0 次。</li>
</ul>
'''
(ROOT/'out'/'section19.html').write_text(HTML, encoding='utf-8')
md = ['## 19. 真实个人身份融合与统一虚拟试穿闭环验证（2026-12-23）\n',
      '> 本阶段完成人体建模最后一次必要检查、输入守卫/越界重分类、测量口径披露、普通范围检查、研究页真实性核查、个人形象/虚拟试穿研究原型与版本契约验证；真实东亚女性授权素材缺口导致 19.5 付费实验 E1–E4 未执行（0 次调用，$0.00，PiAPI 余额 $3.171，预算 $0.12 未动）。\n',
      '### 19.1 越界输入复核（M9_absurd_height）\n',
      f"- 旧判定原因：内部参数子集边界内 height=0.95 + torso-scale-vert-incr=+0.677 + upperlegs-height-incr=+0.623 达到 230.04 cm，四项目标误差在 TOL 内故旧判 pass；但 230 cm 超出当前支持范围，重新归类为 rejected_out_of_range，不计成功拟合。\n- 新增 input_guard.py：支持范围见下表；不静默裁剪/不修改原始输入；HTTP 实测已拒绝并提示。\n",
      range_md + '\n', '32 案例新分类：' + json.dumps(guard['summary'], ensure_ascii=False) + '\n',
      '### 19.2 围度测量定义（凸包 vs 真实轮廓）\n',
      meas_md + '\n',
      '- 结论：真实截面折线轮廓更接近软尺围度；腰几乎一致；胸常规差约1.2–1.95cm（cup1 6.27cm）；臀常规差3.0–7.5cm，muscle0.9 达 18.83cm（凸包跨过臀沟/会阴深凹，不能当软尺臀围）。第17–18节拟合用凸包口径；资产契约新增 measurement_caliber 并单列两种口径。\n',
      '### 19.3 普通范围网格/外观检查\n', ord_md + '\n',
      '- 8 个普通范围案例全部水密、Euler=2、退化面0；脚趾固有自交40–44对（源网格已知限制）；无新增躯干/腋下/胯自交；边长比最大1.12–1.36；头颈比例17.1%为切颈工程设定；CC0 tee/pants 外移后无破洞；外观变体真实渲染保留。\n',
      '### 19.4 研究页真实性\n- Stage18 外观缩略图仅保存配置、不更新模型（如实标注为仅配置）；Stage19 avatar.html 已实现肤色/发色材质实时变化 + 发型真实网格切换；写实重生成不自动发起付费。\n',
      '### 19.5 真实素材与授权缺口\n', audit_md + '\n', '结论：' + audit['gap_conclusion'] + '\n',
      '### 19.6 付费实验与费用\n- 计划 4 次 Nano Banana 2.1（E1–E4，$0.12）；前置条件“测试人物授权明确”不满足，实际 0 次调用 $0.00；无失败 API 任务，无重试/充值/会员。\n',
      '### 19.7 页面与版本契约\n', contract_md + '\n',
      '- avatar.html 两模式（我的个人形象 / 三维身材编辑），tryon.html 共享唯一资产+版本/缓存/禁止链式输入；avatar v1→v2 版本递增、旧版本拒绝通过。\n',
      '### 19.8 未完成/下一步\n- 19.6 真实视觉验收（四列对照的写实形象列与试穿结果列）因 19.5 未执行而无真实图，不伪造不冒用旧图；等待用户提供2名同意参与测试的东亚成年女性素材/授权或指定备用方案，再执行 ≤4 次 ≤$0.12 最小实验。\n']
(ROOT/'out'/'section19.md').write_text('\n'.join(md), encoding='utf-8')
print('section19 html chars', len(HTML), 'md chars', len('\n'.join(md)))
