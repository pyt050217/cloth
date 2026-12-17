/**
 * MeshTailor drape core —— 布料模拟（低精度代理网格驱动高精度网格）。
 *
 * 来源：https://github.com/khelevaster-ship-it/MeshTailor （v0.9 beta）
 * 许可证：MIT，Copyright (c) 2026 khelevaster-ship-it
 * 原始文件：drape_core.js（1413 行，无外部依赖），此处**原样内联**，
 * 只在下方的模块导出处加了一段 ESM 包装，未修改算法本身。
 *
 * 采用理由（见 project/frontend/src/tryon/cloth/README.md 与
 * workspace 里的可行性报告）：它已经实现了需求要求的两级方案——
 * buildProxy 把全网格聚类降采样成约 N 点的网，Cloth 模拟这张网，
 * bindMesh/applyBind 再把网的形状写回全网格。
 * 实测：972 顶点的上衣在 219 点代理上模拟，单步 9.67 ms，穿模 0。
 *
 * 许可要求：保留本版权与许可声明。分发产品时须一并保留。
 */
// Drape core: cloth that hangs, folds and rests on a body. Plain JavaScript, no libraries, so the same file runs
// in the page and in the checks. Every length is in the model's own units; the page passes a scale (body height).
//
// A garment's full mesh is never simulated directly. It is welded and thinned into a light net of points (the
// "proxy"), the net is simulated, and every point of the full mesh rides on the nearest net triangle, so the
// texture and detail come along unchanged.
(function drapeCoreSource(root) {
  "use strict";
  // test-only: set DRAPE_BREAK to prove a check fails when its feature is broken
  const BRK = (typeof process !== "undefined" && process.env && process.env.DRAPE_BREAK) || "";
  const BREAK_DAMP = BRK === "damp", BREAK_TETHER = BRK === "tether", BREAK_FRICTION = BRK === "friction", BREAK_WELD = BRK === "weld2", BREAK_HELD = BRK === "heldclamp", BREAK_FRAG = BRK === "frag", BREAK_BOUNCE = BRK === "bounce", BREAK_RAMP = BRK === "ramp", BREAK_FITOUT = BRK === "fitout", BREAK_FITREST = BRK === "fitrest", BREAK_TIGHT = BRK === "tight", BREAK_TIGHTRAY = BRK === "tightray", BREAK_SMOOTH = BRK === "smooth", BREAK_WALL = BRK === "wall", BREAK_TUBE = BRK === "tube", BREAK_EXACT = BRK === "exactskin", BREAK_PULL = BRK === "pullthrough";

  // ---------- small vector helpers on flat arrays ----------
  function sub(o, a, i, b, j) { o[0] = a[i] - b[j]; o[1] = a[i + 1] - b[j + 1]; o[2] = a[i + 2] - b[j + 2]; return o; }
  function cross(o, a, b) { const x = a[1] * b[2] - a[2] * b[1], y = a[2] * b[0] - a[0] * b[2], z = a[0] * b[1] - a[1] * b[0]; o[0] = x; o[1] = y; o[2] = z; return o; }
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  function norm(a) { const l = Math.hypot(a[0], a[1], a[2]); if (l > 1e-20) { a[0] /= l; a[1] /= l; a[2] /= l; } return l; }

  function bounds(p) {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < p.length; i += 3) for (let k = 0; k < 3; k++) { const v = p[i + k]; if (v < lo[k]) lo[k] = v; if (v > hi[k]) hi[k] = v; }
    return { lo, hi, diag: Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) };
  }

  // closest point on triangle (Ericson), writes into out, returns squared distance
  const _ab = [0, 0, 0], _ac = [0, 0, 0], _ap = [0, 0, 0], _bp = [0, 0, 0], _cp = [0, 0, 0];
  function closestOnTri(px, py, pz, P, ia, ib, ic, out) {
    const ax = P[ia], ay = P[ia + 1], az = P[ia + 2];
    _ab[0] = P[ib] - ax; _ab[1] = P[ib + 1] - ay; _ab[2] = P[ib + 2] - az;
    _ac[0] = P[ic] - ax; _ac[1] = P[ic + 1] - ay; _ac[2] = P[ic + 2] - az;
    _ap[0] = px - ax; _ap[1] = py - ay; _ap[2] = pz - az;
    const d1 = dot(_ab, _ap), d2 = dot(_ac, _ap);
    let u, v, w;
    if (d1 <= 0 && d2 <= 0) { u = 1; v = 0; w = 0; }
    else {
      _bp[0] = px - P[ib]; _bp[1] = py - P[ib + 1]; _bp[2] = pz - P[ib + 2];
      const d3 = dot(_ab, _bp), d4 = dot(_ac, _bp);
      if (d3 >= 0 && d4 <= d3) { u = 0; v = 1; w = 0; }
      else {
        const vc = d1 * d4 - d3 * d2;
        if (vc <= 0 && d1 >= 0 && d3 <= 0) { const t = d1 / (d1 - d3); u = 1 - t; v = t; w = 0; }
        else {
          _cp[0] = px - P[ic]; _cp[1] = py - P[ic + 1]; _cp[2] = pz - P[ic + 2];
          const d5 = dot(_ab, _cp), d6 = dot(_ac, _cp);
          if (d6 >= 0 && d5 <= d6) { u = 0; v = 0; w = 1; }
          else {
            const vb = d5 * d2 - d1 * d6;
            if (vb <= 0 && d2 >= 0 && d6 <= 0) { const t = d2 / (d2 - d6); u = 1 - t; v = 0; w = t; }
            else {
              const va = d3 * d6 - d5 * d4;
              if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) { const t = (d4 - d3) / ((d4 - d3) + (d5 - d6)); u = 0; v = 1 - t; w = t; }
              else { const den = 1 / (va + vb + vc); v = vb * den; w = vc * den; u = 1 - v - w; }
            }
          }
        }
      }
    }
    const qx = ax * u + P[ib] * v + P[ic] * w, qy = ay * u + P[ib + 1] * v + P[ic + 1] * w, qz = az * u + P[ib + 2] * v + P[ic + 2] * w;
    out[0] = qx; out[1] = qy; out[2] = qz; out[3] = u; out[4] = v; out[5] = w;
    const dx = px - qx, dy = py - qy, dz = pz - qz;
    return dx * dx + dy * dy + dz * dz;
  }

  // ---------- weld + thin a mesh into the simulation net ----------
  // pos: Float32Array of xyz, index: triangle indices (or null = every 3 points a triangle), target: wanted points
  function buildProxy(pos, index, target, minCell, wall) {
    const n = pos.length / 3;
    const idx = index || (() => { const a = new Uint32Array(n); for (let i = 0; i < n; i++) a[i] = i; return a; })();
    const b = bounds(pos);
    const lo = b.lo, diag = b.diag || 1;
    function cluster(cell) {
      const keyOf = new Map(), of = new Int32Array(n), sums = [];
      for (let i = 0; i < n; i++) {
        const kx = Math.floor((pos[i * 3] - lo[0]) / cell), ky = Math.floor((pos[i * 3 + 1] - lo[1]) / cell), kz = Math.floor((pos[i * 3 + 2] - lo[2]) / cell);
        const key = (kx * 73856093) ^ (ky * 19349663) ^ (kz * 83492791);
        let id = keyOf.get(key + "," + kx + "," + ky + "," + kz);
        if (id === undefined) { id = sums.length / 4; keyOf.set(key + "," + kx + "," + ky + "," + kz, id); sums.push(0, 0, 0, 0); }
        of[i] = id; sums[id * 4] += pos[i * 3]; sums[id * 4 + 1] += pos[i * 3 + 1]; sums[id * 4 + 2] += pos[i * 3 + 2]; sums[id * 4 + 3]++;
      }
      return { of, sums, count: sums.length / 4 };
    }
    // weld first (seams in the picture split points that sit in one place)
    const weld = cluster(diag * 1e-5), W = weld.of; let nw = weld.count;
    let wp = new Float64Array(nw * 3); for (let k = 0; k < nw; k++) { const s = weld.sums[k * 4 + 3]; wp[k * 3] = weld.sums[k * 4] / s; wp[k * 3 + 1] = weld.sums[k * 4 + 1] / s; wp[k * 3 + 2] = weld.sums[k * 4 + 2] / s; }
    let wcount = new Float64Array(nw); for (let k = 0; k < nw; k++) wcount[k] = weld.sums[k * 4 + 3];
    let we = []; { const seenE = new Set(); for (let t = 0; t < idx.length; t += 3) for (let k = 0; k < 3; k++) { const a = W[idx[t + k]], b = W[idx[t + (k + 1) % 3]]; if (a === b) continue; const key = a < b ? a * nw + b : b * nw + a; if (seenE.has(key)) continue; seenE.add(key); we.push(a, b); } }
    // a garment made with thickness (an outside and a lining a few millimetres in, joined at the hem, as Meshy makes
    // them) becomes one sheet: points of the same piece closer than `wall` whose surfaces face opposite ways are
    // merged, so the two walls cannot tangle. Separate pieces lying on each other are not joined, so stay apart.
    if (wall > 0 && !BREAK_WALL) {
      const nrm = new Float64Array(nw * 3);
      for (let t = 0; t < idx.length; t += 3) {
        const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3;
        const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
        const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        for (let k = 0; k < 3; k++) { const w = W[idx[t + k]] * 3; nrm[w] += nx; nrm[w + 1] += ny; nrm[w + 2] += nz; }
      }
      for (let k = 0; k < nw; k++) { const l = Math.hypot(nrm[k * 3], nrm[k * 3 + 1], nrm[k * 3 + 2]) || 1; nrm[k * 3] /= l; nrm[k * 3 + 1] /= l; nrm[k * 3 + 2] /= l; }
      const cp = new Int32Array(nw).map((_, i) => i), cr = a => { while (cp[a] !== a) { cp[a] = cp[cp[a]]; a = cp[a]; } return a; };
      for (let e = 0; e < we.length; e += 2) { const ra = cr(we[e]), rb = cr(we[e + 1]); if (ra !== rb) cp[ra] = rb; }
      const wpar = new Int32Array(nw).map((_, i) => i), wr = a => { while (wpar[a] !== a) { wpar[a] = wpar[wpar[a]]; a = wpar[a]; } return a; };
      const grid = new Map(), gk = (x, y, z) => x + "," + y + "," + z;
      for (let k = 0; k < nw; k++) { const key = gk(Math.floor(wp[k * 3] / wall), Math.floor(wp[k * 3 + 1] / wall), Math.floor(wp[k * 3 + 2] / wall)); let l = grid.get(key); if (!l) grid.set(key, l = []); l.push(k); }
      let joined = 0;
      for (let k = 0; k < nw; k++) {
        const gx = Math.floor(wp[k * 3] / wall), gy = Math.floor(wp[k * 3 + 1] / wall), gz = Math.floor(wp[k * 3 + 2] / wall);
        let best = -1, bd = wall * wall;
        for (let a = -1; a <= 1; a++) for (let b2 = -1; b2 <= 1; b2++) for (let c = -1; c <= 1; c++) {
          const l = grid.get(gk(gx + a, gy + b2, gz + c)); if (!l) continue;
          for (const j of l) {
            if (j === k || cr(j) !== cr(k)) continue;
            if (nrm[k * 3] * nrm[j * 3] + nrm[k * 3 + 1] * nrm[j * 3 + 1] + nrm[k * 3 + 2] * nrm[j * 3 + 2] > -0.5) continue;
            const d = (wp[j * 3] - wp[k * 3]) ** 2 + (wp[j * 3 + 1] - wp[k * 3 + 1]) ** 2 + (wp[j * 3 + 2] - wp[k * 3 + 2]) ** 2;
            if (d < bd) { bd = d; best = j; }
          }
        }
        if (best >= 0) { const ra = wr(k), rb = wr(best); if (ra !== rb) { wpar[ra] = rb; joined++; } }
      }
      if (joined) {
        // the merged point sits halfway between the walls; every mesh point keeps its own offset when it is bound
        const nid = new Int32Array(nw).fill(-1); let m = 0; for (let k = 0; k < nw; k++) { const r = wr(k); if (nid[r] < 0) nid[r] = m++; nid[k] = nid[r]; }
        const wp2 = new Float64Array(m * 3), wc2 = new Float64Array(m);
        for (let k = 0; k < nw; k++) { const i = nid[k], c = wcount[k]; wp2[i * 3] += wp[k * 3] * c; wp2[i * 3 + 1] += wp[k * 3 + 1] * c; wp2[i * 3 + 2] += wp[k * 3 + 2] * c; wc2[i] += c; }
        for (let i = 0; i < m; i++) { wp2[i * 3] /= wc2[i]; wp2[i * 3 + 1] /= wc2[i]; wp2[i * 3 + 2] /= wc2[i]; }
        for (let i = 0; i < n; i++) W[i] = nid[W[i]];
        const seenE = new Set(), we2 = [];
        for (let e = 0; e < we.length; e += 2) { const a = nid[we[e]], b = nid[we[e + 1]]; if (a === b) continue; const key = a < b ? a * m + b : b * m + a; if (seenE.has(key)) continue; seenE.add(key); we2.push(a, b); }
        we = we2; nw = m; wp = wp2; wcount = wc2;
      }
    }
    // thinning: welded points that share a cell become one net point, but only if the mesh joins them inside
    // that cell, so a sleeve is never welded to the side it hangs against, nor one trouser leg to the other
    const par = new Int32Array(nw);
    const root = a => { while (par[a] !== a) { par[a] = par[par[a]]; a = par[a]; } return a; };
    function clusterJoined(cell) {
      const ck = new Float64Array(nw);
      for (let k = 0; k < nw; k++) ck[k] = (Math.floor((wp[k * 3] - lo[0]) / cell) * 65536 + Math.floor((wp[k * 3 + 1] - lo[1]) / cell)) * 65536 + Math.floor((wp[k * 3 + 2] - lo[2]) / cell);
      for (let k = 0; k < nw; k++) par[k] = k;
      if (BREAK_WELD) { const m = new Map(); for (let k = 0; k < nw; k++) { const r = m.get(ck[k]); if (r === undefined) m.set(ck[k], k); else par[k] = r; } }
      else for (let e = 0; e < we.length; e += 2) { const a = we[e], b = we[e + 1]; if (ck[a] !== ck[b]) continue; const ra = root(a), rb = root(b); if (ra !== rb) par[ra] = rb; }
      const idOf = new Int32Array(nw).fill(-1), sums = [], wof = new Int32Array(nw);
      for (let k = 0; k < nw; k++) {
        const r = root(k); let id = idOf[r]; if (id < 0) { id = idOf[r] = sums.length / 4; sums.push(0, 0, 0, 0); }
        wof[k] = id; const c = wcount[k]; sums[id * 4] += wp[k * 3] * c; sums[id * 4 + 1] += wp[k * 3 + 1] * c; sums[id * 4 + 2] += wp[k * 3 + 2] * c; sums[id * 4 + 3] += c;
      }
      const of = new Int32Array(n); for (let i = 0; i < n; i++) of[i] = wof[W[i]];
      return { of, sums, count: sums.length / 4 };
    }
    let cell = diag * 1e-5, c = weld;
    if (nw !== weld.count) { const sums = new Array(nw * 4); for (let k = 0; k < nw; k++) { sums[k * 4] = wp[k * 3] * wcount[k]; sums[k * 4 + 1] = wp[k * 3 + 1] * wcount[k]; sums[k * 4 + 2] = wp[k * 3 + 2] * wcount[k]; sums[k * 4 + 3] = wcount[k]; } c = { of: W, sums, count: nw }; }
    if (minCell && c.count > 8) { const cm = clusterJoined(minCell); if (cm.count < c.count) { c = cm; cell = minCell; } }
    if (c.count > target) {
      // grow the cell until the net has about `target` points
      let a = diag * 1e-4, z = diag * 0.2;
      for (let it = 0; it < 22; it++) {
        const m = Math.sqrt(a * z), cc = clusterJoined(m);
        if (cc.count > target) a = m; else { z = m; c = cc; cell = m; }
      }
      if (c.count > target * 1.05) { cell = z; c = clusterJoined(z); }
    }
    const P = new Float32Array(c.count * 3);
    for (let k = 0; k < c.count; k++) { const s = c.sums[k * 4 + 3]; P[k * 3] = c.sums[k * 4] / s; P[k * 3 + 1] = c.sums[k * 4 + 1] / s; P[k * 3 + 2] = c.sums[k * 4 + 2] / s; }
    const seen = new Set(), tris = [];
    for (let t = 0; t < idx.length; t += 3) {
      const a = c.of[idx[t]], bb = c.of[idx[t + 1]], cc = c.of[idx[t + 2]];
      if (a === bb || bb === cc || a === cc) continue;
      const s = [a, bb, cc].sort((p, q) => p - q), key = s[0] + "," + s[1] + "," + s[2];
      if (seen.has(key)) continue;
      seen.add(key); tris.push(a, bb, cc);
    }
    // a net point with no triangle (a stray vertex or a lone edge) is tied to its nearest point that has one,
    // and the full-mesh points on it ride on that one instead
    const inTri = new Uint8Array(c.count); for (const i of tris) inTri[i] = 1;
    const ties = [];
    if (tris.length) for (let k = 0; k < c.count; k++) {
      if (inTri[k]) continue;
      let best = Infinity, bi = -1;
      for (let j = 0; j < c.count; j++) { if (!inTri[j]) continue; const d = (P[j * 3] - P[k * 3]) ** 2 + (P[j * 3 + 1] - P[k * 3 + 1]) ** 2 + (P[j * 3 + 2] - P[k * 3 + 2]) ** 2; if (d < best) { best = d; bi = j; } }
      if (bi >= 0) { ties.push(k, bi); for (let i = 0; i < n; i++) if (c.of[i] === k) c.of[i] = bi; }
    }
    // a small loose part (a buckle shell, a Meshy fragment, a sleeve made as its own shell) is tied to the rest at
    // up to three nearby points, so it rides along instead of falling off; two big separate layers stay separate
    if (tris.length && !BREAK_FRAG) {
      const par = new Int32Array(c.count).map((_, i) => i), r = k => { while (par[k] !== k) k = par[k] = par[par[k]]; return k; };
      for (let t = 0; t < tris.length; t += 3) { const a = r(tris[t]), b = r(tris[t + 1]); if (a !== b) par[a] = b; const a2 = r(tris[t + 1]), c2 = r(tris[t + 2]); if (a2 !== c2) par[a2] = c2; }
      for (let k = 0; k < ties.length; k += 2) { const a = r(ties[k]), b = r(ties[k + 1]); if (a !== b) par[a] = b; }
      const size = new Map(); for (let k = 0; k < c.count; k++) { const q = r(k); size.set(q, (size.get(q) || 0) + 1); }
      let big = -1, bigN = 0; for (const [q, m] of size) if (m > bigN) { bigN = m; big = q; }
      const groups = new Map(); for (let k = 0; k < c.count; k++) { const q = r(k); if (q === big || size.get(q) * 2 > bigN) continue; let l = groups.get(q); if (!l) groups.set(q, l = []); l.push(k); }
      const d2 = (i, j) => (P[i * 3] - P[j * 3]) ** 2 + (P[i * 3 + 1] - P[j * 3 + 1]) ** 2 + (P[i * 3 + 2] - P[j * 3 + 2]) ** 2;
      for (const [q, list] of groups) {
        // nearest outside point for every point of the part
        const pairs = [];
        for (const i of list) { let best = Infinity, bj = -1; for (let j = 0; j < c.count; j++) { if (r(j) === q) continue; const d = d2(i, j); if (d < best) { best = d; bj = j; } } if (bj >= 0) pairs.push([best, i, bj]); }
        pairs.sort((a, b) => a[0] - b[0]);
        const chosen = [], spread = Math.max(cell, Math.sqrt(pairs.length ? pairs[0][0] : 0)) * 2;
        for (const pr of pairs) { if (chosen.length >= 3) break; if (chosen.every(c2 => d2(c2[1], pr[1]) > spread * spread)) chosen.push(pr); }
        if (chosen.length < 3) for (const pr of pairs) { if (chosen.length >= 3) break; if (!chosen.includes(pr)) chosen.push(pr); }
        for (const pr of chosen) ties.push(pr[1], pr[2]);
      }
    }
    return { P, tris: new Uint32Array(tris), of: c.of, cell, ties: new Uint32Array(ties) };
  }

  // ---------- each full-mesh point rides on a net triangle ----------
  function triFrame(P, a, b, c, o) {
    // o: [nx,ny,nz, tx,ty,tz, bx,by,bz]
    const ex = P[b * 3] - P[a * 3], ey = P[b * 3 + 1] - P[a * 3 + 1], ez = P[b * 3 + 2] - P[a * 3 + 2];
    const fx = P[c * 3] - P[a * 3], fy = P[c * 3 + 1] - P[a * 3 + 1], fz = P[c * 3 + 2] - P[a * 3 + 2];
    let nx = ey * fz - ez * fy, ny = ez * fx - ex * fz, nz = ex * fy - ey * fx;
    const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
    const tl = Math.hypot(ex, ey, ez) || 1; const tx = ex / tl, ty = ey / tl, tz = ez / tl;
    o[0] = nx; o[1] = ny; o[2] = nz; o[3] = tx; o[4] = ty; o[5] = tz;
    o[6] = ny * tz - nz * ty; o[7] = nz * tx - nx * tz; o[8] = nx * ty - ny * tx;
    return o;
  }

  // Smooth riding (24 Nov: pulled by the hand, the fine cloth broke into shards where the coarse net bent sharply, each
  // point turning with its own net triangle): each point keeps its place over the net's surface (its share of a
  // triangle's three corners, allowed a little past the triangle's edge) and its height along the net's normal blended
  // from those three corners. Neighbouring triangles share corners and so share normals: points either side of a net
  // edge move together however sharply the net bends there.
  function netNormals(P, T, sm, N) {   // each net point's normal: its triangles' normals, each turned the way it was at rest
    const np = P.length / 3; N.fill(0); const f = [0, 0, 0];
    for (let v = 0; v < np; v++) for (let r = sm.cnt[v]; r < sm.cnt[v + 1]; r++) { const t = sm.ring[r], a = T[t * 3] * 3, b = T[t * 3 + 1] * 3, c = T[t * 3 + 2] * 3;
      const ex = P[b] - P[a], ey = P[b + 1] - P[a + 1], ez = P[b + 2] - P[a + 2], gx = P[c] - P[a], gy = P[c + 1] - P[a + 1], gz = P[c + 2] - P[a + 2];
      f[0] = ey * gz - ez * gy; f[1] = ez * gx - ex * gz; f[2] = ex * gy - ey * gx; const l = Math.hypot(f[0], f[1], f[2]) || 1, sg = sm.sign[r] / l;
      N[v * 3] += f[0] * sg; N[v * 3 + 1] += f[1] * sg; N[v * 3 + 2] += f[2] * sg; }
    for (let v = 0; v < np; v++) { const l = Math.hypot(N[v * 3], N[v * 3 + 1], N[v * 3 + 2]) || 1; N[v * 3] /= l; N[v * 3 + 1] /= l; N[v * 3 + 2] /= l; }
    return N;
  }
  function bindMesh(pos, proxy, smooth) {
    if (BRK === "smoothbind") smooth = false;
    const n = pos.length / 3, P = proxy.P, T = proxy.tris, np = P.length / 3;
    // triangles around each net point
    const cnt = new Uint32Array(np + 1);
    for (let i = 0; i < T.length; i++) cnt[T[i] + 1]++;
    for (let i = 0; i < np; i++) cnt[i + 1] += cnt[i];
    const ring = new Uint32Array(T.length), fill = cnt.slice();
    for (let t = 0; t < T.length / 3; t++) for (let k = 0; k < 3; k++) ring[fill[T[t * 3 + k]]++] = t;
    const tri = new Int32Array(n), bary = new Float32Array(n * 3), off = new Float32Array(n * 3);
    const q = [0, 0, 0, 0, 0, 0], f = new Array(9);
    let sm = null, NN = null, mode = null;
    if (smooth) { // each triangle's normal at each corner, turned to agree with that corner's first triangle
      const sign = new Int8Array(T.length), g = [0, 0, 0, 0, 0, 0, 0, 0, 0];
      for (let v = 0; v < np; v++) { let rx = 0, ry = 0, rz = 0; for (let r = cnt[v]; r < cnt[v + 1]; r++) { triFrame(P, T[ring[r] * 3], T[ring[r] * 3 + 1], T[ring[r] * 3 + 2], g);
          if (r === cnt[v]) { rx = g[0]; ry = g[1]; rz = g[2]; } sign[r] = g[0] * rx + g[1] * ry + g[2] * rz < 0 ? -1 : 1; } }
      sm = { cnt, ring, sign }; NN = netNormals(P, T, sm, new Float32Array(np * 3)); mode = new Uint8Array(n); }
    for (let i = 0; i < n; i++) {
      const px = pos[i * 3], py = pos[i * 3 + 1], pz = pos[i * 3 + 2], c = proxy.of[i];
      let best = Infinity, bt = -1, bu = 0, bv = 0, bw = 0, bq0 = 0, bq1 = 0, bq2 = 0;
      for (let r = cnt[c]; r < cnt[c + 1]; r++) {
        const t = ring[r];
        const d = closestOnTri(px, py, pz, P, T[t * 3] * 3, T[t * 3 + 1] * 3, T[t * 3 + 2] * 3, q);
        if (d < best) { best = d; bt = t; bu = q[3]; bv = q[4]; bw = q[5]; bq0 = q[0]; bq1 = q[1]; bq2 = q[2]; }
      }
      tri[i] = bt;
      if (bt < 0) { // a loose point with no triangle: ride on its net point
        bary[i * 3] = c; off[i * 3] = px - P[c * 3]; off[i * 3 + 1] = py - P[c * 3 + 1]; off[i * 3 + 2] = pz - P[c * 3 + 2];
        continue;
      }
      if (sm && smoothSpot(px, py, pz, P, T[bt * 3], T[bt * 3 + 1], T[bt * 3 + 2], NN, bary, off, i)) { mode[i] = 1; continue; }
      triFrame(P, T[bt * 3], T[bt * 3 + 1], T[bt * 3 + 2], f);
      const dx = px - bq0, dy = py - bq1, dz = pz - bq2;
      bary[i * 3] = bu; bary[i * 3 + 1] = bv; bary[i * 3 + 2] = bw;
      off[i * 3] = dx * f[0] + dy * f[1] + dz * f[2];
      off[i * 3 + 1] = dx * f[3] + dy * f[4] + dz * f[5];
      off[i * 3 + 2] = dx * f[6] + dy * f[7] + dz * f[8];
    }
    return sm ? { tri, bary, off, sm, mode } : { tri, bary, off };
  }
  // the spot p = (shares of a, b, c) + h x (their normals blended by the same shares): found by a few steps from the flat
  // projection; kept only if it lands back on p within a tenth of a millimetre and its shares stay near the triangle
  function smoothSpot(px, py, pz, P, a, b, c, N, bary, off, i) {
    const A = a * 3, B = b * 3, C = c * 3, e1x = P[B] - P[A], e1y = P[B + 1] - P[A + 1], e1z = P[B + 2] - P[A + 2], e2x = P[C] - P[A], e2y = P[C + 1] - P[A + 1], e2z = P[C + 2] - P[A + 2];
    const d11 = e1x * e1x + e1y * e1y + e1z * e1z, d12 = e1x * e2x + e1y * e2y + e1z * e2z, d22 = e2x * e2x + e2y * e2y + e2z * e2z, den = d11 * d22 - d12 * d12; if (!(den > 1e-30)) return false;
    let qx = px, qy = py, qz = pz, u = 0, v = 0, w = 1, h = 0;
    for (let it = 0; it < 8; it++) {
      const rx = qx - P[A], ry = qy - P[A + 1], rz = qz - P[A + 2], p1 = rx * e1x + ry * e1y + rz * e1z, p2 = rx * e2x + ry * e2y + rz * e2z;
      v = (d22 * p1 - d12 * p2) / den; w = (d11 * p2 - d12 * p1) / den; u = 1 - v - w;
      let nx = N[A] * u + N[B] * v + N[C] * w, ny = N[A + 1] * u + N[B + 1] * v + N[C + 1] * w, nz = N[A + 2] * u + N[B + 2] * v + N[C + 2] * w; const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
      const sx = P[A] * u + P[B] * v + P[C] * w, sy = P[A + 1] * u + P[B + 1] * v + P[C + 1] * w, sz = P[A + 2] * u + P[B + 2] * v + P[C + 2] * w;
      h = (px - sx) * nx + (py - sy) * ny + (pz - sz) * nz; qx = px - nx * h; qy = py - ny * h; qz = pz - nz * h;
    }
    if (Math.min(u, v, w) < -0.5) return false;
    // check: rebuilt from the shares and height, it lands on p
    let nx = N[A] * u + N[B] * v + N[C] * w, ny = N[A + 1] * u + N[B + 1] * v + N[C + 1] * w, nz = N[A + 2] * u + N[B + 2] * v + N[C + 2] * w; const nl = Math.hypot(nx, ny, nz) || 1;
    const ex = P[A] * u + P[B] * v + P[C] * w + nx / nl * h - px, ey = P[A + 1] * u + P[B + 1] * v + P[C + 1] * w + ny / nl * h - py, ez = P[A + 2] * u + P[B + 2] * v + P[C + 2] * w + nz / nl * h - pz;
    if (Math.hypot(ex, ey, ez) > 1e-4 * Math.sqrt(Math.max(d11, d22)) + 1e-7) return false;
    bary[i * 3] = u; bary[i * 3 + 1] = v; bary[i * 3 + 2] = w; off[i * 3] = h; off[i * 3 + 1] = 0; off[i * 3 + 2] = 0; return true;
  }

  // write the full mesh from the net's current shape
  function applyBind(out, bind, P, T) {
    const n = out.length / 3, f = new Array(9), sm = bind.sm, mode = bind.mode, N = sm ? netNormals(P, T, sm, bind.N || (bind.N = new Float32Array(P.length))) : null;
    for (let i = 0; i < n; i++) {
      const t = bind.tri[i];
      if (t < 0) {
        const c = bind.bary[i * 3];
        out[i * 3] = P[c * 3] + bind.off[i * 3]; out[i * 3 + 1] = P[c * 3 + 1] + bind.off[i * 3 + 1]; out[i * 3 + 2] = P[c * 3 + 2] + bind.off[i * 3 + 2];
        continue;
      }
      const a = T[t * 3], b = T[t * 3 + 1], c = T[t * 3 + 2];
      if (mode && mode[i]) { const u = bind.bary[i * 3], v = bind.bary[i * 3 + 1], w = bind.bary[i * 3 + 2], h = bind.off[i * 3];
        let nx = N[a * 3] * u + N[b * 3] * v + N[c * 3] * w, ny = N[a * 3 + 1] * u + N[b * 3 + 1] * v + N[c * 3 + 1] * w, nz = N[a * 3 + 2] * u + N[b * 3 + 2] * v + N[c * 3 + 2] * w; const nl = (Math.hypot(nx, ny, nz) || 1) / h;
        out[i * 3] = P[a * 3] * u + P[b * 3] * v + P[c * 3] * w + nx / nl; out[i * 3 + 1] = P[a * 3 + 1] * u + P[b * 3 + 1] * v + P[c * 3 + 1] * w + ny / nl; out[i * 3 + 2] = P[a * 3 + 2] * u + P[b * 3 + 2] * v + P[c * 3 + 2] * w + nz / nl; continue; }
      triFrame(P, a, b, c, f);
      const u = bind.bary[i * 3], v = bind.bary[i * 3 + 1], w = bind.bary[i * 3 + 2];
      const o0 = bind.off[i * 3], o1 = bind.off[i * 3 + 1], o2 = bind.off[i * 3 + 2];
      for (let k = 0; k < 3; k++)
        out[i * 3 + k] = P[a * 3 + k] * u + P[b * 3 + k] * v + P[c * 3 + k] * w + f[k] * o0 + f[3 + k] * o1 + f[6 + k] * o2;
    }
  }

  // ---------- what the cloth bumps into: triangles in a grid ----------
  // cell: grid size. margin: how far from a triangle the fast lookup still finds it (contact distance).
  function Collider(cell, margin) {
    this.cell = cell; this.margin = margin === undefined ? cell * 0.5 : margin; this.P = new Float32Array(0); this.T = new Uint32Array(0); this.N = new Float32Array(0);
    this.map = new Map(); this.stamp = new Uint32Array(0); this.tick = 1;
  }
  // parts: [{P: Float32Array, T: Uint32Array}] in world space
  Collider.prototype.build = function (parts) {
    let np = 0, nt = 0;
    for (const p of parts) { np += p.P.length / 3; nt += p.T.length / 3; }
    const P = new Float32Array(np * 3), T = new Uint32Array(nt * 3);
    let po = 0, to = 0;
    for (const p of parts) {
      P.set(p.P, po * 3);
      // a closed shape (a body) must face outward: if its volume comes out negative, its triangles are turned
      const flip = p.closed && signedVolume(p.P, p.T) < 0;
      for (let i = 0; i < p.T.length; i += 3) {
        T[to * 3 + i] = p.T[i] + po;
        T[to * 3 + i + 1] = p.T[flip ? i + 2 : i + 1] + po;
        T[to * 3 + i + 2] = p.T[flip ? i + 1 : i + 2] + po;
      }
      po += p.P.length / 3; to += p.T.length / 3;
    }
    const N = new Float32Array(nt * 3), e = [0, 0, 0], g = [0, 0, 0], nn = [0, 0, 0], closed = new Uint8Array(nt);
    const partOf = new Uint16Array(nt);
    { let to2 = 0, pi = 0; for (const p of parts) { const k = p.T.length / 3; if (p.closed) closed.fill(1, to2, to2 + k); partOf.fill(pi++, to2, to2 + k); to2 += k; } }
    const map = new Map(), cs = this.cell, m = this.margin;
    for (let t = 0; t < nt; t++) {
      const a = T[t * 3] * 3, b = T[t * 3 + 1] * 3, c = T[t * 3 + 2] * 3;
      sub(e, P, b, P, a); sub(g, P, c, P, a); cross(nn, e, g); norm(nn);
      N[t * 3] = nn[0]; N[t * 3 + 1] = nn[1]; N[t * 3 + 2] = nn[2];
      const x0 = Math.floor((Math.min(P[a], P[b], P[c]) - m) / cs), x1 = Math.floor((Math.max(P[a], P[b], P[c]) + m) / cs);
      const y0 = Math.floor((Math.min(P[a + 1], P[b + 1], P[c + 1]) - m) / cs), y1 = Math.floor((Math.max(P[a + 1], P[b + 1], P[c + 1]) + m) / cs);
      const z0 = Math.floor((Math.min(P[a + 2], P[b + 2], P[c + 2]) - m) / cs), z1 = Math.floor((Math.max(P[a + 2], P[b + 2], P[c + 2]) + m) / cs);
      for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) {
        const k = key3(x, y, z); let l = map.get(k); if (!l) { l = []; map.set(k, l); } l.push(t);
      }
    }
    this.P = P; this.T = T; this.N = N; this.closed = closed; this.partOf = partOf; this.map = map; this.stamp = new Uint32Array(nt); this.tick = 1;
    return this;
  };
  function signedVolume(P, T) {
    let v = 0;
    for (let t = 0; t < T.length; t += 3) {
      const a = T[t] * 3, b = T[t + 1] * 3, c = T[t + 2] * 3;
      v += P[a] * (P[b + 1] * P[c + 2] - P[b + 2] * P[c + 1]) - P[a + 1] * (P[b] * P[c + 2] - P[b + 2] * P[c]) + P[a + 2] * (P[b] * P[c + 1] - P[b + 1] * P[c]);
    }
    return v / 6;
  }
  // is a mesh closed? (nearly every edge shared by exactly two triangles, after welding by position)
  function isClosed(P, T) {
    const id = new Map(), w = new Uint32Array(P.length / 3);
    for (let i = 0; i < P.length / 3; i++) { const k = P[i * 3].toFixed(5) + "," + P[i * 3 + 1].toFixed(5) + "," + P[i * 3 + 2].toFixed(5); let v = id.get(k); if (v === undefined) { v = id.size; id.set(k, v); } w[i] = v; }
    const e = new Map();
    for (let t = 0; t < T.length; t += 3) for (let k = 0; k < 3; k++) {
      const a = w[T[t + k]], b = w[T[t + (k + 1) % 3]]; if (a === b) continue;
      const key = a < b ? a + "," + b : b + "," + a; e.set(key, (e.get(key) || 0) + 1);
    }
    let two = 0; for (const c of e.values()) if (c === 2) two++;
    return e.size > 0 && two / e.size > 0.98;
  }
  function key3(x, y, z) { return ((x + 32768) * 65536 + (y + 32768)) * 65536 + (z + 32768); }

  // fast: the closest triangle among those listed in p's own cell (every triangle within `margin` is listed there).
  // out = [qx,qy,qz,..,d2 at 6]; returns the triangle or -1
  const _q = [0, 0, 0, 0, 0, 0];
  Collider.prototype.nearest = function (px, py, pz, out) {
    const cs = this.cell, l = this.map.get(key3(Math.floor(px / cs), Math.floor(py / cs), Math.floor(pz / cs)));
    out[6] = Infinity;
    if (!l) return -1;
    let best = Infinity, bt = -1; const T = this.T, P = this.P, N = this.N;
    for (let i = 0; i < l.length; i++) {
      const t = l[i], a = T[t * 3] * 3;
      const pd = (px - P[a]) * N[t * 3] + (py - P[a + 1]) * N[t * 3 + 1] + (pz - P[a + 2]) * N[t * 3 + 2];
      if (pd * pd >= best) continue; // the triangle's plane is already farther than the best so far
      const d = closestOnTri(px, py, pz, P, T[t * 3] * 3, T[t * 3 + 1] * 3, T[t * 3 + 2] * 3, _q);
      if (d < best) { best = d; bt = t; out[0] = _q[0]; out[1] = _q[1]; out[2] = _q[2]; }
    }
    out[6] = best;
    return bt;
  };
  // slower: the closest triangle within distance R (used when a point may be deep inside, or far off)
  Collider.prototype.nearestWide = function (px, py, pz, R, out) {
    // shells of cells, nearest first; stops once no unseen cell can hold anything closer
    const cs = this.cell, K = Math.max(1, Math.ceil(R / cs)), cx = Math.floor(px / cs), cy = Math.floor(py / cs), cz = Math.floor(pz / cs);
    let best = R * R, bt = -1;
    if (++this.tick === 0xffffffff) { this.stamp.fill(0); this.tick = 1; }
    const tick = this.tick, st = this.stamp, T = this.T, P = this.P, N = this.N;
    for (let r = 0; r <= K; r++) {
      if (r >= 2 && (r - 1) * cs * (r - 1) * cs > best) break;
      for (let x = cx - r; x <= cx + r; x++) for (let y = cy - r; y <= cy + r; y++) {
        const edge = x === cx - r || x === cx + r || y === cy - r || y === cy + r;
        for (let z = cz - r; z <= cz + r; z += (edge ? 1 : 2 * r || 1)) {
          const l = this.map.get(key3(x, y, z)); if (!l) continue;
          for (let i = 0; i < l.length; i++) {
            const t = l[i]; if (st[t] === tick) continue; st[t] = tick;
            const a = T[t * 3] * 3, pd = (px - P[a]) * N[t * 3] + (py - P[a + 1]) * N[t * 3 + 1] + (pz - P[a + 2]) * N[t * 3 + 2];
            if (pd * pd >= best) continue;
            const d = closestOnTri(px, py, pz, P, T[t * 3] * 3, T[t * 3 + 1] * 3, T[t * 3 + 2] * 3, _q);
            if (d < best) { best = d; bt = t; out[0] = _q[0]; out[1] = _q[1]; out[2] = _q[2]; }
          }
        }
      }
    }
    out[6] = best;
    return bt;
  };
  // signed distance of p to the collider within R (outside > 0); null when nothing is that close
  Collider.prototype.signed = function (px, py, pz, R, out) {
    const t = this.nearestWide(px, py, pz, R, out); if (t < 0) return null;
    out[7] = t;
    return (px - out[0]) * this.N[t * 3] + (py - out[1]) * this.N[t * 3 + 1] + (pz - out[2]) * this.N[t * 3 + 2];
  };


  // ---------- the body as a distance grid ----------
  // Every grid node knows how far it is from the body's skin (negative inside) and which way is out.
  // Settled layers (an underwrap, a tunic) are stacked on top as a "floor": how far from the skin a cloth
  // point here must stay. Everything is pushed outward from the body, so neighbouring points can never be
  // sent to opposite sides of a thin layer, and a point deep inside still knows the way out.
  function BodyField(P, T, cell, pad) {
    const b = bounds(P), cs = cell, lo = [b.lo[0] - pad, b.lo[1] - pad, b.lo[2] - pad];
    const nx = Math.ceil((b.hi[0] + pad - lo[0]) / cs) + 1, ny = Math.ceil((b.hi[1] + pad - lo[1]) / cs) + 1, nz = Math.ceil((b.hi[2] + pad - lo[2]) / cs) + 1;
    const N = nx * ny * nz;
    this.lo = lo; this.cs = cs; this.nx = nx; this.ny = ny; this.nz = nz; this.pad = pad;
    // orient: a closed body must face outward
    let Tt = T;
    if (signedVolume(P, T) < 0) { Tt = new Uint32Array(T); for (let i = 0; i < Tt.length; i += 3) { const s = Tt[i + 1]; Tt[i + 1] = Tt[i + 2]; Tt[i + 2] = s; } }
    const d2 = new Float64Array(N).fill(Infinity), cp = new Float64Array(N * 3), sg = new Int8Array(N), q = [0, 0, 0, 0, 0, 0];
    const band = 2, e = [0, 0, 0], g = [0, 0, 0], nn = [0, 0, 0];
    const idx = (x, y, z) => (x * ny + y) * nz + z;
    // 1. exact distance near the skin, with the side from the nearest triangle's facing
    for (let t = 0; t < Tt.length; t += 3) {
      const a = Tt[t] * 3, bb = Tt[t + 1] * 3, c = Tt[t + 2] * 3;
      sub(e, P, bb, P, a); sub(g, P, c, P, a); cross(nn, e, g); norm(nn);
      const x0 = Math.max(0, Math.floor((Math.min(P[a], P[bb], P[c]) - lo[0]) / cs) - band), x1 = Math.min(nx - 1, Math.ceil((Math.max(P[a], P[bb], P[c]) - lo[0]) / cs) + band);
      const y0 = Math.max(0, Math.floor((Math.min(P[a + 1], P[bb + 1], P[c + 1]) - lo[1]) / cs) - band), y1 = Math.min(ny - 1, Math.ceil((Math.max(P[a + 1], P[bb + 1], P[c + 1]) - lo[1]) / cs) + band);
      const z0 = Math.max(0, Math.floor((Math.min(P[a + 2], P[bb + 2], P[c + 2]) - lo[2]) / cs) - band), z1 = Math.min(nz - 1, Math.ceil((Math.max(P[a + 2], P[bb + 2], P[c + 2]) - lo[2]) / cs) + band);
      for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) {
        const px = lo[0] + x * cs, py = lo[1] + y * cs, pz = lo[2] + z * cs, k = idx(x, y, z);
        const d = closestOnTri(px, py, pz, P, a, bb, c, q);
        if (d < d2[k]) {
          d2[k] = d; cp[k * 3] = q[0]; cp[k * 3 + 1] = q[1]; cp[k * 3 + 2] = q[2];
          sg[k] = ((px - q[0]) * nn[0] + (py - q[1]) * nn[1] + (pz - q[2]) * nn[2]) < 0 ? -1 : 1;
        }
      }
    }
    // 2. spread the nearest skin point outward to every other node
    const queue = new Int32Array(N * 2); let qh = 0, qt = 0;
    for (let k = 0; k < N; k++) if (d2[k] < Infinity) queue[qt++] = k;
    while (qh < qt) {
      const k = queue[qh++ % queue.length], z = k % nz, y = ((k - z) / nz) % ny, x = (k - z - y * nz) / (ny * nz);
      const sx = cp[k * 3], sy = cp[k * 3 + 1], sz = cp[k * 3 + 2];
      for (let a = -1; a <= 1; a++) for (let bq = -1; bq <= 1; bq++) for (let c = -1; c <= 1; c++) {
        const X = x + a, Y = y + bq, Z = z + c; if (X < 0 || Y < 0 || Z < 0 || X >= nx || Y >= ny || Z >= nz) continue;
        const m = idx(X, Y, Z), dd = (lo[0] + X * cs - sx) ** 2 + (lo[1] + Y * cs - sy) ** 2 + (lo[2] + Z * cs - sz) ** 2;
        if (dd < d2[m] * (1 - 1e-9)) { d2[m] = dd; cp[m * 3] = sx; cp[m * 3 + 1] = sy; cp[m * 3 + 2] = sz; if (qt - qh < queue.length) queue[qt++ % queue.length] = m; }
      }
    }
    // 3. inside or outside: flood from the grid's edge through nodes that are clear of the skin
    //    (works on bodies with small holes, where the facing alone would be fooled); nodes next to the skin keep
    //    the side their nearest triangle gives
    const wall = cs * 0.87, out = new Uint8Array(N); qh = 0; qt = 0;
    const seed = k => { if (!out[k] && Math.sqrt(d2[k]) >= wall) { out[k] = 1; queue[qt++] = k; } };
    for (let x = 0; x < nx; x++) for (let y = 0; y < ny; y++) { seed(idx(x, y, 0)); seed(idx(x, y, nz - 1)); }
    for (let x = 0; x < nx; x++) for (let z = 0; z < nz; z++) { seed(idx(x, 0, z)); seed(idx(x, ny - 1, z)); }
    for (let y = 0; y < ny; y++) for (let z = 0; z < nz; z++) { seed(idx(0, y, z)); seed(idx(nx - 1, y, z)); }
    while (qh < qt) {
      const k = queue[qh++], z = k % nz, y = ((k - z) / nz) % ny, x = (k - z - y * nz) / (ny * nz);
      if (x > 0) seed(k - ny * nz); if (x < nx - 1) seed(k + ny * nz);
      if (y > 0) seed(k - nz); if (y < ny - 1) seed(k + nz);
      if (z > 0) seed(k - 1); if (z < nz - 1) seed(k + 1);
    }
    const D = new Float32Array(N);
    for (let k = 0; k < N; k++) {
      const d = Math.sqrt(d2[k]);
      D[k] = d < wall * 2 ? d * (sg[k] || 1) : (out[k] ? d : -d);
    }
    this.D = D; this.F = new Float32Array(N); this.T = Tt; this.P = P;
  }
  // distance from the skin at p (trilinear), and the way out (gradient). out=[d, gx, gy, gz]; false outside the grid
  BodyField.prototype.sample = function (px, py, pz, out, which) {
    const cs = this.cs, fx = (px - this.lo[0]) / cs, fy = (py - this.lo[1]) / cs, fz = (pz - this.lo[2]) / cs;
    const ix = Math.floor(fx), iy = Math.floor(fy), iz = Math.floor(fz), nx = this.nx, ny = this.ny, nz = this.nz;
    if (ix < 0 || iy < 0 || iz < 0 || ix >= nx - 1 || iy >= ny - 1 || iz >= nz - 1) { out[0] = Infinity; out[1] = out[2] = out[3] = 0; return false; }
    const u = fx - ix, v = fy - iy, w = fz - iz, G = which || this.D, sy = nz, sx = ny * nz, k = ix * sx + iy * sy + iz;
    const c000 = G[k], c001 = G[k + 1], c010 = G[k + sy], c011 = G[k + sy + 1], c100 = G[k + sx], c101 = G[k + sx + 1], c110 = G[k + sx + sy], c111 = G[k + sx + sy + 1];
    const c00 = c000 + (c001 - c000) * w, c01 = c010 + (c011 - c010) * w, c10 = c100 + (c101 - c100) * w, c11 = c110 + (c111 - c110) * w;
    const c0 = c00 + (c01 - c00) * v, c1 = c10 + (c11 - c10) * v;
    out[0] = c0 + (c1 - c0) * u;
    let gx = c1 - c0;
    let gy = (1 - u) * (c01 - c00) + u * (c11 - c10);
    let gz = (1 - u) * ((1 - v) * (c001 - c000) + v * (c011 - c010)) + u * ((1 - v) * (c101 - c100) + v * (c111 - c110));
    const l = Math.hypot(gx, gy, gz) || 1; out[1] = gx / l; out[2] = gy / l; out[3] = gz / l;
    return true;
  };
  BodyField.prototype.clearLayers = function () { this.F.fill(0); };
  // after stacking: the floor falls away from a layer's edge as a slope rather than a cliff, so cloth lying across
  // the edge of a layer below (a belt's rim, a crumpled underlayer) rests on it instead of buzzing between two heights
  BodyField.prototype.smoothLayers = function (slope) {
    if (BREAK_RAMP) return;
    const F = this.F, nx = this.nx, ny = this.ny, nz = this.nz, sx = ny * nz, sy = nz, d1 = this.cs * slope, d2 = d1 * Math.SQRT2;
    for (let pass = 0; pass < 2; pass++) {
      const st = pass === 0 ? 1 : -1;
      for (let x = st > 0 ? 0 : nx - 1; x >= 0 && x < nx; x += st) for (let y = st > 0 ? 0 : ny - 1; y >= 0 && y < ny; y += st) for (let z = st > 0 ? 0 : nz - 1; z >= 0 && z < nz; z += st) {
        const k = x * sx + y * sy + z; let v = F[k];
        const okx = x - st >= 0 && x - st < nx, oky = y - st >= 0 && y - st < ny, okz = z - st >= 0 && z - st < nz;
        if (okx) { const w = F[k - st * sx] - d1; if (w > v) v = w; }
        if (oky) { const w = F[k - st * sy] - d1; if (w > v) v = w; }
        if (okz) { const w = F[k - st] - d1; if (w > v) v = w; }
        if (okx && oky) { const w = F[k - st * sx - st * sy] - d2; if (w > v) v = w; }
        if (okx && okz) { const w = F[k - st * sx - st] - d2; if (w > v) v = w; }
        if (oky && okz) { const w = F[k - st * sy - st] - d2; if (w > v) v = w; }
        F[k] = v;
      }
    }
  };
  // stack a settled layer: wherever it lies, cloth under it (toward the skin) must stay at least its height + thick
  // from the skin. P: the layer's points (world), reach: how far to the side each point covers
  BodyField.prototype.addLayer = function (P, thick, reach) {
    const s = [0, 0, 0, 0], cs = this.cs, F = this.F, nx = this.nx, ny = this.ny, nz = this.nz, r = Math.max(1, Math.ceil(reach / cs));
    for (let i = 0; i < P.length; i += 3) {
      let x = P[i], y = P[i + 1], z = P[i + 2];
      if (!this.sample(x, y, z, s)) continue;
      const h = Math.max(0, s[0]) + thick;
      for (let it = 0; it < 400; it++) {
        const ix = Math.round((x - this.lo[0]) / cs), iy = Math.round((y - this.lo[1]) / cs), iz = Math.round((z - this.lo[2]) / cs);
        for (let a = -r; a <= r; a++) for (let b = -r; b <= r; b++) for (let c = -r; c <= r; c++) {
          if (a * a + b * b + c * c > r * r + 0.5) continue;
          const X = ix + a, Y = iy + b, Z = iz + c; if (X < 0 || Y < 0 || Z < 0 || X >= nx || Y >= ny || Z >= nz) continue;
          const k = (X * ny + Y) * nz + Z; if (F[k] < h) F[k] = h;
        }
        if (!this.sample(x, y, z, s) || s[0] <= 0) break;
        const st = Math.min(cs, s[0]); x -= s[1] * st; y -= s[2] * st; z -= s[3] * st;
      }
    }
  };
  // how many points sit inside the skin, deeper than tol
  BodyField.prototype.insideCount = function (x, tol) {
    let k = 0; const s = [0, 0, 0, 0];
    for (let i = 0; i < x.length; i += 3) if (this.sample(x[i], x[i + 1], x[i + 2], s) && s[0] < -tol) k++;
    return k;
  };
  // push every point closer than gap out along the way out (used for solids' check and for the full mesh)
  // (deep: also counts, in this.lastDeep, the points that were more than that far in, before the push)
  BodyField.prototype.pushOut = function (x, gap, skip, deep) {
    let k = 0, kd = 0; const s = [0, 0, 0, 0], dd = deep === undefined ? Infinity : -deep;
    for (let i = 0; i < x.length / 3; i++) {
      if (skip && skip[i]) continue;
      const j = i * 3; if (!this.sample(x[j], x[j + 1], x[j + 2], s) || s[0] >= gap) continue;
      if (s[0] < dd) kd++;
      const p = gap - s[0]; x[j] += s[1] * p; x[j + 1] += s[2] * p; x[j + 2] += s[3] * p; k++;
    }
    this.lastDeep = kd;
    return k;
  };

  // the drawn cloth against the skin's own triangles, not the grid: a small sharp shape (a nipple, a knuckle) is finer
  // than the grid and can show through cloth that the grid says is outside. Points near the skin are set at least
  // `gap` out from the nearest triangle. Returns how many moved.
  const _qx = [0, 0, 0, 0, 0, 0];
  BodyField.prototype.exactOut = function (x, gap) {
    if (BREAK_EXACT) return 0;
    const P = this.P, T = this.T, h = this.cs;
    if (!this._tri) {
      const m = new Map();
      for (let t = 0; t < T.length; t += 3) {
        const a = T[t] * 3, b = T[t + 1] * 3, c = T[t + 2] * 3;
        const x0 = Math.floor(Math.min(P[a], P[b], P[c]) / h), x1 = Math.floor(Math.max(P[a], P[b], P[c]) / h);
        const y0 = Math.floor(Math.min(P[a + 1], P[b + 1], P[c + 1]) / h), y1 = Math.floor(Math.max(P[a + 1], P[b + 1], P[c + 1]) / h);
        const z0 = Math.floor(Math.min(P[a + 2], P[b + 2], P[c + 2]) / h), z1 = Math.floor(Math.max(P[a + 2], P[b + 2], P[c + 2]) / h);
        for (let i = x0; i <= x1; i++) for (let j = y0; j <= y1; j++) for (let k = z0; k <= z1; k++) { const key = i + "," + j + "," + k; let l = m.get(key); if (!l) m.set(key, l = []); l.push(t); }
      }
      this._tri = m;
    }
    const m = this._tri, s = [0, 0, 0, 0]; let moved = 0;
    for (let i = 0; i < x.length / 3; i++) {
      const j = i * 3, px = x[j], py = x[j + 1], pz = x[j + 2];
      if (!this.sample(px, py, pz, s) || s[0] > h * 1.5) continue;
      const cx = Math.floor(px / h), cy = Math.floor(py / h), cz = Math.floor(pz / h);
      let bd = Infinity, bt = -1, qx = 0, qy = 0, qz = 0;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (let c = -1; c <= 1; c++) {
        const l = m.get((cx + a) + "," + (cy + b) + "," + (cz + c)); if (!l) continue;
        for (const t of l) { const d = closestOnTri(px, py, pz, P, T[t] * 3, T[t + 1] * 3, T[t + 2] * 3, _qx); if (d < bd) { bd = d; bt = t; qx = _qx[0]; qy = _qx[1]; qz = _qx[2]; } }
      }
      if (bt < 0) continue;
      const a = T[bt] * 3, b = T[bt + 1] * 3, c = T[bt + 2] * 3;
      const ex = P[b] - P[a], ey = P[b + 1] - P[a + 1], ez = P[b + 2] - P[a + 2], fx = P[c] - P[a], fy = P[c + 1] - P[a + 1], fz = P[c + 2] - P[a + 2];
      let nx = ey * fz - ez * fy, ny = ez * fx - ex * fz, nz = ex * fy - ey * fx; const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
      const dx = px - qx, dy = py - qy, dz = pz - qz, d = Math.sqrt(bd), side = dx * nx + dy * ny + dz * nz;
      const out = side >= 0 ? d : -d; if (out >= gap) continue;
      // outward: away from the skin when outside, back through it when inside; the face's own facing when on it
      let ox, oy, oz; if (d > 1e-7) { const sg = side >= 0 ? 1 : -1; ox = dx / d * sg; oy = dy / d * sg; oz = dz / d * sg; } else { ox = nx; oy = ny; oz = nz; }
      x[j] = qx + ox * gap; x[j + 1] = qy + oy * gap; x[j + 2] = qz + oz * gap; moved++;
    }
    return moved;
  };

  // small parts through the cloth's faces (Joel 4 Dec: "thumbs are clipping through the sleeves"): a thumb is thinner than the
  // cloth's points are apart, so a face can pass through it though every point of the cloth is outside the skin. edges: pairs
  // of skin points (a hand's triangle edges, see GarmentCore.handEdges) that must not cross the cloth; x, T: the cloth, its faces
  // facing out of the garment. For each skin edge through a face, the face is moved out (its own facing) until the outer end
  // of the edge is `gap` behind it, most at the crossing; a few rounds, as a thumb's tip lies further out than its middle.
  // Returns how many skin edges still cross the cloth.
  BodyField.prototype.edgesOut = function (x, T, edges, gap, rounds) {
    if (BRK.includes("edgesout") || !edges || !edges.length) return 0;
    const P = this.P; let lx = Infinity, ly = Infinity, lz = Infinity, hx = -Infinity, hy = -Infinity, hz = -Infinity;
    for (let k = 0; k < edges.length; k++) { const i = edges[k] * 3; lx = Math.min(lx, P[i]); hx = Math.max(hx, P[i]); ly = Math.min(ly, P[i + 1]); hy = Math.max(hy, P[i + 1]); lz = Math.min(lz, P[i + 2]); hz = Math.max(hz, P[i + 2]); }
    const pad = 0.05 / 0.01 * this.cs, cell = 2 * this.cs; lx -= pad; ly -= pad; lz -= pad; hx += pad; hy += pad; hz += pad;
    let left = 0;
    for (let r = 0; r < (rounds || 4); r++) {
      const grid = new Map(), key = (i, j, k) => i + "," + j + "," + k;
      for (let t = 0; t < T.length; t += 3) { const a = T[t] * 3, b = T[t + 1] * 3, c = T[t + 2] * 3;
        const x0 = Math.min(x[a], x[b], x[c]), x1 = Math.max(x[a], x[b], x[c]), y0 = Math.min(x[a + 1], x[b + 1], x[c + 1]), y1 = Math.max(x[a + 1], x[b + 1], x[c + 1]), z0 = Math.min(x[a + 2], x[b + 2], x[c + 2]), z1 = Math.max(x[a + 2], x[b + 2], x[c + 2]);
        if (x1 < lx || x0 > hx || y1 < ly || y0 > hy || z1 < lz || z0 > hz) continue;
        for (let i = Math.floor(x0 / cell); i <= Math.floor(x1 / cell); i++) for (let j = Math.floor(y0 / cell); j <= Math.floor(y1 / cell); j++) for (let k = Math.floor(z0 / cell); k <= Math.floor(z1 / cell); k++) { const q = key(i, j, k); let l = grid.get(q); if (!l) grid.set(q, l = []); l.push(t); } }
      left = 0; const done = new Set();
      for (let e = 0; e < edges.length; e += 2) { const p = edges[e] * 3, q = edges[e + 1] * 3, tried = new Set();
        for (let i = Math.floor(Math.min(P[p], P[q]) / cell); i <= Math.floor(Math.max(P[p], P[q]) / cell); i++) for (let j = Math.floor(Math.min(P[p + 1], P[q + 1]) / cell); j <= Math.floor(Math.max(P[p + 1], P[q + 1]) / cell); j++) for (let k = Math.floor(Math.min(P[p + 2], P[q + 2]) / cell); k <= Math.floor(Math.max(P[p + 2], P[q + 2]) / cell); k++) {
          const l = grid.get(key(i, j, k)); if (!l) continue;
          for (const t of l) { if (tried.has(t)) continue; tried.add(t); const a = T[t] * 3, b = T[t + 1] * 3, c = T[t + 2] * 3;
            const ex = x[b] - x[a], ey = x[b + 1] - x[a + 1], ez = x[b + 2] - x[a + 2], fx = x[c] - x[a], fy = x[c + 1] - x[a + 1], fz = x[c + 2] - x[a + 2];
            let nx = ey * fz - ez * fy, ny = ez * fx - ex * fz, nz = ex * fy - ey * fx; const nl = Math.hypot(nx, ny, nz); if (nl < 1e-12) continue; nx /= nl; ny /= nl; nz /= nl;
            const hp = (P[p] - x[a]) * nx + (P[p + 1] - x[a + 1]) * ny + (P[p + 2] - x[a + 2]) * nz, hq = (P[q] - x[a]) * nx + (P[q + 1] - x[a + 1]) * ny + (P[q + 2] - x[a + 2]) * nz;
            if ((hp > 0) === (hq > 0)) continue;
            const s0 = hp / (hp - hq), cx = P[p] + (P[q] - P[p]) * s0, cy = P[p + 1] + (P[q + 1] - P[p + 1]) * s0, cz = P[p + 2] + (P[q + 2] - P[p + 2]) * s0;
            // where the edge passes the face's plane, in the face's own corners (barycentric); outside the face: no crossing
            const d00 = ex * ex + ey * ey + ez * ez, d01 = ex * fx + ey * fy + ez * fz, d11 = fx * fx + fy * fy + fz * fz, wx = cx - x[a], wy = cy - x[a + 1], wz = cz - x[a + 2];
            const d20 = wx * ex + wy * ey + wz * ez, d21 = wx * fx + wy * fy + wz * fz, den = d00 * d11 - d01 * d01; if (Math.abs(den) < 1e-18) continue;
            const v = (d11 * d20 - d01 * d21) / den, w = (d00 * d21 - d01 * d20) / den, u0 = 1 - v - w; if (v < 0 || w < 0 || u0 < 0) continue;
            left++; if (done.has(t)) continue; done.add(t);
            // the face goes out past the edge's outer end (the one in front of it) by gap, weighted to its corners
            const need = Math.max(hp, hq) + gap, ws = [u0, v, w], s2 = u0 * u0 + v * v + w * w;
            [a, b, c].forEach((o, k) => { const m = need * ws[k] / s2; x[o] += nx * m; x[o + 1] += ny * m; x[o + 2] += nz * m; });
          } } }
      if (!left) break;
    }
    return left;
  };

  // the other way round: a small sharp shape of skin (a nipple) can stand up between the drawn cloth's points and
  // show through the middle of a face though every point is outside. Each skin point that the cloth covers is checked
  // against the cloth's height over it (from the cloth points round it); where that is under `gap`, the cloth round it
  // is lifted, most at the middle. Returns how many skin points were covered too thinly.
  BodyField.prototype.tipsOut = function (x, gap, R) {
    if (BRK.includes("tipsout")) return 0;
    const P = this.P, T = this.T, nv = P.length / 3;
    if (!this._vn) { const N = new Float32Array(nv * 3);
      for (let t = 0; t < T.length; t += 3) { const a = T[t] * 3, b = T[t + 1] * 3, c = T[t + 2] * 3, ex = P[b] - P[a], ey = P[b + 1] - P[a + 1], ez = P[b + 2] - P[a + 2], fx = P[c] - P[a], fy = P[c + 1] - P[a + 1], fz = P[c + 2] - P[a + 2];
        const nx = ey * fz - ez * fy, ny = ez * fx - ex * fz, nz = ex * fy - ey * fx; for (const q of [a, b, c]) { N[q] += nx; N[q + 1] += ny; N[q + 2] += nz; } }
      for (let i = 0; i < nv; i++) { const l = Math.hypot(N[i * 3], N[i * 3 + 1], N[i * 3 + 2]) || 1; N[i * 3] /= l; N[i * 3 + 1] /= l; N[i * 3 + 2] /= l; }
      this._vn = N; }
    const N = this._vn, n = x.length / 3, cell = R, grid = new Map(), key = (i, j, k) => i + "," + j + "," + k;
    for (let i = 0; i < n; i++) { const k = key(Math.floor(x[i * 3] / cell), Math.floor(x[i * 3 + 1] / cell), Math.floor(x[i * 3 + 2] / cell)); let l = grid.get(k); if (!l) grid.set(k, l = []); l.push(i); }
    let thin = 0;
    for (let v = 0; v < nv; v++) {
      const px = P[v * 3], py = P[v * 3 + 1], pz = P[v * 3 + 2], nx = N[v * 3], ny = N[v * 3 + 1], nz = N[v * 3 + 2];
      const cx = Math.floor(px / cell), cy = Math.floor(py / cell), cz = Math.floor(pz / cell), near = [];
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (let c = -1; c <= 1; c++) { const l = grid.get(key(cx + a, cy + b, cz + c)); if (l) for (const i of l) near.push(i); }
      if (near.length < 4) continue;
      let sw = 0, sh = 0, quad = 0; const got = [];
      for (const i of near) {
        const dx = x[i * 3] - px, dy = x[i * 3 + 1] - py, dz = x[i * 3 + 2] - pz, h = dx * nx + dy * ny + dz * nz;
        if (h < -gap * 3 || h > R) continue; // another layer, or a fold far off
        const lx = dx - h * nx, ly = dy - h * ny, lz = dz - h * nz, r2 = (lx * lx + ly * ly + lz * lz) / (R * R); if (r2 >= 1) continue;
        const w = (1 - r2) * (1 - r2); sw += w; sh += w * h; got.push(i, w);
        // which way round the skin point the cloth point lies (the cloth must be on all sides, not only to one side)
        const ux = Math.abs(nx) < 0.9 ? 1 : 0, uy = ux ? 0 : 1; let ax = uy * nz, ay = -ux * nz, az = ux * ny - uy * nx; const al = Math.hypot(ax, ay, az) || 1; ax /= al; ay /= al; az /= al;
        const bx = ny * az - nz * ay, by = nz * ax - nx * az, bz = nx * ay - ny * ax, sa = lx * ax + ly * ay + lz * az, sb = lx * bx + ly * by + lz * bz;
        quad |= 1 << ((sa >= 0 ? 0 : 1) + (sb >= 0 ? 0 : 2));
      }
      if (quad !== 15 || sw < 1e-6) continue; // skin past the cloth's edge is not covered by it
      const H = sh / sw; if (H >= gap) continue;
      // each point is lifted by need x its weight, scaled so the cloth's height over the skin point rises by `need`
      thin++; let sw2 = 0; for (let k = 1; k < got.length; k += 2) sw2 += got[k] * got[k]; const need = (gap - H + 0.0002 * R / 0.012) * sw / sw2;
      for (let k = 0; k < got.length; k += 2) { const i = got[k], w = Math.min(1, got[k + 1] * sw / sw2) / (sw / sw2); x[i * 3] += nx * need * w; x[i * 3 + 1] += ny * need * w; x[i * 3 + 2] += nz * need * w; }
    }
    return thin;
  };

  // ---------- the cloth itself ----------
  // opts: {stretch, bend (0 stiff .. 1 floppy), gap, friction, damping, scale}
  function Cloth(proxy, opts) {
    const P = proxy.P, T = proxy.tris, n = P.length / 3;
    this.n = n; this.T = T;
    this.x = new Float32Array(P); this.prev = new Float32Array(P); this.v = new Float32Array(n * 3);
    this.rest = new Float32Array(P);           // the shape it was made in
    this.w = new Float32Array(n).fill(1);      // 1 / mass; 0 = held
    this.pin = new Uint8Array(n);              // pinned by the user
    this.hold = new Uint8Array(n);             // held by the cursor
    this.holdTo = new Float32Array(n * 3);
    this.contact = new Uint8Array(n);
    this.cn = new Float32Array(n * 3);         // the way out at each touching point
    this.side = new Int8Array(n);              // which side of an open layer a point is on (0 = not near one)
    this.opts = Object.assign({ bend: 0.5, gap: 0.006, friction: 0.5, damping: 0.02, stretchGive: 0.0 }, opts || {});
    // edges and bends
    const ek = new Map(), edges = [], opp = [];
    for (let t = 0; t < T.length / 3; t++) {
      for (let k = 0; k < 3; k++) {
        const a = T[t * 3 + k], b = T[t * 3 + (k + 1) % 3], c = T[t * 3 + (k + 2) % 3];
        const key = a < b ? a * n + b : b * n + a;
        const e = ek.get(key);
        if (e === undefined) { ek.set(key, edges.length / 2); edges.push(Math.min(a, b), Math.max(a, b)); opp.push(c, -1); }
        else if (opp[e * 2 + 1] === -1) opp[e * 2 + 1] = c;
      }
    }
    this.nTies = proxy.ties ? proxy.ties.length / 2 : 0;
    if (proxy.ties) for (let k = 0; k < proxy.ties.length; k += 2) { edges.push(proxy.ties[k], proxy.ties[k + 1]); opp.push(-1, -1); }
    this.E = new Uint32Array(edges);
    this.L = new Float32Array(edges.length / 2);
    for (let e = 0; e < this.L.length; e++) this.L[e] = dist(P, this.E[e * 2], this.E[e * 2 + 1]);
    this.size = new Float32Array(this.L.length).fill(1);     // tighten / loosen per edge
    const bends = [];
    for (let e = 0; e < opp.length / 2; e++) if (opp[e * 2 + 1] >= 0) bends.push(opp[e * 2], opp[e * 2 + 1]);
    this.B = new Uint32Array(bends);
    this.BL = new Float32Array(bends.length / 2);
    for (let b = 0; b < this.BL.length; b++) this.BL[b] = dist(P, this.B[b * 2], this.B[b * 2 + 1]);
    // which bends belong to which edge, for tightening: a bend shrinks with the mean of its two ends' edges
    let sum = 0; for (let e = 0; e < this.L.length; e++) sum += this.L[e];
    this.meanEdge = this.L.length ? sum / this.L.length : 0.01;
    this.lambdaE = new Float32Array(this.L.length); this.lambdaB = new Float32Array(this.BL.length);
    this.edgeOf = buildEdgeIndex(this.E, n);
    this.bendSize = new Float32Array(this.BL.length).fill(1);
    // hem memory (24 Nov 19:48: "edges need to lock themselves and always bounce back ... i shouldn't be able to mess
    // up the hems beyond repair moving around with the hand"): each point within two rows of an open edge remembers the
    // shape of the cloth round it (five rows each way) as fitted. Every step the best turn (and even size) of that
    // remembered patch onto where the cloth is now is found, and the point is drawn part of the way to its place in it:
    // a folded, rolled or crumpled hem is pulled back out flat as it was, the garment still moves and drapes as a whole,
    // and the body and other layers still have the last word
    { const deg = new Uint8Array(n), nb = Array.from({ length: n }, () => []), nE = edges.length / 2 - this.nTies;
      for (let e = 0; e < nE; e++) { const a = edges[e * 2], b = edges[e * 2 + 1]; nb[a].push(b); nb[b].push(a); if (opp[e * 2 + 1] === -1) { deg[a] = 1; deg[b] = 1; } }
      const ring = new Int8Array(n).fill(-1), q = []; for (let i = 0; i < n; i++) if (deg[i]) { ring[i] = 0; q.push(i); }
      for (let h = 0; h < q.length; h++) { const i = q[h]; if (ring[i] >= 2) continue; for (const j of nb[i]) if (ring[j] < 0) { ring[j] = ring[i] + 1; q.push(j); } }
      const cen = [], st = [0], mem = [], dd = new Int8Array(n).fill(-1);
      for (let i = 0; i < n; i++) { if (ring[i] < 0 || ring[i] > 2) continue; const vis = [i]; dd[i] = 0;
        for (let h = 0; h < vis.length; h++) { const a = vis[h]; if (dd[a] >= 5) continue; for (const b of nb[a]) if (dd[b] < 0) { dd[b] = dd[a] + 1; vis.push(b); } }
        let inner = 0; for (const a of vis) { dd[a] = -1; if (ring[a] < 0) inner++; }
        // a strap, a cord or a thin band is all edge: it has no inside to remember a hem against and is left to bend
        if (vis.length < 6 || inner < 0.3 * vis.length) continue; cen.push(i); for (const a of vis) mem.push(a); st.push(mem.length); }
      this.hemC = new Uint32Array(cen); this.hemSt = new Uint32Array(st); this.hemM = new Uint32Array(mem); this.hemQ = new Float32Array(cen.length * 4); for (let k = 0; k < cen.length; k++) this.hemQ[k * 4 + 3] = 1;
      this.memX = new Float32Array(P); }
  }
  // the hem's remembered shape becomes the cloth as it is now (with every other length, when a fitted shape becomes its own)
  // (a piece only remembers once it has been fitted: until then it drapes and settles freely)
  Cloth.prototype.hemFromCurrent = function () { if (this.memX) { this.memX.set(this.x); this.hemOn = true; } };
  Cloth.prototype.solveHem = function (stiff) {
    const x = this.x, M = this.memX, C = this.hemC, St = this.hemSt, L = this.hemM, Q = this.hemQ, A = new Float64Array(9), R = new Float64Array(9), n = this.n;
    const G = this._hemG || (this._hemG = new Float32Array(n * 3)), Gn = this._hemN || (this._hemN = new Uint16Array(n)); G.fill(0); Gn.fill(0);
    for (let k = 0; k < C.length; k++) {
      const i = C[k], s0 = St[k], s1 = St[k + 1], m = s1 - s0;
      let cx = 0, cy = 0, cz = 0, mx = 0, my = 0, mz = 0; for (let r = s0; r < s1; r++) { const j = L[r] * 3; cx += x[j]; cy += x[j + 1]; cz += x[j + 2]; mx += M[j]; my += M[j + 1]; mz += M[j + 2]; }
      cx /= m; cy /= m; cz /= m; mx /= m; my /= m; mz /= m; A.fill(0); let sx = 0, sm = 0;
      for (let r = s0; r < s1; r++) { const j = L[r] * 3, px = x[j] - cx, py = x[j + 1] - cy, pz = x[j + 2] - cz, qx = M[j] - mx, qy = M[j + 1] - my, qz = M[j + 2] - mz;
        A[0] += px * qx; A[1] += px * qy; A[2] += px * qz; A[3] += py * qx; A[4] += py * qy; A[5] += py * qz; A[6] += pz * qx; A[7] += pz * qy; A[8] += pz * qz; sx += px * px + py * py + pz * pz; sm += qx * qx + qy * qy + qz * qz; }
      // the turn: found by small steps from the last one (works for a flat patch too)
      let qa = Q[k * 4], qb = Q[k * 4 + 1], qc = Q[k * 4 + 2], qd = Q[k * 4 + 3];
      for (let it = 0; it < 30; it++) {
        R[0] = 1 - 2 * (qb * qb + qc * qc); R[1] = 2 * (qa * qb - qc * qd); R[2] = 2 * (qa * qc + qb * qd); R[3] = 2 * (qa * qb + qc * qd); R[4] = 1 - 2 * (qa * qa + qc * qc); R[5] = 2 * (qb * qc - qa * qd); R[6] = 2 * (qa * qc - qb * qd); R[7] = 2 * (qb * qc + qa * qd); R[8] = 1 - 2 * (qa * qa + qb * qb);
        // columns: R's c-th column crossed with A's c-th column
        let ox = 0, oy = 0, oz = 0, dt = 0; for (let c = 0; c < 3; c++) { const rx = R[c], ry = R[3 + c], rz = R[6 + c], ax = A[c], ay = A[3 + c], az = A[6 + c]; ox += ry * az - rz * ay; oy += rz * ax - rx * az; oz += rx * ay - ry * ax; dt += rx * ax + ry * ay + rz * az; }
        const f = 1 / (Math.abs(dt) + 1e-12); ox *= f; oy *= f; oz *= f; const w = Math.hypot(ox, oy, oz); if (w < 1e-9) break;
        const h = Math.sin(w / 2) / w, ea = ox * h, eb = oy * h, ec = oz * h, ed = Math.cos(w / 2);
        const na = ed * qa + ea * qd + eb * qc - ec * qb, nb2 = ed * qb - ea * qc + eb * qd + ec * qa, nc = ed * qc + ea * qb - eb * qa + ec * qd, nd = ed * qd - ea * qa - eb * qb - ec * qc, nl = Math.hypot(na, nb2, nc, nd) || 1;
        qa = na / nl; qb = nb2 / nl; qc = nc / nl; qd = nd / nl;
      }
      Q[k * 4] = qa; Q[k * 4 + 1] = qb; Q[k * 4 + 2] = qc; Q[k * 4 + 3] = qd;
      R[0] = 1 - 2 * (qb * qb + qc * qc); R[1] = 2 * (qa * qb - qc * qd); R[2] = 2 * (qa * qc + qb * qd); R[3] = 2 * (qa * qb + qc * qd); R[4] = 1 - 2 * (qa * qa + qc * qc); R[5] = 2 * (qb * qc - qa * qd); R[6] = 2 * (qa * qc - qb * qd); R[7] = 2 * (qb * qc + qa * qd); R[8] = 1 - 2 * (qa * qa + qb * qb);
      // every point of the patch is drawn toward its remembered place (each point by the mean of its patches' pulls)
      for (let r = s0; r < s1; r++) { const v = L[r], j = v * 3, qx = M[j] - mx, qy = M[j + 1] - my, qz = M[j + 2] - mz;
        G[j] += cx + R[0] * qx + R[1] * qy + R[2] * qz - x[j]; G[j + 1] += cy + R[3] * qx + R[4] * qy + R[5] * qz - x[j + 1]; G[j + 2] += cz + R[6] * qx + R[7] * qy + R[8] * qz - x[j + 2]; Gn[v]++; }
    }
    // moved without gaining speed from it (the pull never feeds itself and sets the cloth drifting)
    const pv = this.prev; for (let v = 0; v < n; v++) { if (!Gn[v] || this.pin[v] || this.hold[v]) continue; const j = v * 3, f = stiff / Gn[v], dx = G[j] * f, dy = G[j + 1] * f, dz = G[j + 2] * f; x[j] += dx; x[j + 1] += dy; x[j + 2] += dz; pv[j] += dx; pv[j + 1] += dy; pv[j + 2] += dz; }
  };
  function dist(P, a, b) { return Math.hypot(P[a * 3] - P[b * 3], P[a * 3 + 1] - P[b * 3 + 1], P[a * 3 + 2] - P[b * 3 + 2]); }
  function buildEdgeIndex(E, n) {
    const cnt = new Uint32Array(n + 1);
    for (let i = 0; i < E.length; i++) cnt[E[i] + 1]++;
    for (let i = 0; i < n; i++) cnt[i + 1] += cnt[i];
    const list = new Uint32Array(E.length), fill = cnt.slice();
    for (let e = 0; e < E.length / 2; e++) { list[fill[E[e * 2]]++] = e; list[fill[E[e * 2 + 1]]++] = e; }
    return { cnt, list };
  }

  // Angle-based bending (the isometric model: a flat rest shape, one constraint per inner edge on the curvature across it,
  // weighted by the cotangents of the two triangles round the edge and by their area, so a 2 cm and a 1 cm mesh of the same
  // cloth bend alike). flat: per vertex its flat coordinates (2 per vertex), bendLen: the cloth's bending length in model
  // units (how far a strip sticks out flat before gravity wins: stiff felt ~4 cm, wool ~2.5, silk ~1), g: gravity's size.
  Cloth.prototype.setIsoBend = function (flat, bendLen, g) {
    const T = this.T, n = this.n, map = new Map(), A = new Float64Array(n);
    const ta = (a, b, c) => Math.abs((flat[b * 2] - flat[a * 2]) * (flat[c * 2 + 1] - flat[a * 2 + 1]) - (flat[c * 2] - flat[a * 2]) * (flat[b * 2 + 1] - flat[a * 2 + 1])) / 2;
    for (let t = 0; t < T.length; t += 3) { const a = T[t], b = T[t + 1], c = T[t + 2], ar = ta(a, b, c); A[a] += ar / 3; A[b] += ar / 3; A[c] += ar / 3;
      for (let k = 0; k < 3; k++) { const p = T[t + k], q = T[t + (k + 1) % 3], o = T[t + (k + 2) % 3], key = p < q ? p * n + q : q * n + p, l = map.get(key); if (l) l.push(o, ar); else map.set(key, [Math.min(p, q), Math.max(p, q), o, ar]); } }
    const cot = (o, a, b) => { const ux = flat[a * 2] - flat[o * 2], uy = flat[a * 2 + 1] - flat[o * 2 + 1], vx = flat[b * 2] - flat[o * 2], vy = flat[b * 2 + 1] - flat[o * 2 + 1]; return (ux * vx + uy * vy) / (Math.abs(ux * vy - uy * vx) || 1e-12); };
    const IB = [], IK = [], IW = [];
    for (const l of map.values()) { if (l.length !== 6) continue; const [x0, x1, x2, a0, x3, a1] = l;
      const c0a = cot(x0, x1, x2), c1a = cot(x1, x0, x2), c0b = cot(x0, x1, x3), c1b = cot(x1, x0, x3);
      IB.push(x0, x1, x2, x3); IK.push(c1a + c1b, c0a + c0b, -c0a - c1a, -c0b - c1b);
      // compliance (before the step's 1/h^2): (A0 + A1) x the points' mass / (3 x bending stiffness), with mass per area and
      // stiffness per mass in one: stiffness / density = g x bendLen^3
      const av = (A[x0] + A[x1] + A[x2] + A[x3]) / 4; IW.push((a0 + a1) * av / (3 * g * bendLen * bendLen * bendLen)); }
    this.IB = new Uint32Array(IB); this.IK = new Float32Array(IK); this.IW = new Float32Array(IW); this.Il = new Float32Array(IW.length * 3); this.Ioff = new Uint8Array(IW.length);
    // check: a flat sheet has no curvature (each stencil sums the flat points to zero)
    let worst = 0; for (let b = 0; b < IW.length; b++) for (let c = 0; c < 2; c++) { let v = 0, m = 0; for (let k = 0; k < 4; k++) { v += IK[b * 4 + k] * flat[IB[b * 4 + k] * 2 + c]; m += Math.abs(IK[b * 4 + k] * flat[IB[b * 4 + k] * 2 + c]); } worst = Math.max(worst, Math.abs(v) / (m || 1)); }
    return worst;
  };
  Cloth.prototype.solveIso = function (h2) {
    const x = this.x, IB = this.IB, IK = this.IK, IW = this.IW, L = this.Il, off = this.Ioff;
    for (let b = 0; b < IW.length; b++) { if (off[b]) continue; const i4 = b * 4;
      let den = 0, cx = 0, cy = 0, cz = 0; const ws = _w4;
      for (let k = 0; k < 4; k++) { const v = IB[i4 + k], kk = IK[i4 + k], w = this.pin[v] || this.hold[v] ? 0 : this.w[v]; ws[k] = w; den += w * kk * kk; cx += kk * x[v * 3]; cy += kk * x[v * 3 + 1]; cz += kk * x[v * 3 + 2]; }
      if (den === 0) continue; const al = IW[b] / h2, l3 = b * 3;
      const dx = (-cx - al * L[l3]) / (den + al), dy = (-cy - al * L[l3 + 1]) / (den + al), dz = (-cz - al * L[l3 + 2]) / (den + al);
      L[l3] += dx; L[l3 + 1] += dy; L[l3 + 2] += dz;
      for (let k = 0; k < 4; k++) { const v = IB[i4 + k], f = ws[k] * IK[i4 + k]; if (!f) continue; x[v * 3] += f * dx; x[v * 3 + 1] += f * dy; x[v * 3 + 2] += f * dz; } }
  };
  const _w4 = [0, 0, 0, 0];

  Cloth.prototype.held = function (i) { return this.pin[i] || this.hold[i]; };

  // one frame. world: {gravity:[x,y,z], collider, steps}
  Cloth.prototype.step = function (dt, world) {
    const steps = world.steps || 10, h = dt / steps, n = this.n, x = this.x, prev = this.prev, v = this.v;
    const g = world.gravity, o = this.opts, field = world.field || null, fv = [0, 0, 0];
    // damping is a rate per second, so the feel does not change with the number of substeps
    const damp = BREAK_DAMP ? Math.max(0, 1 - o.damping) : Math.exp(-o.damping * 600 * h);
    // speed limit: no point moves more than this in one substep (stops fast cloth jumping through the skin)
    const maxMove = world.sdf ? Math.max(o.gap, this.meanEdge * 0.25) * 0.75 : Infinity, mm2 = maxMove * maxMove;
    this.updateTethers();
    const bendC = Math.pow(10, -9 + 7 * o.bend) / (h * h); // compliance / h^2: 0 = stiff paper, 1 = silk
    const stretchC = (o.stretchGive || 1e-9) / (h * h);
    for (let s = 0; s < steps; s++) {
      for (let i = 0; i < n; i++) {
        const j = i * 3;
        prev[j] = x[j]; prev[j + 1] = x[j + 1]; prev[j + 2] = x[j + 2];
        if (this.hold[i]) { x[j] = this.holdTo[j]; x[j + 1] = this.holdTo[j + 1]; x[j + 2] = this.holdTo[j + 2]; continue; }
        if (this.pin[i]) continue;
        let gx = g[0], gy = g[1], gz = g[2];
        if (field) { field(x[j], x[j + 1], x[j + 2], fv); gx += fv[0]; gy += fv[1]; gz += fv[2]; }
        v[j] = v[j] * damp + gx * h; v[j + 1] = v[j + 1] * damp + gy * h; v[j + 2] = v[j + 2] * damp + gz * h;
        let mx = v[j] * h, my = v[j + 1] * h, mz = v[j + 2] * h; const m2 = mx * mx + my * my + mz * mz;
        if (m2 > mm2) { const f = maxMove / Math.sqrt(m2); mx *= f; my *= f; mz *= f; }
        x[j] += mx; x[j + 1] += my; x[j + 2] += mz;
      }
      this.lambdaE.fill(0); this.lambdaB.fill(0);
      const iso = this.IB && BRK !== "isobend"; if (iso) this.Il.fill(0);
      // angle bending runs with the stretch in every pass (a stiff bend couples points far along the cloth: once a substep
      // is not enough for a fine mesh to reach its stiffness)
      for (let it = 0; it < (o.iters || 1); it++) { this.solveDistance(this.E, this.L, this.size, this.lambdaE, stretchC, BRK === "gather" ? null : this.slack); if (iso && (it === 0 || BRK !== "isoonce")) this.solveIso(h * h); }
      if (iso) { /* done above */ }
      else this.solveDistance(this.B, this.BL, this.bendSize, this.lambdaB, bendC, BRK === "gather" ? null : this.slackB);
      if (this.hemOn && this.hemC && this.hemC.length && o.hemMemory !== false && BRK !== "hem") this.solveHem(o.hemStiff || 0.15);
      if (this.tether) this.solveTethers();
      // the cloth keeps off itself first, then off the body, so the body always has the last word
      if (world.selfHit && (s === steps - 1 || s === (steps >> 1))) { if (o.selfTri && BRK !== "selftri") this.selfCollideTri(prev); else this.selfCollide(); }   // (by triangle when asked: points alone let cloth slip between them)
      if (world.collider) this.collide(world.collider, prev);
      if (world.sdf || world.floorY !== undefined) this.collideField(world, prev);
      const ih = 1 / h;
      for (let i = 0; i < n; i++) {
        const j = i * 3;
        if (this.held(i)) { v[j] = v[j + 1] = v[j + 2] = 0; continue; }
        v[j] = (x[j] - prev[j]) * ih; v[j + 1] = (x[j + 1] - prev[j + 1]) * ih; v[j + 2] = (x[j + 2] - prev[j + 2]) * ih;
        // a touching point keeps no speed into or out of what it touches: a push moves it but never bounces it,
        // so cloth squeezed between a tight fit and a layer under it rests instead of buzzing
        if (this.contact[i] === 2 && !BREAK_BOUNCE) { const cn = this.cn, vn = v[j] * cn[j] + v[j + 1] * cn[j + 1] + v[j + 2] * cn[j + 2]; { v[j] -= cn[j] * vn; v[j + 1] -= cn[j + 1] * vn; v[j + 2] -= cn[j + 2] * vn; } }
      }
    }
  };

  Cloth.prototype.solveDistance = function (E, L, size, lambda, alpha, slack) {   // slack: per edge, 1 = may shorten freely (gathers under a belt)
    const x = this.x, held = this.pin, hold = this.hold;
    for (let e = 0; e < L.length; e++) {
      const a = E[e * 2], b = E[e * 2 + 1];
      const wa = held[a] || hold[a] ? 0 : this.w[a], wb = held[b] || hold[b] ? 0 : this.w[b];
      const W = wa + wb; if (W === 0) continue;
      const dx = x[a * 3] - x[b * 3], dy = x[a * 3 + 1] - x[b * 3 + 1], dz = x[a * 3 + 2] - x[b * 3 + 2];
      const d = Math.hypot(dx, dy, dz); if (d < 1e-12) continue;
      const C = d - L[e] * size[e];
      if (slack && slack[e] && C < 0) continue;
      const dl = (-C - alpha * lambda[e]) / (W + alpha);
      lambda[e] += dl;
      const s = dl / d;
      x[a * 3] += dx * s * wa; x[a * 3 + 1] += dy * s * wa; x[a * 3 + 2] += dz * s * wa;
      x[b * 3] -= dx * s * wb; x[b * 3 + 1] -= dy * s * wb; x[b * 3 + 2] -= dz * s * wb;
    }
  };

  const _c = [0, 0, 0, 0, 0, 0, 0];
  Cloth.prototype.collide = function (col, prev) {
    const x = this.x, n = this.n, gap = this.opts.gap, fr = this.opts.friction, N = col.N;
    // bodies are closed: a point near the surface always goes to the outside
    this.contact.fill(0);
    for (let i = 0; i < n; i++) {
      if (this.held(i)) continue;
      const j = i * 3;
      const t = col.nearest(x[j], x[j + 1], x[j + 2], _c);
      if (t < 0) { this.side[i] = 0; continue; }
      const nx = N[t * 3], ny = N[t * 3 + 1], nz = N[t * 3 + 2];
      const sd = (x[j] - _c[0]) * nx + (x[j + 1] - _c[1]) * ny + (x[j + 2] - _c[2]) * nz;
      // a closed shape (the body) always sends a point outside. An open layer (a tunic) keeps a point on the side
      // it was on a moment ago, so a strap that starts under the tunic stays under it until it is pulled out.
      // the side is remembered while the point stays near the layer, so it does not flip at a hem's edge
      let side = 1;
      if (!col.closed[t]) {
        if (!this.side[i]) { const psd = (prev[j] - _c[0]) * nx + (prev[j + 1] - _c[1]) * ny + (prev[j + 2] - _c[2]) * nz; this.side[i] = psd < 0 ? -1 : 1; }
        side = this.side[i];
      } else this.side[i] = 0;
      const ss = sd * side;
      if (ss < gap) {
        const push = (gap - ss) * side;
        x[j] += nx * push; x[j + 1] += ny * push; x[j + 2] += nz * push;
        this.contact[i] = 1;
        if (fr > 0) { // friction: take away part of the slide along the surface
          const mx = x[j] - prev[j], my = x[j + 1] - prev[j + 1], mz = x[j + 2] - prev[j + 2];
          const mn = mx * nx + my * ny + mz * nz;
          const tx = mx - nx * mn, ty = my - ny * mn, tz = mz - nz * mn;
          x[j] -= tx * fr * 0.3; x[j + 1] -= ty * fr * 0.3; x[j + 2] -= tz * fr * 0.3;
        }
      }
    }
  };

  // ---------- tethers: no point may hang farther from a held or pinned point than the cloth between them ----------
  // (a picked-up sash then hangs like cloth, not like chewing gum)
  Cloth.prototype.updateTethers = function () {
    const n = this.n; let key = 0, cnt = 0;
    for (let i = 0; i < n; i++) if (this.pin[i] || this.hold[i]) { key = (key * 31 + i + 1) % 1000000007; cnt++; }
    key = key * 7 + cnt;
    if (key === this._tetherKey) return;
    this._tetherKey = key;
    if (!cnt || BREAK_TETHER) { this.tether = null; return; }
    // shortest path along the net from every held point (Dijkstra with a small binary heap)
    const dist = new Float32Array(n).fill(Infinity), src = new Int32Array(n).fill(-1), E = this.E, L = this.L, eo = this.edgeOf;
    const heap = [], push = (d, i) => { heap.push([d, i]); let k = heap.length - 1; while (k > 0) { const p = (k - 1) >> 1; if (heap[p][0] <= heap[k][0]) break; [heap[p], heap[k]] = [heap[k], heap[p]]; k = p; } };
    const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let k = 0; for (;;) { const a = 2 * k + 1, b = a + 1; let m = k; if (a < heap.length && heap[a][0] < heap[m][0]) m = a; if (b < heap.length && heap[b][0] < heap[m][0]) m = b; if (m === k) break; [heap[m], heap[k]] = [heap[k], heap[m]]; k = m; } } return top; };
    for (let i = 0; i < n; i++) if (this.pin[i] || this.hold[i]) { dist[i] = 0; src[i] = i; push(0, i); }
    while (heap.length) {
      const [d, i] = pop(); if (d > dist[i]) continue;
      for (let r = eo.cnt[i]; r < eo.cnt[i + 1]; r++) {
        const e = eo.list[r], j = E[e * 2] === i ? E[e * 2 + 1] : E[e * 2], nd = d + L[e] * Math.max(1, this.size[e]);
        if (nd < dist[j]) { dist[j] = nd; src[j] = src[i]; push(nd, j); }
      }
    }
    this.tether = { dist, src };
  };
  Cloth.prototype.solveTethers = function () {
    const x = this.x, { dist, src } = this.tether;
    for (let i = 0; i < this.n; i++) {
      const s = src[i]; if (s < 0 || s === i || this.pin[i] || this.hold[i]) continue;
      const max = dist[i] * 1.01, dx = x[i * 3] - x[s * 3], dy = x[i * 3 + 1] - x[s * 3 + 1], dz = x[i * 3 + 2] - x[s * 3 + 2], d = Math.hypot(dx, dy, dz);
      if (d <= max) continue;
      const f = max / d; x[i * 3] = x[s * 3] + dx * f; x[i * 3 + 1] = x[s * 3 + 1] + dy * f; x[i * 3 + 2] = x[s * 3 + 2] + dz * f;
    }
  };

  // ---------- out of the body, straight out through the cloth's own surface ----------
  // The skin's nearest point is the wrong way out for cloth that starts deep in the body (a dress narrower than the hips):
  // neighbours leave by different sides and the cloth folds into a ball. Here every inside point leaves along the cloth's
  // own outward normal, so neighbours move together, and the cloth then takes the new size as its own (a tight fit that
  // does not pull back in). Returns how many points moved.
  BodyField.prototype.axisAt = function (y) {
    if (!this._axis) {
      const P = this.P, lo = this.lo[1], bin = this.cs * 2, nb = Math.max(1, Math.ceil((this.nyw || (this.ny * this.cs)) / bin) + 2);
      const sx = new Float64Array(nb), sz = new Float64Array(nb), c = new Float64Array(nb);
      for (let i = 0; i < P.length; i += 3) { const b = Math.min(nb - 1, Math.max(0, Math.floor((P[i + 1] - lo) / bin))); sx[b] += P[i]; sz[b] += P[i + 2]; c[b]++; }
      this._axis = { lo, bin, nb, sx, sz, c };
    }
    const A = this._axis, b0 = Math.min(A.nb - 1, Math.max(0, Math.floor((y - A.lo) / A.bin)));
    for (let r = 0; r < A.nb; r++) for (const b of [b0 - r, b0 + r]) if (b >= 0 && b < A.nb && A.c[b]) return [A.sx[b] / A.c[b], A.sz[b] / A.c[b]];
    return [0, 0];
  };
  // the skin round the body at each height, as seen from the body's middle: for 72 directions, how far out the first
  // stretch of body ends (plus the gap). Directions that meet nothing take the skin to either side, joined straight
  // the shape it has now becomes its own size (every edge and bend)
  Cloth.prototype.setRestFromCurrent = function (cap) {
    cap = cap || 3; const x = this.x;
    for (let e = 0; e < this.L.length; e++) this.size[e] = Math.max(0.3, Math.min(cap, dist(x, this.E[e * 2], this.E[e * 2 + 1]) / (this.L[e] || 1e-9)));
    for (let b = 0; b < this.BL.length; b++) this.bendSize[b] = Math.max(0.3, Math.min(cap, dist(x, this.B[b * 2], this.B[b * 2 + 1]) / (this.BL[b] || 1e-9)));
    this.hemFromCurrent();
  };
  Cloth.prototype.tubeTable = function (sdf, need, opts) {
    const x = this.x, n = this.n, NA = 72, step = sdf.cs * 0.5, rmax = opts.tubeReach || 0.6;
    let ylo = Infinity, yhi = -Infinity; for (let i = 0; i < n; i++) { const v = x[i * 3 + 1]; if (v < ylo) ylo = v; if (v > yhi) yhi = v; }
    // the body's middle at a height: the middle of its deepest part there (the trunk, or the two thighs), so hands and
    // fingers hanging at that height do not pull it off to one side
    const cx = [], d0 = [0, 0, 0, 0], gs = sdf.cs;
    const deepMiddle = yy => {
      let best = 0; cx.length = 0;
      for (let ix = 0; ix < sdf.nx; ix++) for (let iz = 0; iz < sdf.nz; iz++) { const px = sdf.lo[0] + ix * gs, pz = sdf.lo[2] + iz * gs; if (!sdf.sample(px, yy, pz, d0)) continue; if (d0[0] < 0) { cx.push(px, pz, -d0[0]); if (-d0[0] > best) best = -d0[0]; } }
      if (!best) return sdf.axisAt(yy);
      let sx = 0, sz = 0, c = 0; for (let i = 0; i < cx.length; i += 3) if (cx[i + 2] >= best * 0.5) { sx += cx[i]; sz += cx[i + 1]; c++; }
      return [sx / c, sz / c];
    };
    const hb = sdf.cs, NH = Math.max(1, Math.ceil((yhi - ylo) / hb) + 1), R = new Float32Array(NH * NA).fill(NaN), AX = new Float32Array(NH * 2), ok = new Uint8Array(NH);
    for (let h = 0; h < NH; h++) {
      const yy = ylo + h * hb, ax = BRK === "tubeaxis" ? sdf.axisAt(yy) : deepMiddle(yy); AX[h * 2] = ax[0]; AX[h * 2 + 1] = ax[1];
      for (let a = 0; a < NA; a++) {
        const th = a * 2 * Math.PI / NA, dx = Math.cos(th), dz = Math.sin(th); let inBody = false, r = -1;
        for (let t = 0; t <= rmax; t += step) { const nd = need(ax[0] + dx * t, yy, ax[1] + dz * t); if (!isFinite(nd)) break; if (nd < 0) inBody = true; else if (inBody) { r = t; break; } }
        if (r > 0) { let t0 = r - step, t1 = r; for (let k = 0; k < 6; k++) { const tm = (t0 + t1) / 2; if (need(ax[0] + dx * tm, yy, ax[1] + dz * tm) >= 0) t1 = tm; else t0 = tm; } R[h * NA + a] = t1; }
      }
      // join across the directions that met nothing
      const have = []; for (let a = 0; a < NA; a++) if (R[h * NA + a] === R[h * NA + a]) have.push(a);
      if (have.length < 2) continue; ok[h] = 1;
      for (let a = 0; a < NA; a++) {
        if (R[h * NA + a] === R[h * NA + a]) continue;
        let p = a, q = a; while (R[h * NA + p] !== R[h * NA + p]) p = (p - 1 + NA) % NA; while (R[h * NA + q] !== R[h * NA + q]) q = (q + 1) % NA;
        const ga = ((a - p + NA) % NA), gb = ((q - a + NA) % NA), tp = [Math.cos(p * 2 * Math.PI / NA) * R[h * NA + p], Math.sin(p * 2 * Math.PI / NA) * R[h * NA + p]], tq = [Math.cos(q * 2 * Math.PI / NA) * R[h * NA + q], Math.sin(q * 2 * Math.PI / NA) * R[h * NA + q]];
        // the straight line between the two skin spots, met by this direction
        const th = a * 2 * Math.PI / NA, d = [Math.cos(th), Math.sin(th)], e = [tq[0] - tp[0], tq[1] - tp[1]], den = d[0] * e[1] - d[1] * e[0];
        let r = (R[h * NA + p] * gb + R[h * NA + q] * ga) / (ga + gb);
        if (Math.abs(den) > 1e-9) { const t = (tp[0] * e[1] - tp[1] * e[0]) / den; if (t > 0) r = Math.min(Math.max(R[h * NA + p], R[h * NA + q]), t); }
        R[h * NA + a] = r;
      }
    }
    return { at: (px, py, pz) => {
      const h = Math.max(0, Math.min(NH - 1, Math.round((py - ylo) / hb))); if (!ok[h]) return null;
      const ax = AX[h * 2], az = AX[h * 2 + 1], dx = px - ax, dz = pz - az, rr = Math.hypot(dx, dz); if (rr < 1e-9) return null;
      let f = Math.atan2(dz, dx) / (2 * Math.PI) * NA; if (f < 0) f += NA; const a0 = Math.floor(f) % NA, a1 = (a0 + 1) % NA, w = f - Math.floor(f);
      const r = R[h * NA + a0] * (1 - w) + R[h * NA + a1] * w; return [ax + dx / rr * r, az + dz / rr * r];
    } };
  };
  Cloth.prototype.outwardNormals = function (sdf) {
    const n = this.n, x = this.x, T = this.T, nt = T.length / 3, o = new Int8Array(nt), comp = new Int32Array(nt).fill(-1);
    const byEdge = new Map(), key = (a, b) => a < b ? a * n + b : b * n + a;
    for (let t = 0; t < nt; t++) for (let k = 0; k < 3; k++) { const kk = key(T[t * 3 + k], T[t * 3 + (k + 1) % 3]); let l = byEdge.get(kk); if (!l) byEdge.set(kk, l = []); l.push(t); }
    const dirOf = (t, a, b) => { for (let k = 0; k < 3; k++) { if (T[t * 3 + k] === a && T[t * 3 + (k + 1) % 3] === b) return 1; if (T[t * 3 + k] === b && T[t * 3 + (k + 1) % 3] === a) return -1; } return 0; };
    // wind every triangle the same way as its neighbours
    let nc = 0; const q = [];
    for (let s0 = 0; s0 < nt; s0++) {
      if (comp[s0] >= 0) continue; comp[s0] = nc; o[s0] = 1; q.length = 0; q.push(s0);
      while (q.length) {
        const t = q.pop();
        for (let k = 0; k < 3; k++) {
          const a = T[t * 3 + k], b = T[t * 3 + (k + 1) % 3], l = byEdge.get(key(a, b));
          if (l.length !== 2) continue;
          const u = l[0] === t ? l[1] : l[0]; if (comp[u] >= 0) continue;
          comp[u] = nc; o[u] = -o[t] * dirOf(t, a, b) * dirOf(u, a, b) || 1; q.push(u);
        }
      }
      nc++;
    }
    const N = new Float32Array(n * 3), vote = new Float64Array(nc);
    const fn = new Float32Array(nt * 3);
    for (let t = 0; t < nt; t++) {
      const a = T[t * 3] * 3, b = T[t * 3 + 1] * 3, c = T[t * 3 + 2] * 3;
      const ux = x[b] - x[a], uy = x[b + 1] - x[a + 1], uz = x[b + 2] - x[a + 2], vx = x[c] - x[a], vy = x[c + 1] - x[a + 1], vz = x[c + 2] - x[a + 2];
      const nx = (uy * vz - uz * vy) * o[t], ny = (uz * vx - ux * vz) * o[t], nz = (ux * vy - uy * vx) * o[t];
      fn[t * 3] = nx; fn[t * 3 + 1] = ny; fn[t * 3 + 2] = nz;
      // which way is out: away from the body's middle at that height
      const cx = (x[a] + x[b] + x[c]) / 3, cy = (x[a + 1] + x[b + 1] + x[c + 1]) / 3, cz = (x[a + 2] + x[b + 2] + x[c + 2]) / 3, ax = sdf.axisAt(cy);
      vote[comp[t]] += nx * (cx - ax[0]) + nz * (cz - ax[1]);
    }
    for (let t = 0; t < nt; t++) {
      const f = vote[comp[t]] < 0 ? -1 : 1;
      for (let k = 0; k < 3; k++) { const j = T[t * 3 + k] * 3; N[j] += fn[t * 3] * f; N[j + 1] += fn[t * 3 + 1] * f; N[j + 2] += fn[t * 3 + 2] * f; }
    }
    for (let i = 0; i < n; i++) { const j = i * 3, l = Math.hypot(N[j], N[j + 1], N[j + 2]) || 1; N[j] /= l; N[j + 1] /= l; N[j + 2] /= l; }
    return N;
  };
  Cloth.prototype.fitOut = function (sdf, opts) {
    opts = opts || {};
    const n = this.n, x = this.x, gap = this.opts.gap, maxD = opts.maxDist || 0.25, step = sdf.cs * 0.5, s = [0, 0, 0, 0], f = [0, 0, 0, 0];
    const need = (px, py, pz) => { if (!sdf.sample(px, py, pz, s)) return Infinity; sdf.sample(px, py, pz, f, sdf.F); return s[0] - Math.max(gap, f[0] + gap); };
    // skin tight goes round the body like a tube: each spot is set on the skin (plus the gap) straight out from the body's
    // middle at its own height. Where nothing is out that way (the gap between the legs) the skin to either side is
    // joined across, so a skirt goes round both legs and is never pulled in between them
    const tube = opts.tight && !BREAK_TUBE && !BREAK_TIGHT && !opts.oldTight ? this.tubeTable(sdf, need, opts) : null;
    if (tube) {
      let moved = 0;
      const place = () => { for (let i = 0; i < n; i++) { if (this.pin[i]) continue; const j = i * 3, r = tube.at(x[j], x[j + 1], x[j + 2]); if (!r) continue;
        x[j] = r[0]; x[j + 2] = r[1]; moved++; } };
      place();
      const eo = this.edgeOf, E = this.E, nE = this.L.length - (this.nTies || 0), y = new Float32Array(n * 3), passes = BREAK_SMOOTH ? 0 : (opts.smooth || 0);
      for (let it = 0; it < passes; it++) {
        for (let i = 0; i < n; i++) {
          const j = i * 3; let ax = 0, ay = 0, az = 0, c = 0;
          for (let r = eo.cnt[i]; r < eo.cnt[i + 1]; r++) { const e = eo.list[r]; if (e >= nE) continue; const k = (E[e * 2] === i ? E[e * 2 + 1] : E[e * 2]) * 3; ax += x[k]; ay += x[k + 1]; az += x[k + 2]; c++; }
          if (!c || this.pin[i]) { y[j] = x[j]; y[j + 1] = x[j + 1]; y[j + 2] = x[j + 2]; continue; }
          y[j] = (x[j] + ax / c) / 2; y[j + 1] = (x[j + 1] + ay / c) / 2; y[j + 2] = (x[j + 2] + az / c) / 2;
        }
        x.set(y); moved = 0; place();
      }
      // where the skin lies flat (shoulder tops, under the bust) a sideways wrap can leave a spot in the body: those
      // come out by the nearest skin, which is the right way so close to it
      if (!BRK.includes("tubeout")) for (let pass = 0; pass < 3; pass++) for (let i = 0; i < n; i++) {
        if (this.pin[i]) continue; const j = i * 3, nd = need(x[j], x[j + 1], x[j + 2]);
        if (isFinite(nd) && nd < 0) { x[j] -= s[1] * nd; x[j + 1] -= s[2] * nd; x[j + 2] -= s[3] * nd; }
      }
      if (!BREAK_FITREST) for (let e = 0; e < this.L.length; e++) this.size[e] = Math.max(0.3, Math.min(opts.maxGrow || 3, dist(x, this.E[e * 2], this.E[e * 2 + 1]) / (this.L[e] || 1e-9)));
      if (!BREAK_FITREST) for (let b = 0; b < this.BL.length; b++) this.bendSize[b] = Math.max(0.3, Math.min(opts.maxGrow || 3, dist(x, this.B[b * 2], this.B[b * 2 + 1]) / (this.BL[b] || 1e-9)));
      if (!BREAK_FITREST) this.hemFromCurrent();
      this.prev.set(x); this.v.fill(0); this.lambdaE.fill(0); this.lambdaB.fill(0);
      return moved;
    }
    const N = BREAK_FITOUT ? null : this.outwardNormals(sdf);
    let moved = 0;
    for (let i = 0; i < n; i++) {
      if (this.pin[i]) continue;
      const j = i * 3, px = x[j], py = x[j + 1], pz = x[j + 2];
      const nd = need(px, py, pz);
      if (nd >= 0) {
        // skin tight: a loose spot within reach comes in to the skin (outside the body the nearest skin is the right way)
        // skin tight: a loose spot comes in to the skin, straight in through the cloth (so a skirt is not split between
        // the legs: where nothing is behind it within reach, it stays)
        const reach = opts.reach || 0.15;
        if (opts.tight && !BREAK_TIGHT && nd > 0 && nd < reach) {
          if (BREAK_TIGHTRAY || !N) { x[j] -= s[1] * nd; x[j + 1] -= s[2] * nd; x[j + 2] -= s[3] * nd; moved++; continue; }
          const dx = -N[j], dy = -N[j + 1], dz = -N[j + 2]; let t1 = -1;
          for (let t = step; t <= reach; t += step) if (need(px + dx * t, py + dy * t, pz + dz * t) <= 0) { t1 = t; break; }
          if (t1 < 0) continue;
          let t0 = t1 - step; // the last spot along the way still outside, to a hair
          for (let r = 0; r < 6; r++) { const tm = (t0 + t1) / 2; if (need(px + dx * tm, py + dy * tm, pz + dz * tm) <= 0) t1 = tm; else t0 = tm; }
          x[j] = px + dx * t0; x[j + 1] = py + dy * t0; x[j + 2] = pz + dz * t0; moved++;
        }
        continue;
      }
      let dx, dy, dz;
      if (N) { dx = N[j]; dy = N[j + 1]; dz = N[j + 2]; } else { dx = s[1]; dy = s[2]; dz = s[3]; }
      let t1 = -1;
      for (let t = step; t <= maxD; t += step) if (need(px + dx * t, py + dy * t, pz + dz * t) >= 0) { t1 = t; break; }
      if (t1 < 0) { sdf.sample(px, py, pz, s); const p = Math.max(gap - s[0], 0); x[j] += s[1] * p; x[j + 1] += s[2] * p; x[j + 2] += s[3] * p; moved++; continue; }
      let t0 = t1 - step; // the first spot along the way that is outside, to a hair
      for (let r = 0; r < 6; r++) { const tm = (t0 + t1) / 2; if (need(px + dx * tm, py + dy * tm, pz + dz * tm) >= 0) t1 = tm; else t0 = tm; }
      x[j] = px + dx * t1; x[j + 1] = py + dy * t1; x[j + 2] = pz + dz * t1; moved++;
    }
    // iron out the creases the move leaves (neighbours that came out at different heights): each point goes halfway to
    // the middle of its neighbours, then back out of the skin (and, skin tight, back onto it) by the nearest skin, which
    // is the right way now that every point is close to it
    const passes = BREAK_SMOOTH ? 0 : (opts.smooth || 0), eo = this.edgeOf, E = this.E, nE = this.L.length - (this.nTies || 0);
    const y = new Float32Array(n * 3);
    for (let it = 0; it < passes; it++) {
      for (let i = 0; i < n; i++) {
        const j = i * 3; let ax = 0, ay = 0, az = 0, c = 0;
        for (let r = eo.cnt[i]; r < eo.cnt[i + 1]; r++) { const e = eo.list[r]; if (e >= nE) continue; const k = (E[e * 2] === i ? E[e * 2 + 1] : E[e * 2]) * 3; ax += x[k]; ay += x[k + 1]; az += x[k + 2]; c++; }
        if (!c || this.pin[i]) { y[j] = x[j]; y[j + 1] = x[j + 1]; y[j + 2] = x[j + 2]; continue; }
        y[j] = (x[j] + ax / c) / 2; y[j + 1] = (x[j + 1] + ay / c) / 2; y[j + 2] = (x[j + 2] + az / c) / 2;
      }
      x.set(y);
      for (let i = 0; i < n; i++) {
        const j = i * 3, nd = need(x[j], x[j + 1], x[j + 2]); if (!isFinite(nd)) continue;
        if (nd < 0 || (opts.tight && nd < sdf.cs * 3)) { x[j] -= s[1] * nd; x[j + 1] -= s[2] * nd; x[j + 2] -= s[3] * nd; }
      }
    }
    if (!BREAK_FITREST) {
      // the cloth takes the size it now has, so it does not pull itself back in
      const cap = opts.maxGrow || 3;
      // every length, shorter ones too: a squeezed part that keeps its old length pushes outward and buckles into folds
      const all = true;
      for (let e = 0; e < this.L.length; e++) { const r = dist(x, this.E[e * 2], this.E[e * 2 + 1]) / (this.L[e] || 1e-9); if (all || r > this.size[e]) this.size[e] = Math.max(0.3, Math.min(cap, r)); }
      for (let b = 0; b < this.BL.length; b++) { const r = dist(x, this.B[b * 2], this.B[b * 2 + 1]) / (this.BL[b] || 1e-9); if (all || r > this.bendSize[b]) this.bendSize[b] = Math.max(0.3, Math.min(cap, r)); }
      this.hemFromCurrent();
    }
    this.prev.set(x); this.v.fill(0); this.lambdaE.fill(0); this.lambdaB.fill(0);
    return moved;
  };

  // ---------- collision with the body's distance grid, the settled layers on it, and the floor ----------
  // world.sdf: a BodyField. world.floorY: the ground. world.grow: how far the skin is shrunk for now (Put on grows it back)
  const _s = [0, 0, 0, 0], _f = [0, 0, 0, 0];
  Cloth.prototype.collideField = function (world, prev) {
    const x = this.x, n = this.n, gap = this.opts.gap, sdf = world.sdf, grow = world.grow || 0, fy = world.floorY;
    // grip: a slide shorter than mu x push is stopped dead (cloth stays put on a slope); longer slides lose mu x push
    const mu = this.opts.friction * 1.5, maxPush = this.opts.maxPush || Math.max(gap, this.meanEdge * 0.3);
    if (!world.collider) this.contact.fill(0);
    for (let i = 0; i < n; i++) {
      if (this.pin[i]) continue;
      const j = i * 3, held = this.hold[i];
      if (held && BREAK_HELD) continue;
      // pull-through: the cloth in your hand passes through the body while you carry it, and the cloth just round it is
      // pushed out only gently, so a sleeve end can be drawn through an arm; once let go the body pushes it all out again
      const through = this.opts.pullThrough && !BREAK_PULL && (held || this.ghost && this.ghost[i]);
      let px = 0, py = 0, pz = 0, depth = 0;
      if (sdf && !(through && held) && sdf.sample(x[j], x[j + 1], x[j + 2], _s)) {
        sdf.sample(x[j], x[j + 1], x[j + 2], _f, sdf.F);
        const need = Math.max(gap - grow, _f[0] + gap);
        if (_s[0] < need) {
          depth = Math.min(need - _s[0], held ? Infinity : through ? maxPush * (this.opts.ringPush === undefined ? 0.15 : this.opts.ringPush) : maxPush); // deep points come out over a few steps, keeping the cloth whole
          px = _s[1] * depth; py = _s[2] * depth; pz = _s[3] * depth;
        }
      }
      if (fy !== undefined && x[j + 1] + py < fy + gap) { const d2 = fy + gap - x[j + 1] - py; py += d2; depth = Math.max(depth, d2); }
      if (!depth) continue;
      x[j] += px; x[j + 1] += py; x[j + 2] += pz; this.contact[i] = 2;
      { const l = Math.hypot(px, py, pz) || 1, cn = this.cn; cn[j] = px / l; cn[j + 1] = py / l; cn[j + 2] = pz / l; }
      if (held) { this.holdTo[j] = x[j]; this.holdTo[j + 1] = x[j + 1]; this.holdTo[j + 2] = x[j + 2]; continue; }
      if (mu > 0 && !BREAK_FRICTION) {
        const l = Math.hypot(px, py, pz) || 1, nx = px / l, ny = py / l, nz = pz / l;
        const mx = x[j] - prev[j], my = x[j + 1] - prev[j + 1], mz = x[j + 2] - prev[j + 2], mn = mx * nx + my * ny + mz * nz;
        const tx = mx - nx * mn, ty = my - ny * mn, tz = mz - nz * mn, tl = Math.hypot(tx, ty, tz), lim = mu * depth;
        const f = tl <= lim ? 1 : lim / tl;
        x[j] -= tx * f; x[j + 1] -= ty * f; x[j + 2] -= tz * f;
      }
    }
  };

  // keep each point off every triangle of the same cloth that is not near it on the mesh (opts.selfRing edges): a point
  // closer than `thick` to such a triangle is moved off it, with the triangle moved the other way, to the side it was on
  // at the start of the substep, so cloth that meets cloth stops on it instead of slipping between its points
  Cloth.prototype.selfCollideTri = function (prev) {
    const n = this.n, x = this.x, T = this.T, nT = T.length / 3, th = this.meanEdge * (this.opts.selfThick || 0.4), cs = Math.max(th * 2, this.meanEdge);
    const grid = this._tg || (this._tg = new Map()); grid.clear();
    for (let t = 0; t < nT; t++) { const a = T[t * 3] * 3, b = T[t * 3 + 1] * 3, c = T[t * 3 + 2] * 3;
      const x0 = Math.floor((Math.min(x[a], x[b], x[c]) - th) / cs), x1 = Math.floor((Math.max(x[a], x[b], x[c]) + th) / cs), y0 = Math.floor((Math.min(x[a + 1], x[b + 1], x[c + 1]) - th) / cs), y1 = Math.floor((Math.max(x[a + 1], x[b + 1], x[c + 1]) + th) / cs), z0 = Math.floor((Math.min(x[a + 2], x[b + 2], x[c + 2]) - th) / cs), z1 = Math.floor((Math.max(x[a + 2], x[b + 2], x[c + 2]) + th) / cs);
      for (let i = x0; i <= x1; i++) for (let j = y0; j <= y1; j++) for (let k = z0; k <= z1; k++) { const kk = key3(i, j, k); let l = grid.get(kk); if (!l) grid.set(kk, l = []); l.push(t); } }
    const ring = this.opts.selfRing === undefined ? 2 : this.opts.selfRing, eo = this.edgeOf, E = this.E, nE = this.L.length - this.nTies, q = _q6, qp = _q6b;
    const stamp = this._stamp2 || (this._stamp2 = new Int32Array(n).fill(-1)), fr = [];
    let hits = 0;
    for (let i = 0; i < n; i++) {
      const l = grid.get(key3(Math.floor(x[i * 3] / cs), Math.floor(x[i * 3 + 1] / cs), Math.floor(x[i * 3 + 2] / cs))); if (!l) continue;
      let ringDone = false;
      for (const t of l) {
        const A = T[t * 3], B = T[t * 3 + 1], C = T[t * 3 + 2]; if (A === i || B === i || C === i) continue;
        const d = Math.sqrt(closestOnTri(x[i * 3], x[i * 3 + 1], x[i * 3 + 2], x, A * 3, B * 3, C * 3, q)); if (d >= th) continue;
        if (!ringDone) { ringDone = true; stamp[i] = i; fr.length = 0; fr.push(i); let s0 = 0;
          for (let h = 0; h < ring; h++) { const s1 = fr.length; for (let r = s0; r < s1; r++) { const a = fr[r]; for (let k = eo.cnt[a]; k < eo.cnt[a + 1]; k++) { const e = eo.list[k]; if (e >= nE) continue; const b = E[e * 2] === a ? E[e * 2 + 1] : E[e * 2]; if (stamp[b] !== i) { stamp[b] = i; fr.push(b); } } } s0 = s1; } }
        if (stamp[A] === i || stamp[B] === i || stamp[C] === i) continue;
        // the side it was on: from the start of the substep
        const a3 = A * 3, b3 = B * 3, c3 = C * 3;
        const ex = prev[b3] - prev[a3], ey = prev[b3 + 1] - prev[a3 + 1], ez = prev[b3 + 2] - prev[a3 + 2], fx = prev[c3] - prev[a3], fy = prev[c3 + 1] - prev[a3 + 1], fz = prev[c3 + 2] - prev[a3 + 2];
        let nx = ey * fz - ez * fy, ny = ez * fx - ex * fz, nz = ex * fy - ey * fx; const nl = Math.hypot(nx, ny, nz); if (nl < 1e-14) continue; nx /= nl; ny /= nl; nz /= nl;
        closestOnTri(prev[i * 3], prev[i * 3 + 1], prev[i * 3 + 2], prev, a3, b3, c3, qp);
        const sg = (prev[i * 3] - qp[0]) * nx + (prev[i * 3 + 1] - qp[1]) * ny + (prev[i * 3 + 2] - qp[2]) * nz >= 0 ? 1 : -1;
        // the current normal, turned to that side
        const gx = x[b3] - x[a3], gy = x[b3 + 1] - x[a3 + 1], gz = x[b3 + 2] - x[a3 + 2], hx = x[c3] - x[a3], hy = x[c3 + 1] - x[a3 + 1], hz = x[c3 + 2] - x[a3 + 2];
        let mx = gy * hz - gz * hy, my = gz * hx - gx * hz, mz = gx * hy - gy * hx; const ml = Math.hypot(mx, my, mz); if (ml < 1e-14) continue; mx *= sg / ml; my *= sg / ml; mz *= sg / ml;
        const cur = (x[i * 3] - q[0]) * mx + (x[i * 3 + 1] - q[1]) * my + (x[i * 3 + 2] - q[2]) * mz; if (cur >= th) continue;
        const wp = this.held(i) ? 0 : 1, wa = this.held(A) ? 0 : 1, wb = this.held(B) ? 0 : 1, wc = this.held(C) ? 0 : 1, ba = q[3], bb = q[4], bc = q[5];
        const W = wp + wa * ba * ba + wb * bb * bb + wc * bc * bc; if (W < 1e-12) continue;
        const lam = (th - cur) / W; hits++;
        x[i * 3] += mx * lam * wp; x[i * 3 + 1] += my * lam * wp; x[i * 3 + 2] += mz * lam * wp;
        x[a3] -= mx * lam * wa * ba; x[a3 + 1] -= my * lam * wa * ba; x[a3 + 2] -= mz * lam * wa * ba;
        x[b3] -= mx * lam * wb * bb; x[b3 + 1] -= my * lam * wb * bb; x[b3 + 2] -= mz * lam * wb * bb;
        x[c3] -= mx * lam * wc * bc; x[c3 + 1] -= my * lam * wc * bc; x[c3 + 2] -= mz * lam * wc * bc;
      }
    }
    return hits;
  };
  const _q6 = [0, 0, 0, 0, 0, 0], _q6b = [0, 0, 0, 0, 0, 0];

  // keep the cloth from passing through itself: points that started far apart may not come closer than r
  Cloth.prototype.selfCollide = function () {
    const n = this.n, x = this.x, r = this.meanEdge * 0.6, r2 = r * r, cs = r, rest = this.rest;
    const map = new Map();
    for (let i = 0; i < n; i++) {
      const k = key3(Math.floor(x[i * 3] / cs), Math.floor(x[i * 3 + 1] / cs), Math.floor(x[i * 3 + 2] / cs));
      let l = map.get(k); if (!l) { l = []; map.set(k, l); } l.push(i);
    }
    const far2 = (r * 2.5) * (r * 2.5);
    // opts.selfRing: points within that many edges of each other on the mesh may sit close; all others keep apart, however
    // close they were made (a garment made of two panels laid face to face along its side seams would otherwise never keep
    // its front off its back there). Without it: points close in the made shape may sit close.
    const ring = this.opts.selfRing && BRK !== "selfring" ? this.opts.selfRing : 0, eo = this.edgeOf, E = this.E, nT = this.L.length - this.nTies;
    const stamp = ring ? (this._stamp || (this._stamp = new Int32Array(n).fill(-1))) : null, fr = ring ? (this._front || (this._front = [])) : null;
    for (let i = 0; i < n; i++) {
      if (ring) { stamp[i] = i; fr.length = 0; fr.push(i); let s0 = 0;
        for (let h = 0; h < ring; h++) { const s1 = fr.length; for (let q = s0; q < s1; q++) { const a = fr[q]; for (let k = eo.cnt[a]; k < eo.cnt[a + 1]; k++) { const e = eo.list[k]; if (e >= nT) continue; const b = E[e * 2] === a ? E[e * 2 + 1] : E[e * 2]; if (stamp[b] !== i) { stamp[b] = i; fr.push(b); } } } s0 = s1; } }
      const cx = Math.floor(x[i * 3] / cs), cy = Math.floor(x[i * 3 + 1] / cs), cz = Math.floor(x[i * 3 + 2] / cs);
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (let c = -1; c <= 1; c++) {
        const l = map.get(key3(cx + a, cy + b, cz + c)); if (!l) continue;
        for (const j of l) {
          if (j <= i) continue;
          const dx = x[j * 3] - x[i * 3], dy = x[j * 3 + 1] - x[i * 3 + 1], dz = x[j * 3 + 2] - x[i * 3 + 2];
          const d2 = dx * dx + dy * dy + dz * dz; if (d2 >= r2 || d2 < 1e-16) continue;
          const rx = rest[j * 3] - rest[i * 3], ry = rest[j * 3 + 1] - rest[i * 3 + 1], rz = rest[j * 3 + 2] - rest[i * 3 + 2];
          if (ring ? stamp[j] === i : rx * rx + ry * ry + rz * rz < far2) continue; // neighbours may sit close
          const wi = this.held(i) ? 0 : 1, wj = this.held(j) ? 0 : 1; if (!wi && !wj) continue;
          const d = Math.sqrt(d2), push = (r - d) / d / (wi + wj);
          x[i * 3] -= dx * push * wi; x[i * 3 + 1] -= dy * push * wi; x[i * 3 + 2] -= dz * push * wi;
          x[j * 3] += dx * push * wj; x[j * 3 + 1] += dy * push * wj; x[j * 3 + 2] += dz * push * wj;
        }
      }
    }
  };

  // tighten (amount < 0) or loosen (> 0) the cloth inside a ball around c with radius r. limits 0.6 .. 1.4
  Cloth.prototype.resize = function (cx, cy, cz, r, amount) {
    const x = this.x, E = this.E, r2 = r * r, touched = new Uint8Array(this.n);
    let any = 0;
    for (let i = 0; i < this.n; i++) {
      const dx = x[i * 3] - cx, dy = x[i * 3 + 1] - cy, dz = x[i * 3 + 2] - cz;
      if (dx * dx + dy * dy + dz * dz <= r2) { touched[i] = 1; any++; }
    }
    for (let e = 0; e < this.L.length; e++) if (touched[E[e * 2]] || touched[E[e * 2 + 1]])
      this.size[e] = Math.min(Math.max(1.4, this.size[e]), Math.max(0.6, this.size[e] * (1 + amount)));
    for (let b = 0; b < this.BL.length; b++) if (touched[this.B[b * 2]] || touched[this.B[b * 2 + 1]])
      this.bendSize[b] = Math.min(Math.max(1.4, this.bendSize[b]), Math.max(0.6, this.bendSize[b] * (1 + amount)));
    return any;
  };
  Cloth.prototype.resizeAll = function (factor) { this.size.fill(factor); this.bendSize.fill(factor); };

  // points within r of c (nearest first)
  Cloth.prototype.near = function (cx, cy, cz, r) {
    const out = [], x = this.x, r2 = r * r;
    for (let i = 0; i < this.n; i++) {
      const dx = x[i * 3] - cx, dy = x[i * 3 + 1] - cy, dz = x[i * 3 + 2] - cz, d2 = dx * dx + dy * dy + dz * dz;
      if (d2 <= r2) out.push([d2, i]);
    }
    out.sort((a, b) => a[0] - b[0]);
    return out.map(a => a[1]);
  };
  Cloth.prototype.nearestPoint = function (cx, cy, cz) {
    let best = Infinity, bi = -1; const x = this.x;
    for (let i = 0; i < this.n; i++) {
      const dx = x[i * 3] - cx, dy = x[i * 3 + 1] - cy, dz = x[i * 3 + 2] - cz, d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < best) { best = d2; bi = i; }
    }
    return bi;
  };

  // grab: points within r of c follow the cursor, keeping their places relative to each other
  Cloth.prototype.grab = function (cx, cy, cz, r) {
    const ids = this.near(cx, cy, cz, r);
    if (!ids.length) { const i = this.nearestPoint(cx, cy, cz); if (i >= 0) ids.push(i); }
    const rel = new Float32Array(ids.length * 3);
    ids.forEach((i, k) => { rel[k * 3] = this.x[i * 3] - cx; rel[k * 3 + 1] = this.x[i * 3 + 1] - cy; rel[k * 3 + 2] = this.x[i * 3 + 2] - cz; this.hold[i] = 1; });
    this._grab = { ids, rel };
    if (!this.ghost) this.ghost = new Uint8Array(this.n); this.ghost.fill(0); for (const i of this.near(cx, cy, cz, r * 1.8)) this.ghost[i] = 1;
    this.moveGrab(cx, cy, cz);
    return ids.length;
  };
  Cloth.prototype.moveGrab = function (cx, cy, cz) {
    const g = this._grab; if (!g) return;
    g.ids.forEach((i, k) => { this.holdTo[i * 3] = cx + g.rel[k * 3]; this.holdTo[i * 3 + 1] = cy + g.rel[k * 3 + 1]; this.holdTo[i * 3 + 2] = cz + g.rel[k * 3 + 2]; });
  };
  Cloth.prototype.release = function () {
    const g = this._grab; if (this.ghost) this.ghost.fill(0); if (!g) return; g.ids.forEach(i => { this.hold[i] = 0; }); this._grab = null;
    if (BRK !== "hemkeep") this.hemKeep();
  };
  // let go, the hem memory takes the shape you left it in, so the place you adjusted stays adjusted. Before, the whole edge
  // remembered the shape at pick-up, so a shoulder pulled up on a new garment (its shoulder lies between the neck and the
  // arm opening, all hem patches) crept back each time it was let go (Joel 1 Dec: "it will settle back to position 0
  // each time"; break hemkeep)
  Cloth.prototype.hemKeep = function () { if (this.memX && this.hemOn) this.memX.set(this.x); };   // (all of it at once: patches
  // overlap, and memory taken only round the hand left neighbouring patches disagreeing, which pushed the cloth along without end)

  Cloth.prototype.snapshot = function () {
    return { x: this.x.slice(), pin: this.pin.slice(), size: this.size.slice(), bendSize: this.bendSize.slice(), memX: this.memX ? this.memX.slice() : null };
  };
  Cloth.prototype.restore = function (s) {
    this.x.set(s.x); this.prev.set(s.x); this.v.fill(0); this.pin.set(s.pin); this.size.set(s.size); this.bendSize.set(s.bendSize); if (this.memX) { if (s.memX && s.memX.length === this.memX.length) this.memX.set(s.memX); else this.hemFromCurrent(); }
    this.hold.fill(0); this._grab = null; this.side.fill(0);
  };
  // the speed most of the cloth is under (the 95th of every 100 points): one buzzing point does not keep it awake
  Cloth.prototype.typicalSpeed = function () {
    const v = this.v, n = this.n, sp = new Float32Array(n);
    for (let i = 0; i < n; i++) sp[i] = Math.hypot(v[i * 3], v[i * 3 + 1], v[i * 3 + 2]);
    sp.sort(); return sp[Math.min(n - 1, Math.floor(n * 0.95))] || 0;
  };
  Cloth.prototype.energy = function () {
    let e = 0; const v = this.v; for (let i = 0; i < v.length; i++) e += v[i] * v[i]; return e / Math.max(1, this.n);
  };

  // distance check used by the page and the checks: how many net points sit inside the collider (deeper than tol)
  function insideCount(col, x, tol, R) {
    let k = 0; const c = [0, 0, 0, 0, 0, 0, 0, 0];
    for (let i = 0; i < x.length; i += 3) {
      const sd = col.signed(x[i], x[i + 1], x[i + 2], R || col.cell * 3, c);
      if (sd !== null && sd < -tol) k++;
    }
    return k;
  }
  // push every point that sits inside the collider (up to R deep) out to the surface plus gap
  function popOut(col, x, gap, R, skip) {
    let k = 0; const c = [0, 0, 0, 0, 0, 0, 0, 0];
    for (let i = 0; i < x.length / 3; i++) {
      if (skip && skip[i]) continue;
      const j = i * 3, sd = col.signed(x[j], x[j + 1], x[j + 2], R, c);
      if (sd === null || sd >= gap) continue;
      const t = c[7], push = gap - sd;
      x[j] += col.N[t * 3] * push; x[j + 1] += col.N[t * 3 + 1] * push; x[j + 2] += col.N[t * 3 + 2] * push; k++;
    }
    return k;
  }

  // ---------- solid things (knives, boots): moved as one piece, never bent ----------
  // seat a solid outside the collider: the smallest straight move that leaves no point deeper than -gap
  function seatSolid(col, P, gap, maxIter, R) {
    const c = [0, 0, 0, 0, 0, 0, 0, 0], move = [0, 0, 0], step = Math.max(1, Math.floor(P.length / 3 / 4000)) * 3;
    for (let it = 0; it < (maxIter || 20); it++) {
      let worst = 0, wx = 0, wy = 0, wz = 0;
      for (let i = 0; i < P.length; i += step) {
        const px = P[i] + move[0], py = P[i + 1] + move[1], pz = P[i + 2] + move[2];
        const sd = col.signed(px, py, pz, R || col.cell * 3, c); if (sd === null) continue;
        const t = c[7], nx = col.N[t * 3], ny = col.N[t * 3 + 1], nz = col.N[t * 3 + 2];
        if (sd < gap && gap - sd > worst) { worst = gap - sd; wx = nx; wy = ny; wz = nz; }
      }
      if (worst < 1e-6) break;
      move[0] += wx * worst; move[1] += wy * worst; move[2] += wz * worst;
    }
    return move;
  }

  const api = { netNormals, BodyField, popOut, isClosed, signedVolume, buildProxy, bindMesh, applyBind, Collider, Cloth, insideCount, seatSolid, bounds, closestOnTri, triFrame };
  // its own text, so the page can run it on a core of its own (a worker made from text also works opened from disk)
  api.source = "(" + drapeCoreSource.toString() + ")(self);";
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DrapeCore = api;
})(typeof self !== "undefined" ? self : this);

// ---------------------------------------------------------------------------
// ESM 包装（本项目新增，不改算法）
// ---------------------------------------------------------------------------
const api = typeof self !== 'undefined' ? self.DrapeCore : undefined
if (!api) {
  throw new Error('drapeCore 初始化失败：需要 self 或全局对象')
}
export const {
  buildProxy,
  bindMesh,
  applyBind,
  Collider,
  Cloth,
  insideCount,
  bounds,
} = api
export default api
