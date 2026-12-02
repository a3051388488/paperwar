'use strict';

/* =========================================================
   纸上谈兵 · Python 版 · 前端
   布阵 -> 开打 -> 实时框选下命令
   ========================================================= */

const $ = (s) => document.querySelector(s);
const canvas = $('#game');
const ctx = canvas.getContext('2d');

const ICON = {
  militia: '新', shield: '盾', spear: '枪', archer: '弓', cavalry: '骑',
  hammer: '锤', bomber: '炮', catapult: '车', giant: '巨', boss: '兽', hero: '帅',
};
const OBJECTIVE = {
  eliminate: '全歼敌军',
  eliminate_flag: '全歼来敌，而且军旗不倒',
  boss: '把镇山兽的血打光',
  hero: '全歼守军，主帅不能死',
};

const S = {
  levels: [], units: {}, level: null, levelIndex: 0,
  deployed: [], selType: null,
  mode: 'deploy',
  game: null, roster: new Map(), items: new Map(),
  snap: null, prevSnap: null, snapAt: 0,
  selected: new Set(), pending: {},
  paused: false, speed: 1, finished: false, timer: null,
  cam: { scale: 1, tx: 0, ty: 0 },
  mouse: { x: 0, z: 0, sx: 0, sy: 0, inside: false },
  box: null, dragUnit: null, pan: null, spaceDown: false,
  brokenStones: [], orderMarks: [], feed: [], bridgeDown: false,
  difficulty: 'easy', gen: 0,
  cost: 0,
};
let W = 0, H = 0, DPR = 1;

/* ---------------- 小工具 ---------------- */
async function api(path, body) {
  const res = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({ error: '服务器返回了无效数据' }));
  if (!res.ok) throw new Error(data.error || (data.errors ? data.errors.join('；') : '请求失败'));
  return data;
}

function dist(ax, az, bx, bz) { return Math.hypot(ax - bx, az - bz); }
function snap05(v) { return Math.round(v * 2) / 2; }
function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
function lerp(a, b, t) { return a + (b - a) * t; }

function toast(msg, ms = 2200) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add('hidden'), ms);
}

/* ---------------- 坐标 ---------------- */
function fitCamera() {
  if (!S.level) return;
  const b = S.level.terrain.bounds;
  const pad = 30;
  const sc = Math.min((W - pad * 2) / (b[2] - b[0]), (H - pad * 2) / (b[3] - b[1]));
  S.cam.scale = Math.max(1.2, sc);
  const cx = (b[0] + b[2]) / 2, cz = (b[1] + b[3]) / 2;
  S.cam.tx = W / 2 - cx * S.cam.scale;
  S.cam.ty = H / 2 + cz * S.cam.scale;
}
function toScreen(x, z) {
  return [x * S.cam.scale + S.cam.tx, S.cam.ty - z * S.cam.scale];
}
function toWorld(sx, sy) {
  return [(sx - S.cam.tx) / S.cam.scale, (S.cam.ty - sy) / S.cam.scale];
}
function fillRectW(r) {
  const [sx, sy] = toScreen(r[0], r[3]);
  ctx.fillRect(sx, sy, (r[2] - r[0]) * S.cam.scale, (r[3] - r[1]) * S.cam.scale);
}
function strokeRectW(r) {
  const [sx, sy] = toScreen(r[0], r[3]);
  ctx.strokeRect(sx, sy, (r[2] - r[0]) * S.cam.scale, (r[3] - r[1]) * S.cam.scale);
}

