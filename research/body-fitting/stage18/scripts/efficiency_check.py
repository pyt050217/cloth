"""Stage 18.1.3: direct joint vs staged optimization on the full 32-case matrix
with identical targets, measurement functions and stopping rules (updated common.py)."""
import os, sys, json, time
import numpy as np
import torch
torch.set_num_threads(int(os.environ.get('TORCH_THREADS','2')))
import common as C
import fit as F

OUT = os.path.join(C.OUT, 'efficiency'); os.makedirs(OUT, exist_ok=True)
# rebuild the case matrix from stage17 runner without running it
import run_matrix_cases as RC

def run_one(case):
    tgt = case['targets']
    res = {'case': case['id'], 'group': case['group'], 'source_type': case['source_type'], 'targets': tgt}
    t0 = time.time()
    r, v, ph, lc, out = F.fit('C', tgt, staged=True, max_stage_iters=(25, 25, 20, 25))
    res['staged'] = {k: r[k] for k in ['all_pass', 'errors_cm', 'iterations', 'elapsed_s', 'exact_measurements_cm', 'final_x', 'geometry']}
    t1 = time.time()
    r2, v2, ph2, lc2, out2 = F.fit('C', tgt, staged=False, max_stage_iters=(80,))
    res['direct'] = {k: r2[k] for k in ['all_pass', 'errors_cm', 'iterations', 'elapsed_s', 'exact_measurements_cm', 'final_x', 'geometry']}
    res['wall_s'] = round(time.time() - t0, 1)
    # fallback: if direct fails exact, fallback staged result (not extra run; staged already available) - report both choices
    res['best_of_direct_then_staged'] = 'direct' if r2['all_pass'] else ('staged' if r['all_pass'] else 'none')
    return res

if __name__ == '__main__':
    idx = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    total = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    cases = RC.cases
    outp = os.path.join(OUT, f'efficiency_part{idx}.jsonl')
    done = set()
    if os.path.exists(outp):
        for l in open(outp):
            try: done.add(json.loads(l)['case'])
            except Exception: pass
    for i, case in enumerate(cases):
        if i % total != idx: continue
        if case['id'] in done: continue
        rec = run_one(case)
        with open(outp, 'a') as f: f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        print('done', case['id'], 'staged', rec['staged']['all_pass'], rec['staged']['iterations'], rec['staged']['elapsed_s'], 'direct', rec['direct']['all_pass'], rec['direct']['iterations'], rec['direct']['elapsed_s'], flush=True)