/* ---------------- 地形 ---------------- */
function drawTerrain() {
  const T = S.level.terrain, sc = S.cam.scale, b = T.bounds;
  ctx.fillStyle = '#070a0e';
  ctx.fillRect(0, 0, W, H);

  // 地面
  ctx.fillStyle = T.ground_color || '#3f5d43';
  if (T.ground && T.ground.length) { for (const r of T.ground) fillRectW(r); }
  if (T.circles) {
    for (const c of T.circles) {
      const [sx, sy] = toScreen(c[0], c[1]);
      ctx.beginPath(); ctx.arc(sx, sy, c[2] * sc, 0, Math.PI * 2); ctx.fill();
    }
  }
  if ((!T.ground || !T.ground.length) && (!T.circles || !T.circles.length)) fillRectW(b);

  // 草地质感（固定图案，不闪烁）
  ctx.save();
  ctx.beginPath();
  if (T.circles && T.circles.length) {
    for (const c of T.circles) {
      const [sx, sy] = toScreen(c[0], c[1]);
      ctx.moveTo(sx + c[2] * sc, sy);
      ctx.arc(sx, sy, c[2] * sc, 0, Math.PI * 2);
    }
  } else if (T.ground && T.ground.length) {
    for (const r of T.ground) {
      const [sx, sy] = toScreen(r[0], r[3]);
      ctx.rect(sx, sy, (r[2] - r[0]) * sc, (r[3] - r[1]) * sc);
    }
  } else {
    const [sx, sy] = toScreen(b[0], b[3]);
    ctx.rect(sx, sy, (b[2] - b[0]) * sc, (b[3] - b[1]) * sc);
  }
  ctx.clip();
  for (let i = 0; i < 420; i++) {
    const hx = (i * 7919) % 1000 / 1000, hz = (i * 104729) % 1000 / 1000;
    const px = b[0] + hx * (b[2] - b[0]);
    const pz = b[1] + hz * (b[3] - b[1]);
    const [sx, sy] = toScreen(px, pz);
    ctx.fillStyle = i % 3 === 0 ? 'rgba(255,255,255,.035)' : 'rgba(0,0,0,.05)';
    ctx.fillRect(sx, sy, 2, 2);
  }
  ctx.restore();

  // 深谷
  for (const v of (T.voids || [])) {
    ctx.fillStyle = '#05070a';
    fillRectW(v);
    const [sx, sy] = toScreen(v[0], v[3]);
    const w = (v[2] - v[0]) * sc, h = (v[3] - v[1]) * sc;
    ctx.strokeStyle = 'rgba(120,150,180,.12)';
    ctx.lineWidth = 1;
    for (let i = -h; i < w; i += 14) {
      ctx.beginPath(); ctx.moveTo(sx + i, sy); ctx.lineTo(sx + i + h, sy + h); ctx.stroke();
    }
  }

  // 台地
  for (const p of (T.platforms || [])) {
    ctx.fillStyle = 'rgba(0,0,0,.35)';
    const [sx, sy] = toScreen(p.rect[0] + 0.6, p.rect[3] - 0.6);
    ctx.fillRect(sx, sy, (p.rect[2] - p.rect[0]) * sc, (p.rect[3] - p.rect[1]) * sc);
    ctx.fillStyle = '#55604f';
    fillRectW(p.rect);
    ctx.strokeStyle = 'rgba(220,230,200,.18)';
    ctx.lineWidth = 2;
    strokeRectW(p.rect);
    ctx.fillStyle = 'rgba(230,240,220,.35)';
    ctx.font = `600 ${Math.min(13, Math.max(9, sc * 0.9))}px sans-serif`;
    const [lx, ly] = toScreen(p.rect[0] + 1.2, p.rect[3] - 1.2);
    ctx.fillText(p.name || '高地', lx, ly);
  }

  // 坡道
  for (const r of (T.ramps || [])) {
    const [sx, sy] = toScreen(r.rect[0], r.rect[3]);
    const w = (r.rect[2] - r.rect[0]) * sc, h = (r.rect[3] - r.rect[1]) * sc;
    const g = ctx.createLinearGradient(0, sy, 0, sy + h);
    g.addColorStop(0, '#6d7763'); g.addColorStop(1, '#4c5545');
    ctx.fillStyle = g; ctx.fillRect(sx, sy, w, h);
    ctx.strokeStyle = 'rgba(255,255,255,.12)'; ctx.lineWidth = 1;
    for (let y = sy + 6; y < sy + h; y += 10) {
      ctx.beginPath(); ctx.moveTo(sx + 2, y); ctx.lineTo(sx + w - 2, y); ctx.stroke();
    }
  }

  // 区域
  for (const zn of (T.zones || [])) {
    const r = zn.rect;
    const [sx, sy] = toScreen(r[0], r[3]);
    const w = (r[2] - r[0]) * sc, h = (r[3] - r[1]) * sc;
    const cx = sx + w / 2, cy = sy + h / 2;
    if (zn.kind === 'mud') {
      ctx.save();
      ctx.fillStyle = 'rgba(72,52,30,.82)';
      ctx.beginPath();
      ctx.ellipse(cx, cy, w / 2, h / 2, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(45,32,18,.28)';
      for (let i = 0; i < 9; i++) {
        const a = i * 2.4, rr = 0.5;
        ctx.beginPath();
        ctx.ellipse(cx + Math.cos(a) * w * rr * 0.5, cy + Math.sin(a) * h * rr * 0.45,
          w * 0.045, h * 0.03, a, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.strokeStyle = 'rgba(150,115,70,.35)'; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.ellipse(cx, cy, w / 2, h / 2, 0, 0, Math.PI * 2); ctx.stroke();
      ctx.restore();
    } else if (zn.kind === 'ice') {
      ctx.save();
      ctx.beginPath(); ctx.rect(sx, sy, w, h); ctx.clip();
      ctx.fillStyle = 'rgba(165,215,245,.16)'; ctx.fillRect(sx, sy, w, h);
      ctx.strokeStyle = 'rgba(200,235,255,.22)'; ctx.lineWidth = 1;
      for (let i = 0; i < w + h; i += 26) {
        ctx.beginPath(); ctx.moveTo(sx + i, sy); ctx.lineTo(sx + i - h, sy + h); ctx.stroke();
      }
      ctx.restore();
    } else if (zn.kind === 'water') {
      ctx.fillStyle = 'rgba(40,110,160,.55)'; ctx.fillRect(sx, sy, w, h);
    }
  }

  // 桥
  if (!S.bridgeDown) for (const br of (T.bridges || [])) {
    if (br.broken) continue;
    ctx.fillStyle = '#6b4f34'; fillRectW(br.rect);
    ctx.strokeStyle = 'rgba(30,20,12,.65)'; ctx.lineWidth = 2; strokeRectW(br.rect);
    ctx.strokeStyle = 'rgba(210,180,140,.18)'; ctx.lineWidth = 1;
    const [sx, sy] = toScreen(br.rect[0], br.rect[3]);
    const h = (br.rect[3] - br.rect[1]) * sc;
    for (let y = sy + 5; y < sy + h; y += 8) {
      ctx.beginPath(); ctx.moveTo(sx + 2, y); ctx.lineTo(sx + (br.rect[2] - br.rect[0]) * sc - 2, y); ctx.stroke();
    }
  }

  // 布阵区
  if (S.mode === 'deploy') {
    // 2 米网格
    ctx.strokeStyle = 'rgba(180,220,255,.06)';
    ctx.lineWidth = 1;
    for (let x = Math.ceil(b[0] / 2) * 2; x <= b[2]; x += 2) {
      const [sx] = toScreen(x, 0);
      ctx.beginPath(); ctx.moveTo(sx, toScreen(0, b[3])[1]); ctx.lineTo(sx, toScreen(0, b[1])[1]); ctx.stroke();
    }
    for (let z = Math.ceil(b[1] / 2) * 2; z <= b[3]; z += 2) {
      const [, sy] = toScreen(0, z);
      ctx.beginPath(); ctx.moveTo(toScreen(b[0], 0)[0], sy); ctx.lineTo(toScreen(b[2], 0)[0], sy); ctx.stroke();
    }
    const pulse = 0.5 + 0.5 * Math.sin(performance.now() / 650);
    for (const r of (T.deploy || [])) {
      ctx.fillStyle = `rgba(79,209,139,${0.07 + pulse * 0.04})`;
      fillRectW(r);
      ctx.setLineDash([7, 6]);
      ctx.strokeStyle = `rgba(110,235,170,${0.45 + pulse * 0.25})`;
      ctx.lineWidth = 1.6;
      strokeRectW(r);
      ctx.setLineDash([]);
    }
    if (T.deploy && T.deploy.length) {
      const r0 = T.deploy.reduce((a, r) => ((r[2] - r[0]) * (r[3] - r[1]) > (a[2] - a[0]) * (a[3] - a[1]) ? r : a));
      const [lx, ly] = toScreen(r0[0] + 0.8, r0[1] + 0.6);
      ctx.fillStyle = 'rgba(140,235,180,.75)';
      ctx.font = '600 11px "Microsoft YaHei",sans-serif';
      ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
      ctx.fillText('布阵区', lx, ly);
    }
  }

  // 战场边框
  ctx.strokeStyle = 'rgba(120,150,180,.22)';
  ctx.lineWidth = 2;
  strokeRectW(b);

  // 计分圈
  if (T.score_zone && T.score_zone.kind === 'circle') {
    const z = T.score_zone;
    const [sx, sy] = toScreen(z.x, z.z);
    ctx.setLineDash([6, 6]);
    ctx.strokeStyle = 'rgba(224,180,90,.65)';
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sy, z.r * sc, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
  }

  // 墙
  for (const w of (T.walls || [])) {
    const [ax, ay] = toScreen(w.a[0], w.a[1]);
    const [bx, by] = toScreen(w.b[0], w.b[1]);
    const th = Math.max(2.5, (w.thick || 0.3) * sc);
    ctx.lineCap = 'round';
    ctx.strokeStyle = w.kind === 'lowwall' ? '#7a6d58' : (w.kind === 'cliff' ? '#2b3138' : '#4a515c');
    ctx.lineWidth = th + 2;
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    ctx.strokeStyle = w.kind === 'lowwall' ? '#a08d70' : '#69727f';
    ctx.lineWidth = Math.max(1, th - 2);
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
  }

  // 树和立石
  for (const o of (T.obstacles || [])) {
    if (o.kind === 'stone') {
      if (S.brokenStones.some(p => dist(p[0], p[1], o.x, o.z) < 0.6)) continue;
      const [sx, sy] = toScreen(o.x, o.z);
      const r = o.r * sc;
      ctx.fillStyle = 'rgba(0,0,0,.4)';
      ctx.beginPath(); ctx.ellipse(sx + 2, sy + 3, r, r * 0.9, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#6c6a63';
      ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#8f8c82'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(sx, sy, r * 0.72, 0, Math.PI * 2); ctx.stroke();
    } else {
      const [sx, sy] = toScreen(o.x, o.z);
      const r = o.r * sc;
      ctx.fillStyle = 'rgba(0,0,0,.4)';
      ctx.beginPath(); ctx.ellipse(sx + r * 0.35, sy + r * 0.45, r * 1.05, r * 0.85, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#2f5134';
      ctx.beginPath(); ctx.arc(sx, sy, r * 0.95, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#3e6b43';
      ctx.beginPath(); ctx.arc(sx - r * 0.22, sy - r * 0.22, r * 0.6, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#6b4a2f';
      ctx.lineWidth = Math.max(2, r * 0.22);
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx, sy + r * 0.5); ctx.stroke();
    }
  }
}

/* ---------------- 道具 ---------------- */
function drawItemObj(it, live) {
  const sc = S.cam.scale;
  const [sx, sy] = toScreen(it.x, it.z);
  if (it.kind === 'flag') {
    const hp = live ? live[3] : (it.hp || 300);
    ctx.strokeStyle = '#c9b28a'; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx, sy - 34); ctx.stroke();
    ctx.fillStyle = hp > 0 ? '#d8c05a' : '#6b6560';
    ctx.beginPath();
    ctx.moveTo(sx, sy - 34); ctx.lineTo(sx + 22, sy - 27); ctx.lineTo(sx, sy - 19);
    ctx.closePath(); ctx.fill();
    if (live) hpBar(sx, sy - 40, 30, hp / (it.hp || 300));
  } else if (it.kind === 'barrel') {
    const r = Math.max(5, 0.45 * sc);
    const fuse = live && (live[4] & 1);
    ctx.fillStyle = fuse ? '#e2564f' : '#7d4a2a';
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#3a2414'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = fuse ? '#ffd27a' : '#c9a36b'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(sx - r * 0.6, sy - r * 0.4); ctx.lineTo(sx + r * 0.6, sy + r * 0.4); ctx.stroke();
  } else if (it.kind === 'fence') {
    const r = it.rect || (live && null);
    if (!r) return;
    const hp = live ? live[3] : (it.hp || 300);
    ctx.fillStyle = hp > 0 ? '#6d4a2a' : 'rgba(80,60,40,.35)';
    fillRectW(r);
    ctx.strokeStyle = hp > 0 ? '#a97a45' : 'rgba(120,90,60,.35)';
    ctx.lineWidth = 2; strokeRectW(r);
    if (live && hp < (it.hp || 300)) hpBar(sx, sy - 6, (r[2] - r[0]) * sc, hp / (it.hp || 300), true);
  } else if (it.kind === 'snowball') {
    const r = 1.5 * sc;
    ctx.fillStyle = 'rgba(0,0,0,.35)';
    ctx.beginPath(); ctx.ellipse(sx + 3, sy + 4, r, r * 0.85, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#e8f2f8';
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = 'rgba(160,190,210,.8)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sy, r * 0.65, 0.6, 2.4); ctx.stroke();
  }
}

function hpBar(cx, cy, w, ratio, center) {
  const h = 3.2;
  const x = center ? cx - w / 2 : cx - w / 2;
  ctx.fillStyle = 'rgba(0,0,0,.6)';
  ctx.fillRect(x - 1, cy - 1, w + 2, h + 2);
  ctx.fillStyle = ratio > 0.55 ? '#5fd48d' : (ratio > 0.25 ? '#e8c15a' : '#e2564f');
  ctx.fillRect(x, cy, Math.max(0, w * clamp(ratio, 0, 1)), h);
}

/* ---------------- 单位 ---------------- */
function drawUnit(x, z, kind, team, hp, maxHp, facing, flags, radius, selected) {
  const sc = S.cam.scale;
  const [sx, sy] = toScreen(x, z);
  const spec = S.units[kind] || { color: '#888', radius: radius || 0.4 };
  const boss = kind === 'boss';
  const r = Math.max(4.5, (radius || spec.radius || 0.4) * sc * (boss ? 1.55 : 1.12));
  const dead = !!(flags & 32);
  const down = !!(flags & 1);
  ctx.save();
  if (dead) ctx.globalAlpha = 0.35;
  // 影子
  ctx.fillStyle = 'rgba(0,0,0,.4)';
  ctx.beginPath(); ctx.ellipse(sx + r * 0.25, sy + r * 0.35, r * 0.95, r * 0.7, 0, 0, Math.PI * 2); ctx.fill();
  // 队伍环
  ctx.strokeStyle = team === 0 ? 'rgba(84,166,255,.95)' : 'rgba(255,107,107,.95)';
  ctx.lineWidth = Math.max(1.6, r * 0.16);
  ctx.beginPath(); ctx.arc(sx, sy, r + 1.5, 0, Math.PI * 2); ctx.stroke();
  // 身体
  if (boss) {
    ctx.fillStyle = down ? '#6b7280' : '#7a5537';
    ctx.beginPath(); ctx.ellipse(sx, sy, r * 1.25, r, 0, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = 'rgba(30,20,12,.8)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.ellipse(sx, sy, r * 1.25, r, 0, 0, Math.PI * 2); ctx.stroke();
    // 角
    ctx.fillStyle = '#d8c7a0';
    for (const s of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(sx + s * r * 0.7, sy - r * 0.55);
      ctx.lineTo(sx + s * r * 1.05, sy - r * 1.45);
      ctx.lineTo(sx + s * r * 0.3, sy - r * 0.8);
      ctx.closePath(); ctx.fill();
    }
    // 眼睛
    ctx.fillStyle = flags & 16 ? '#ff8a4c' : '#ffd76a';
    ctx.beginPath(); ctx.arc(sx - r * 0.38, sy - r * 0.1, r * 0.13, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(sx + r * 0.38, sy - r * 0.1, r * 0.13, 0, Math.PI * 2); ctx.fill();
  } else {
    ctx.fillStyle = down ? '#6b7280' : spec.color;
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = 'rgba(0,0,0,.45)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.stroke();
  }
  // 朝向
  if (!down && !dead) {
    ctx.strokeStyle = 'rgba(255,255,255,.75)';
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(sx, sy);
    ctx.lineTo(sx + Math.cos(facing) * r * 1.5, sy - Math.sin(facing) * r * 1.5);
    ctx.stroke();
  }
  // 兵种字
  if (r >= 7) {
    ctx.fillStyle = 'rgba(12,16,22,.85)';
    ctx.font = `700 ${Math.round(r * 1.0)}px "Microsoft YaHei",sans-serif`;
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(ICON[kind] || '兵', sx, sy + 0.5);
  }
  // 状态
  if (flags & 2) {  // 引信
    ctx.strokeStyle = `rgba(255,120,80,${0.55 + 0.45 * Math.sin(performance.now() / 90)})`;
    ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(sx, sy, r + 4, 0, Math.PI * 2); ctx.stroke();
  }
  if (flags & 8) {  // 架枪
    ctx.strokeStyle = 'rgba(120,235,170,.8)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sy, r + 3, -1.2, 1.2); ctx.stroke();
  }
  if (selected) {
    ctx.strokeStyle = '#ffe08a'; ctx.lineWidth = 2;
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.arc(sx, sy, r + 5, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.restore();
  if (!dead && hp < maxHp) hpBar(sx, sy - r - 8, Math.max(16, r * 2.2), hp / maxHp, true);
}

/* ---------------- 帧数据 ---------------- */
function indexPrev() {
  const m = new Map();
  if (S.prevSnap) for (const u of S.prevSnap.u) m.set(u[0], u);
  return m;
}

function drawFrame() {
  const snap = S.snap;
  if (!snap) return;
  const alpha = (S.mode === 'battle' && !S.paused && !S.finished)
    ? clamp((performance.now() - S.snapAt) / 52, 0, 1) : 1;
  const prev = indexPrev();

  // 道具
  for (const rec of (snap.i || [])) {
    const it = S.items.get(rec[0]);
    if (!it) continue;
    let x = rec[1], z = rec[2];
    const p = (S.prevSnap && S.prevSnap.i || []).find(v => v[0] === rec[0]);
    if (p) { x = lerp(p[1], x, alpha); z = lerp(p[2], z, alpha); }
    drawItemObj({ ...it, x, z }, rec);
  }

  // 单位
  for (const rec of (snap.u || [])) {
    const [id, x, z, facing, hp, flags] = rec;
    const info = S.roster.get(id);
    if (!info) continue;
    let px = x, pz = z, pf = facing;
    const p = prev.get(id);
    if (p) { px = lerp(p[1], x, alpha); pz = lerp(p[2], z, alpha); }
    drawUnit(px, pz, info.kind, info.team, hp, info.max_hp, facing, flags,
      info.radius, S.selected.has(id));
  }

  // 箭和石头
  for (const p of (snap.p || [])) {
    const [kind, x, z, y] = p;
    const [sx, sy] = toScreen(x, z);
    if (kind === 'arrow') {
      ctx.strokeStyle = '#f1e0b0'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(sx - 4, sy + 2); ctx.lineTo(sx + 5, sy - 2); ctx.stroke();
    } else if (kind === 'stone') {
      const r = Math.max(4, 0.5 * S.cam.scale);
      ctx.fillStyle = 'rgba(0,0,0,.35)';
      ctx.beginPath(); ctx.arc(sx + 3, sy + 5, r, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#9b8f80';
      ctx.beginPath(); ctx.arc(sx, sy - (y - 1.2) * 2, r, 0, Math.PI * 2); ctx.fill();
    }
  }

  // 特效
  for (const fx of (snap.fx || [])) {
    const [kind, x, z, r, a] = fx;
    const [sx, sy] = toScreen(x, z);
    const k = clamp(a, 0, 1);
    if (kind === 'boom') {
      const rr = r * S.cam.scale * (0.35 + 0.75 * k);
      const g = ctx.createRadialGradient(sx, sy, 0, sx, sy, rr);
      g.addColorStop(0, `rgba(255,220,140,${0.75 * (1 - k)})`);
      g.addColorStop(0.5, `rgba(255,140,60,${0.5 * (1 - k)})`);
      g.addColorStop(1, 'rgba(255,80,40,0)');
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(sx, sy, rr, 0, Math.PI * 2); ctx.fill();
    } else if (kind === 'hit') {
      ctx.strokeStyle = `rgba(255,230,170,${0.8 * (1 - k)})`;
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(sx, sy, 4 + k * 7, 0, Math.PI * 2); ctx.stroke();
    } else if (kind === 'dust') {
      ctx.fillStyle = `rgba(150,140,120,${0.3 * (1 - k)})`;
      ctx.beginPath(); ctx.arc(sx, sy, r * S.cam.scale * (0.6 + k), 0, Math.PI * 2); ctx.fill();
    } else if (kind === 'stun') {
      ctx.strokeStyle = `rgba(255,220,120,${0.9 * (1 - k)})`;
      ctx.lineWidth = 2.5;
      for (let i = 0; i < 3; i++) {
        const ang = performance.now() / 200 + i * 2.1;
        const rr = 8 + i * 4;
        ctx.beginPath();
        ctx.arc(sx + Math.cos(ang) * rr, sy - 20 + Math.sin(ang) * rr * 0.4, 3, 0, Math.PI * 2);
        ctx.stroke();
      }
    } else if (kind === 'stone_launch') {
      ctx.fillStyle = `rgba(200,180,150,${0.35 * (1 - k)})`;
      ctx.beginPath(); ctx.arc(sx, sy, 8 + 16 * k, 0, Math.PI * 2); ctx.fill();
    }
  }

  // 命令标记
  const now = performance.now();
  S.orderMarks = S.orderMarks.filter(m => now - m.t < 700);
  for (const m of S.orderMarks) {
    const k = (now - m.t) / 700;
    const [sx, sy] = toScreen(m.x, m.z);
    ctx.strokeStyle = m.type === 'attack' ? `rgba(255,120,100,${1 - k})` : `rgba(120,230,160,${1 - k})`;
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sy, 6 + k * 16, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath(); ctx.arc(sx, sy, 2.5, 0, Math.PI * 2); ctx.stroke();
  }

  // 兵力 / Boss 血条
  let mine = 0, theirs = 0, boss = null;
  for (const rec of (snap.u || [])) {
    const info = S.roster.get(rec[0]);
    if (!info || (rec[5] & 32)) continue;
    if (info.team === 0) mine++; else { theirs++; if (info.kind === 'boss') boss = rec; }
  }
  const ft = $('#forceText');
  if (ft) ft.textContent = `我方 ${mine} · 敌军 ${theirs}`;
  if (boss && boss[4] > 0) {
    $('#bossBar').classList.remove('hidden');
    $('#bossFill').style.width = `${Math.max(0, boss[4] / (S.roster.get(boss[0]).max_hp)) * 100}%`;
    $('#bossHp').textContent = Math.round(boss[4]);
  } else if (boss) {
    $('#bossBar').classList.add('hidden');
  }
}

function drawDeploy() {
  const sc = S.cam.scale;
  // 敌军预置
  for (const e of (S.level.enemies_preview || [])) {
    const [sx, sy] = toScreen(e.x, e.z);
    const r = Math.max(5, (S.units[e.kind] ? S.units[e.kind].radius : 0.4) * sc * 1.3);
    ctx.save(); ctx.globalAlpha = 0.62;
    ctx.strokeStyle = 'rgba(255,107,107,.9)'; ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.arc(sx, sy, r + 1, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = e.color || '#a33';
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
    if (r >= 7) {
      ctx.fillStyle = 'rgba(12,16,22,.8)';
      ctx.font = `700 ${Math.round(r)}px "Microsoft YaHei",sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(ICON[e.kind] || '兵', sx, sy);
    }
    ctx.restore();
  }
  // 道具预置
  for (const it of (S.level.items_preview || [])) drawItemObj(it, null);
  // 我方
  for (const d of S.deployed) {
    drawUnit(d.x, d.z, d.kind, 0, S.units[d.kind].hp, S.units[d.kind].hp, Math.PI / 2, 0,
      S.units[d.kind].radius, false);
  }
  // 放置预览
  if (S.selType && S.mouse.inside) {
    const x = snap05(S.mouse.x), z = snap05(S.mouse.z);
    const ok = canPlace(S.selType, x, z);
    const [sx, sy] = toScreen(x, z);
    const u = S.units[S.selType];
    const r = Math.max(6, u.radius * sc * 1.35);
    ctx.save();
    ctx.globalAlpha = 0.6;
    ctx.fillStyle = ok ? 'rgba(79,209,139,.35)' : 'rgba(226,86,79,.35)';
    ctx.beginPath(); ctx.arc(sx, sy, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = ok ? '#6ee7a6' : '#ff7a6e';
    ctx.lineWidth = 1.6; ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.arc(sx, sy, r + 2, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();
  }
}

/* ---------------- 主渲染 ---------------- */
function render() {
  if (!S.level) return;
  ctx.clearRect(0, 0, W, H);
  drawTerrain();
  if (S.mode === 'deploy') drawDeploy();
  else drawFrame();

  if (S.box) {
    const x = Math.min(S.box.x0, S.box.x1), y = Math.min(S.box.y0, S.box.y1);
    const w = Math.abs(S.box.x1 - S.box.x0), h = Math.abs(S.box.y1 - S.box.y0);
    ctx.fillStyle = 'rgba(84,166,255,.12)';
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = 'rgba(120,190,255,.8)';
    ctx.lineWidth = 1.2; ctx.setLineDash([5, 4]);
    ctx.strokeRect(x, y, w, h);
    ctx.setLineDash([]);
  }
  requestAnimationFrame(render);
}

/* ---------------- 布阵 ---------------- */
function inDeploy(x, z) {
  for (const r of (S.level.terrain.deploy || [])) {
    if (x >= r[0] && x <= r[2] && z >= r[1] && z <= r[3]) return true;
  }
  return false;
}

function canPlace(kind, x, z) {
  const u = S.units[kind];
  if (!u) return false;
  if (S.cost + u.cost > S.level.budget) return false;
  if (S.deployed.length >= S.level.limit) return false;
  if (!inDeploy(x, z)) return false;
  for (const d of S.deployed) {
    const du = S.units[d.kind];
    if (dist(x, z, d.x, d.z) < u.radius + du.radius - 0.05) return false;
  }
  for (const h of (S.level.heroes_preview || [])) {
    if (dist(x, z, h.x, h.z) < u.radius + 0.9) return false;
  }
  return true;
}

function recomputeCost() {
  S.cost = S.deployed.reduce((s, d) => s + (S.units[d.kind] ? S.units[d.kind].cost : 0), 0);
  const over = S.cost > S.level.budget;
  $('#costBadge').textContent = `${S.cost} / ${S.level.budget}`;
  $('#costBadge').style.color = over ? '#ff8f8f' : '';
  $('#budgetText').textContent = `${S.level.budget - S.cost}`;
  $('#countText').textContent = `${S.deployed.length} / ${S.level.limit}`;
  $('#startBtn').disabled = S.deployed.length === 0 || over;
  $('#startBtn').style.opacity = $('#startBtn').disabled ? 0.5 : 1;
}

function placeUnit(kind, x, z) {
  if (!canPlace(kind, x, z)) {
    if (S.cost + S.units[kind].cost > S.level.budget) toast('预算不够了');
    else if (!inDeploy(x, z)) toast('只能放在绿色布阵区里');
    else toast('这里放不下，换个位置');
    return false;
  }
  S.deployed.push({ kind, x: snap05(x), z: snap05(z), stance: 'free' });
  recomputeCost();
  return true;
}

function removeAt(x, z) {
  let best = -1, bd = 1e9;
  for (let i = 0; i < S.deployed.length; i++) {
    const d = S.deployed[i];
    const dd = dist(x, z, d.x, d.z);
    if (dd < (S.units[d.kind].radius + 0.6) && dd < bd) { bd = dd; best = i; }
  }
  if (best >= 0) {
    S.deployed.splice(best, 1);
    recomputeCost();
    return true;
  }
  return false;
}

/* ---------------- 界面 ---------------- */
function buildTabs() {
  const nav = $('#levelTabs');
  nav.innerHTML = '';
  S.levels.forEach((lv, i) => {
    const b = document.createElement('button');
    b.className = 'tab' + (i === S.levelIndex ? ' active' : '');
    b.innerHTML = `<i>${lv.index}</i>${lv.name}`;
    b.onclick = () => selectLevel(i, true);
    nav.appendChild(b);
  });
}

function buildPalette() {
  const box = $('#palette');
  box.innerHTML = '';
  for (const kind of Object.keys(S.units)) {
    const u = S.units[kind];
    const card = document.createElement('button');
    card.className = 'card';
    card.dataset.kind = kind;
    card.innerHTML = `
      <span class="ico" style="background:${u.color}">${ICON[kind] || '兵'}</span>
      <span class="body">
        <span class="nm">${u.name}</span>
        <span class="meta"><span>血 <b>${u.hp}</b></span><span>伤 <b>${u.dmg}</b></span><span>距 <b>${u.rng || '贴身'}</b></span></span>
      </span>
      <span class="cost">${u.cost}</span>`;
    card.onclick = () => {
      S.selType = (S.selType === kind) ? null : kind;
      updatePaletteSel();
    };
    box.appendChild(card);
  }
  updatePaletteSel();
}

function updatePaletteSel() {
  for (const c of document.querySelectorAll('.card')) {
    c.classList.toggle('sel', c.dataset.kind === S.selType);
    const u = S.units[c.dataset.kind];
    c.classList.toggle('dim', !!u && S.cost + u.cost > (S.level ? S.level.budget : 0));
  }
}

function updateBattleUI() {
  const n = S.selected.size;
  $('#selBadge').textContent = `${n} 个`;
  $('#pauseBtn').innerHTML = (S.paused ? '继续' : '暂停') + ' <kbd>Space</kbd>';
  $('#speedBtn').textContent = S.speed + '×';
}

function selectLevel(i, reset) {
  if (i < 0 || i >= S.levels.length) return;
  S.levelIndex = i;
  S.level = S.levels[i];
  S.mode = 'deploy';
  S.finished = false;
  S.game = null;
  S.snap = null; S.prevSnap = null;
  S.selected.clear();
  S.pending = {};
  S.deployed = [];
  S.selType = null;
  S.paused = false; S.speed = 1;
  S.brokenStones = []; S.orderMarks = []; S.feed = []; S.bridgeDown = false;
  $('#overlay').classList.add('hidden');
  $('#battlePanel').classList.add('hidden');
  $('#shopPanel').classList.remove('hidden');
  $('#deployActions').classList.remove('hidden');
  $('#bossBar').classList.add('hidden');
  $('#feed').innerHTML = '';

  const lv = S.level;
  $('#lvName').textContent = lv.name;
  $('#lvIndex').textContent = `第 ${lv.index} 关`;
  $('#lvSub').textContent = lv.subtitle;
  $('#lvTip').textContent = lv.tip || '';
  $('#timeText').textContent = `${lv.time_limit}s`;
  $('#objectiveText').textContent = OBJECTIVE[lv.objective.type] || '—';
  $('#mapName').textContent = lv.terrain.name;
  $('#hintText').textContent = '布阵阶段';
  $('#clock').style.display = 'none';
  buildTabs();
  recomputeCost();
  fitCamera();
  if (S.timer) { clearTimeout(S.timer); S.timer = null; }
  autoDeploy();
}

async function autoDeploy() {
  try {
    const res = await api('/api/auto', { level: S.level.id });
    S.deployed = res.units.map(u => ({ kind: u.kind, x: u.x, z: u.z, stance: u.stance || 'free' }));
    recomputeCost();
    updatePaletteSel();
  } catch (e) { toast(e.message); }
}

/* ---------------- 战斗 ---------------- */
async function startBattle() {
  if (!S.deployed.length) { toast('先放几个兵'); return; }
  try {
    if (S.timer) { clearTimeout(S.timer); S.timer = null; }
    S.gen++;
    const res = await api('/api/new', { level: S.level.id, units: S.deployed, difficulty: S.difficulty });
    S.game = res;
    S.roster = new Map(res.units.map(u => [u.id, u]));
    S.items = new Map(res.items.map(it => [it.id, it]));
    S.snap = res.snapshot;
    S.prevSnap = null;
    S.snapAt = performance.now();
    S.selected.clear();
    S.pending = {};
    S.paused = false; S.speed = 1; S.finished = false;
    S.mode = 'battle';
    S.feed = [];
    $('#feed').innerHTML = '';
    $('#shopPanel').classList.add('hidden');
    $('#deployActions').classList.add('hidden');
    $('#battlePanel').classList.remove('hidden');
    $('#overlay').classList.add('hidden');
    $('#hintText').textContent = '左键框选，右键下令';
    $('#clock').style.display = '';
    updateBattleUI();
    fitCamera();
    stepLoop();
  } catch (e) {
    toast(e.message, 3200);
  }
}

async function stepLoop() {
  if (S.mode !== 'battle' || S.paused || S.finished || !S.game) return;
  const gen = S.gen;
  const t0 = performance.now();
  const orders = S.pending;
  S.pending = {};
  try {
    const res = await api('/api/step', {
      id: S.game.id, seconds: 0.05 * S.speed, orders,
    });
    if (gen !== S.gen) return;
    if (S.snap) S.prevSnap = S.snap;
    S.snap = res.snapshot;
    S.snapAt = performance.now();
    handleEvents(res.snapshot.e, res.snapshot);
    updateClock(res.time_left);
    if (res.status !== 'running') { finish(res.result); return; }
  } catch (e) {
    toast(e.message, 3000);
    S.paused = true;
    updateBattleUI();
    return;
  }
  const dt = performance.now() - t0;
  S.timer = setTimeout(stepLoop, Math.max(8, 50 - dt));
}

function updateClock(left) {
  if (left === undefined) return;
  $('#clock').textContent = `${left.toFixed(1)}s`;
}

function handleEvents(events, snap) {
  if (!events || !events.length) return;
  for (const e of events) {
    const k = e[0];
    if (k === 'sortie') addFeed(`敌军「${e[1]}」出击`, true);
    else if (k === 'bridge_down') { S.bridgeDown = true; addFeed('桥塌了！桥上的人掉了下去', true); }
    else if (k === 'fence_down') addFeed(`木栅被砸碎，路通了`, true);
    else if (k === 'flag_down') addFeed('军旗倒了！', true);
    else if (k === 'boss_charge') addFeed('镇山兽发起冲撞！', true);
    else if (k === 'boss_stun') addFeed('镇山兽撞晕了，趁现在打', true);
    else if (k === 'stone_break') { S.brokenStones.push([e[1], e[2]]); addFeed('一根立石被撞碎了', true); }
    else if (k === 'snowball_release') addFeed('雪球滚下来了', true);
    else if (k === 'win') addFeed('过关！', true);
    else if (k === 'lose') addFeed(`失败：${e[1]}`, true);
    else if (k === 'drown') addFeed('有人被水淹了', true);
  }
  // BOSS 血条
  const boss = [...S.roster.values()].find(u => u.kind === 'boss' && u.team === 1);
  if (boss && snap) {
    const rec = snap.u.find(u => u[0] === boss.id);
    const bar = $('#bossBar');
    if (rec && rec[4] > 0) {
      bar.classList.remove('hidden');
      $('#bossFill').style.width = `${Math.max(0, rec[4] / boss.max_hp) * 100}%`;
      $('#bossHp').textContent = Math.round(rec[4]);
    } else if (rec) {
      bar.classList.add('hidden');
    }
  }
}

function addFeed(text, hot) {
  S.feed.push({ text, hot, t: performance.now() });
  if (S.feed.length > 40) S.feed.shift();
  const box = $('#feed');
  const d = document.createElement('div');
  if (hot) d.className = 'hot';
  d.textContent = text;
  box.prepend(d);
  while (box.children.length > 8) box.removeChild(box.lastChild);
}

function finish(result) {
  S.finished = true;
  if (S.timer) clearTimeout(S.timer);
  const win = result && result.status === 'win';
  $('#resultTag').textContent = win ? '过关' : '失败';
  $('#resultTag').className = 'tag' + (win ? '' : ' lose');
  $('#resultTitle').textContent = win ? '这一仗打赢了' : '这仗没打赢';
  $('#resultReason').textContent = result ? result.reason : '';
  $('#resultStats').innerHTML = result ? `
    <div><span>用时</span><b>${result.time.toFixed(1)}s</b></div>
    <div><span>造价</span><b>${result.cost}</b></div>
    <div><span>得分</span><b>${win ? result.score : 0}</b></div>` : '';
  $('#nextBtn').style.display = (win && S.levelIndex < S.levels.length - 1) ? '' : 'none';
  $('#overlay').classList.remove('hidden');
  updateBattleUI();
}

/* ---------------- 输入 ---------------- */
function canvasPos(ev) {
  const r = canvas.getBoundingClientRect();
  return [ev.clientX - r.left, ev.clientY - r.top];
}

function unitAt(wx, wz) {
  if (!S.snap) return null;
  let best = null, bd = 1e9;
  for (const rec of S.snap.u) {
    if (rec[5] & 32) continue;
    const info = S.roster.get(rec[0]);
    if (!info || info.team !== 0) continue;
    const d = dist(wx, wz, rec[1], rec[2]);
    if (d < info.radius + 0.55 && d < bd) { bd = d; best = rec[0]; }
  }
  return best;
}

function enemyAt(wx, wz) {
  if (!S.snap) return null;
  let best = null, bd = 1e9;
  for (const rec of S.snap.u) {
    if (rec[5] & 32) continue;
    const info = S.roster.get(rec[0]);
    if (!info || info.team === 0) continue;
    const d = dist(wx, wz, rec[1], rec[2]);
    if (d < info.radius + 0.7 && d < bd) { bd = d; best = rec[0]; }
  }
  return best;
}

function itemAt(wx, wz) {
  if (!S.snap) return null;
  let best = null, bd = 1e9;
  for (const rec of (S.snap.i || [])) {
    const it = S.items.get(rec[0]);
    if (!it) continue;
    let hit = false;
    if (it.kind === 'fence' && it.rect) {
      const r = it.rect;
      hit = wx >= r[0] - 0.4 && wx <= r[2] + 0.4 && wz >= r[1] - 0.5 && wz <= r[3] + 0.5;
    } else {
      hit = dist(wx, wz, rec[1], rec[2]) < (it.radius || 0.5) + 0.6;
    }
    if (hit) {
      const d = dist(wx, wz, rec[1], rec[2]);
      if (d < bd) { bd = d; best = rec[0]; }
    }
  }
  return best;
}

function sendOrdersNow() {
  if (!S.game || !Object.keys(S.pending).length) return;
  api('/api/order', { id: S.game.id, orders: S.pending }).catch(() => {});
  S.pending = {};
}

function commandMove(wx, wz) {
  const ids = [...S.selected];
  if (!ids.length) return;
  const list = [];
  for (const id of ids) {
    const info = S.roster.get(id);
    if (info) list.push({ id, x: info.x0, z: info.z0 });
  }
  // 按当前位置排一下，组成方阵
  const live = new Map();
  for (const rec of S.snap.u) live.set(rec[0], rec);
  list.sort((a, b) => {
    const ra = live.get(a.id), rb = live.get(b.id);
    return (ra ? ra[2] : 0) - (rb ? rb[2] : 0) || (ra ? ra[1] : 0) - (rb ? rb[1] : 0);
  });
  const cols = Math.ceil(Math.sqrt(list.length));
  const gap = 1.25;
  list.forEach((item, i) => {
    const row = Math.floor(i / cols), col = i % cols;
    const ox = (col - (cols - 1) / 2) * gap;
    const oz = -(row - (Math.ceil(list.length / cols) - 1) / 2) * gap;
    S.pending[item.id] = { order: 'move', x: +(wx + ox).toFixed(2), z: +(wz + oz).toFixed(2) };
  });
  S.orderMarks.push({ x: wx, z: wz, t: performance.now(), type: 'move' });
  if (S.paused) sendOrdersNow();
}

function commandAttack(enemyId) {
  if (!S.selected.size) return;
  for (const id of S.selected) S.pending[id] = { order: 'attack', target: enemyId };
  const rec = S.snap.u.find(u => u[0] === enemyId);
  if (rec) S.orderMarks.push({ x: rec[1], z: rec[2], t: performance.now(), type: 'attack' });
  if (S.paused) sendOrdersNow();
}

function commandItem(itemId) {
  if (!S.selected.size) return;
  const rec = (S.snap.i || []).find(v => v[0] === itemId);
  if (!rec) return;
  const it = S.items.get(itemId);
  for (const id of S.selected) {
    const info = S.roster.get(id);
    if (info && info.kind === 'archer' && rec) {
      S.pending[id] = { order: 'aim', x: rec[1], z: rec[2] };
    } else {
      S.pending[id] = { order: 'attack', target: itemId };
    }
  }
  S.orderMarks.push({ x: rec[1], z: rec[2], t: performance.now(), type: 'attack' });
  if (S.paused) sendOrdersNow();
  if (it && it.kind === 'barrel') toast('弓手会朝火药桶射箭，近战会去砸');
}

function commandStance(kind) {
  if (!S.selected.size) return;
  for (const id of S.selected) S.pending[id] = { order: kind };
  if (S.paused) sendOrdersNow();
  updateBattleUI();
}

function selectAll() {
  S.selected.clear();
  for (const rec of (S.snap ? S.snap.u : [])) {
    const info = S.roster.get(rec[0]);
    if (info && info.team === 0 && !(rec[5] & 32)) S.selected.add(rec[0]);
  }
  updateBattleUI();
}

function onPointerDown(ev) {
  if (!S.level) return;
  const [sx, sy] = canvasPos(ev);
  const [wx, wz] = toWorld(sx, sy);
  if (ev.button === 1 || (ev.button === 0 && S.spaceDown && S.mode === 'battle')) {
    S.pan = { sx, sy, tx: S.cam.tx, ty: S.cam.ty };
    ev.preventDefault();
    return;
  }
  if (S.mode === 'deploy') {
    if (ev.button === 0) {
      if (S.selType) {
        placeUnit(S.selType, snap05(wx), snap05(wz));
      } else if (!removeAt(wx, wz)) {
        // 空点：如果点到了兵就撤，否则无操作
      }
    } else if (ev.button === 2) {
      if (!removeAt(wx, wz)) S.selType = null;
      updatePaletteSel();
    }
    return;
  }
  // 战斗
  if (ev.button === 0) {
    const uid = unitAt(wx, wz);
    S.dragUnit = { sx, sy, moved: false, uid };
    S.box = null;
  }
}

function onPointerMove(ev) {
  const [sx, sy] = canvasPos(ev);
  const [wx, wz] = toWorld(sx, sy);
  S.mouse = { x: wx, z: wz, sx, sy, inside: true };
  if (S.pan) {
    S.cam.tx = S.pan.tx + (sx - S.pan.sx);
    S.cam.ty = S.pan.ty + (sy - S.pan.sy);
    return;
  }
  if (S.dragUnit && S.mode === 'battle') {
    if (!S.dragUnit.moved && dist(sx, sy, S.dragUnit.sx, S.dragUnit.sy) > 7) {
      S.dragUnit.moved = true;
      S.box = { x0: S.dragUnit.sx, y0: S.dragUnit.sy, x1: sx, y1: sy };
    } else if (S.dragUnit.moved) {
      S.box.x1 = sx; S.box.y1 = sy;
    }
  }
}

function onPointerUp(ev) {
  const [sx, sy] = canvasPos(ev);
  if (S.pan) { S.pan = null; return; }
  if (S.mode !== 'battle') { S.dragUnit = null; return; }
  const drag = S.dragUnit;
  S.dragUnit = null;
  if (!drag) return;
  if (drag.moved && S.box) {
    const x0 = Math.min(S.box.x0, S.box.x1), x1 = Math.max(S.box.x0, S.box.x1);
    const y0 = Math.min(S.box.y0, S.box.y1), y1 = Math.max(S.box.y0, S.box.y1);
    if (!ev.shiftKey) S.selected.clear();
    for (const rec of S.snap.u) {
      const info = S.roster.get(rec[0]);
      if (!info || info.team !== 0 || (rec[5] & 32)) continue;
      const [ux, uy] = toScreen(rec[1], rec[2]);
      if (ux >= x0 && ux <= x1 && uy >= y0 && uy <= y1) S.selected.add(rec[0]);
    }
    S.box = null;
    updateBattleUI();
    return;
  }
  const [wx, wz] = toWorld(sx, sy);
  const uid = unitAt(wx, wz);
  if (uid) {
    if (ev.shiftKey) {
      if (S.selected.has(uid)) S.selected.delete(uid); else S.selected.add(uid);
    } else {
      S.selected.clear();
      S.selected.add(uid);
    }
    updateBattleUI();
  } else if (!ev.shiftKey) {
    S.selected.clear();
    updateBattleUI();
  }
}

function onContextMenu(ev) {
  ev.preventDefault();
  if (S.mode !== 'battle') return;
  const [sx, sy] = canvasPos(ev);
  const [wx, wz] = toWorld(sx, sy);
  const eid = enemyAt(wx, wz);
  if (eid) { commandAttack(eid); return; }
  const iid = itemAt(wx, wz);
  if (iid) { commandItem(iid); return; }
  commandMove(wx, wz);
}

function onWheel(ev) {
  ev.preventDefault();
  const [sx, sy] = canvasPos(ev);
  const f = ev.deltaY < 0 ? 1.12 : 1 / 1.12;
  const old = S.cam.scale;
  const next = clamp(old * f, 1.2, 40);
  const k = next / old;
  S.cam.tx = sx - (sx - S.cam.tx) * k;
  S.cam.ty = sy - (sy - S.cam.ty) * k;
  S.cam.scale = next;
}

/* ---------------- 键盘 ---------------- */
window.addEventListener('keydown', (ev) => {
  if (ev.code === 'Space') {
    if (S.mode === 'battle') {
      ev.preventDefault();
      S.paused = !S.paused;
      if (!S.paused) { S.snapAt = performance.now(); stepLoop(); }
      updateBattleUI();
    }
  } else if (ev.key === 'Escape') {
    S.selected.clear();
    S.selType = null;
    updatePaletteSel();
    updateBattleUI();
  } else if (ev.code === 'KeyH') commandStance('hold');
  else if (ev.code === 'KeyF') commandStance('free');
  else if (ev.code === 'KeyA' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); selectAll(); }
  else if (ev.key === '1') { S.speed = 1; updateBattleUI(); }
  else if (ev.key === '2') { S.speed = 2; updateBattleUI(); }
  else if (ev.key === '3') { S.speed = 3; updateBattleUI(); }
});
window.addEventListener('keyup', (ev) => {
  if (ev.code === 'Space') S.spaceDown = false;
});

/* ---------------- 启动 ---------------- */
async function init() {
  const meta = await api('/api/meta');
  S.levels = meta.levels;
  S.units = Object.fromEntries(meta.units.map(u => [u.kind, u]));
  buildPalette();
  fillHelpTable();
  bindUI();
  resize();
  const params = new URLSearchParams(location.search);
  const lvNo = clamp(parseInt(params.get('level') || '1', 10) || 1, 1, S.levels.length);
  selectLevel(lvNo - 1, false);
  requestAnimationFrame(render);
  if (params.get('battle')) setTimeout(() => { if (S.deployed.length) startBattle(); }, 900);
}

function bindUI() {
  $('#startBtn').onclick = startBattle;
  $('#autoBtn').onclick = autoDeploy;
  $('#clearBtn').onclick = () => { S.deployed = []; recomputeCost(); };
  $('#holdBtn').onclick = () => commandStance('hold');
  $('#freeBtn').onclick = () => commandStance('free');
  $('#allBtn').onclick = selectAll;
  $('#pauseBtn').onclick = () => {
    S.paused = !S.paused;
    if (!S.paused) { S.snapAt = performance.now(); stepLoop(); }
    updateBattleUI();
  };
  $('#speedBtn').onclick = () => {
    S.speed = S.speed === 1 ? 2 : (S.speed === 2 ? 3 : 1);
    updateBattleUI();
  };
  $('#restartBtn').onclick = startBattle;
  $('#retryBtn').onclick = () => { $('#overlay').classList.add('hidden'); startBattle(); };
  $('#nextBtn').onclick = () => { selectLevel(S.levelIndex + 1, true); };
  $('#helpBtn').onclick = () => $('#help').classList.remove('hidden');
  $('#closeHelp').onclick = () => $('#help').classList.add('hidden');
  for (const b of document.querySelectorAll('#diffRow button')) {
    b.onclick = () => {
      S.difficulty = b.dataset.diff;
      for (const o of document.querySelectorAll('#diffRow button')) o.classList.toggle('on', o === b);
    };
  }

  canvas.addEventListener('pointerdown', onPointerDown);
  canvas.addEventListener('pointermove', onPointerMove);
  canvas.addEventListener('pointerup', onPointerUp);
  canvas.addEventListener('pointerleave', () => { S.mouse.inside = false; });
  canvas.addEventListener('pointerenter', () => { S.mouse.inside = true; });
  canvas.addEventListener('contextmenu', onContextMenu);
  canvas.addEventListener('wheel', onWheel, { passive: false });
  window.addEventListener('resize', resize);
  window.addEventListener('beforeunload', () => { if (S.timer) clearTimeout(S.timer); });
}

function fillHelpTable() {
  const t = $('#helpTable');
  const rows = ['<tr><th>兵种</th><th>造价</th><th>血</th><th>伤害</th><th>射程</th><th>速度</th></tr>'];
  for (const k of Object.keys(S.units)) {
    const u = S.units[k];
    rows.push(`<tr><td>${u.name}</td><td>${u.cost}</td><td>${u.hp}</td><td>${u.dmg}</td><td>${u.rng || '贴身'}</td><td>${u.speed || '不动'}</td></tr>`);
  }
  t.innerHTML = rows.join('');
}

function resize() {
  DPR = Math.min(2, window.devicePixelRatio || 1);
  W = canvas.clientWidth;
  H = canvas.clientHeight;
  canvas.width = Math.round(W * DPR);
  canvas.height = Math.round(H * DPR);
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  fitCamera();
}

init().catch(e => {
  document.body.innerHTML = `<div style="padding:40px;color:#ffb4b4;font-family:sans-serif">
    <h2>加载失败</h2><p>${e.message}</p><p>请确认服务是用 <code>python play.py</code> 启动的。</p></div>`;
});
