// Renders Tableau-style dashboard MOCKUPS (HTML + inline SVG) from python/outputs/metrics.json.
// Every number on every page is read from metrics.json, which python/run_local.py computes from the
// synthetic sample-data. These are design mockups, not Tableau screenshots.
// Usage: node tools/render_mockups.js   ->  tools/_pages/*.html   (then tools/screenshot_mockups.ps1)
const fs = require('fs');
const path = require('path');
const REPO = path.resolve(__dirname, '..');
const OUT = path.join(__dirname, '_pages');
fs.mkdirSync(OUT, { recursive: true });
const M = JSON.parse(fs.readFileSync(path.join(REPO, 'python', 'outputs', 'metrics.json'), 'utf8'));
const D = M.dashboard, K = M.kpis_2025, K0 = M.kpis_2024;

// ---------- helpers ----------
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const ml = s => MON[+s.slice(5, 7) - 1] + ' ' + s.slice(2, 4);
const pct = (x, d = 1) => (x * 100).toFixed(d) + '%';
const num = x => Math.round(x).toLocaleString('en-US');
const usd = x => Math.abs(x) >= 1e6 ? '$' + (x / 1e6).toFixed(1) + 'M' : Math.abs(x) >= 1e3 ? '$' + (x / 1e3).toFixed(0) + 'K' : '$' + x.toFixed(0);
const sum = (a, f) => a.reduce((s, x) => s + (f ? f(x) : x), 0);
const uniq = a => [...new Set(a)];
const T10 = ['#4E79A7', '#F28E2B', '#E15759', '#76B7B2', '#59A14F', '#EDC948', '#B07AA1', '#FF9DA7', '#9C755F', '#BAB0AC'];
const FAC = { F01: '#4E79A7', F02: '#F28E2B', F03: '#E15759' };
const GRID = '#E6E6E6', AX = '#666666', INK = '#333333';
const T = (x, y, s, o = {}) => `<text x="${x}" y="${y}" font-size="${o.size || 11}" fill="${o.fill || AX}" text-anchor="${o.anchor || 'start'}"${o.weight ? ` font-weight="${o.weight}"` : ''}${o.halo ? ' stroke="#fff" stroke-width="3" paint-order="stroke"' : ''}>${s}</text>`;
function niceMax(v) { const p = Math.pow(10, Math.floor(Math.log10(v || 1))); for (const m of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p; return v; }
function legend(items, x, y) { let o = '', cx = x; items.forEach(([n, c, line]) => { o += line ? `<line x1="${cx}" y1="${y - 4}" x2="${cx + 14}" y2="${y - 4}" stroke="${c}" stroke-width="2.5"${line === 'dash' ? ' stroke-dasharray="4 3"' : ''}/>` : `<rect x="${cx}" y="${y - 9}" width="10" height="10" fill="${c}"/>`; o += T(cx + 18, y, n, { size: 10.5 }); cx += 30 + n.length * 5.9; }); return o; }
function yAxis(x0, y0, w, h, min, max, fmt, ticks = 4) { let o = ''; for (let i = 0; i <= ticks; i++) { const y = y0 + h - (h * i) / ticks; o += `<line x1="${x0}" y1="${y}" x2="${x0 + w}" y2="${y}" stroke="${GRID}"/>` + T(x0 - 6, y + 4, fmt(min + ((max - min) * i) / ticks), { anchor: 'end', size: 10 }); } return o; }

function bars({ w, h, labels, series, fmt, stacked = true, every = 1, lines = [], ml: mL = 50, max: fx, legendOn = true, refLine }) {
  const m = { l: mL, r: 10, t: legendOn ? 22 : 8, b: 22 }, iw = w - m.l - m.r, ih = h - m.t - m.b;
  const tot = labels.map((_, i) => stacked ? sum(series, s => s.values[i] || 0) : Math.max(...series.map(s => s.values[i] || 0)));
  const max = fx || niceMax(Math.max(...tot, ...lines.flatMap(l => l.values.filter(v => v != null))));
  const bw = iw / labels.length, gw = bw * 0.75;
  let o = yAxis(m.l, m.t, iw, ih, 0, max, fmt);
  labels.forEach((lab, i) => {
    let acc = 0;
    series.forEach((s, j) => {
      const v = s.values[i] || 0, bh = (v / max) * ih, ww = stacked ? gw : gw / series.length;
      const x = m.l + i * bw + (bw - gw) / 2 + (stacked ? 0 : j * ww);
      o += `<rect x="${x.toFixed(1)}" y="${(m.t + ih - bh - acc).toFixed(1)}" width="${(ww - 1).toFixed(1)}" height="${bh.toFixed(1)}" fill="${s.color}"/>`;
      if (stacked) acc += bh;
    });
    if (i % every === 0) o += T(m.l + i * bw + bw / 2, h - 6, lab, { anchor: 'middle', size: 10 });
  });
  lines.forEach(l => { const pts = l.values.map((v, i) => v == null ? null : `${(m.l + i * bw + bw / 2).toFixed(1)},${(m.t + ih - (v / max) * ih).toFixed(1)}`).filter(Boolean).join(' '); o += `<polyline points="${pts}" fill="none" stroke="${l.color}" stroke-width="2"${l.dash ? ' stroke-dasharray="5 4"' : ''}/>`; });
  if (refLine != null) { const y = m.t + ih - (refLine.v / max) * ih; o += `<line x1="${m.l}" y1="${y}" x2="${m.l + iw}" y2="${y}" stroke="#555" stroke-dasharray="4 3"/>` + T(m.l + iw - 2, y - 4, refLine.label, { anchor: 'end', size: 10, fill: '#555' }); }
  if (legendOn) o += legend([...series.map(s => [s.name, s.color]), ...lines.map(l => [l.name, l.color, l.dash ? 'dash' : 'line'])], m.l, 13);
  return `<svg width="${w}" height="${h}">${o}</svg>`;
}
function lines({ w, h, labels, series, fmt, every = 1, min = 0, max: fx, ml: mL = 46, legendOn = true, ref, band }) {
  const m = { l: mL, r: 12, t: legendOn ? 22 : 8, b: 22 }, iw = w - m.l - m.r, ih = h - m.t - m.b;
  const all = series.flatMap(s => s.values).filter(v => v != null);
  const max = fx != null ? fx : niceMax(Math.max(...all));
  const step = iw / (labels.length - 1), X = i => m.l + i * step, Y = v => m.t + ih - ((v - min) / (max - min)) * ih;
  let o = yAxis(m.l, m.t, iw, ih, min, max, fmt);
  if (band) o += `<rect x="${X(band[0])}" y="${m.t}" width="${X(band[1]) - X(band[0])}" height="${ih}" fill="#F2F2F2"/>` + T(X(band[0]) + 4, m.t + 12, band[2], { size: 10 });
  if (ref) { const y = Y(ref.v); o += `<line x1="${m.l}" y1="${y}" x2="${m.l + iw}" y2="${y}" stroke="#555" stroke-dasharray="4 3"/>` + T(m.l + iw - 2, y - 4, ref.label, { anchor: 'end', size: 10, fill: '#555' }); }
  series.forEach(s => {
    const segs = []; let cur = [];
    s.values.forEach((v, i) => { if (v == null) { if (cur.length) segs.push(cur); cur = []; } else cur.push(`${X(i).toFixed(1)},${Y(v).toFixed(1)}`); });
    if (cur.length) segs.push(cur);
    segs.forEach(p => { if (s.area) o += `<polygon points="${X(0)},${m.t + ih} ${p.join(' ')} ${p[p.length - 1].split(',')[0]},${m.t + ih}" fill="${s.color}" opacity="0.15"/>`; o += `<polyline points="${p.join(' ')}" fill="none" stroke="${s.color}" stroke-width="${s.width || 2}"${s.dash ? ' stroke-dasharray="5 4"' : ''}/>`; });
    if (s.endLabel) { const i = s.values.length - 1 - [...s.values].reverse().findIndex(v => v != null); o += T(X(i) - 4, Y(s.values[i]) - 6, s.endLabel, { anchor: 'end', size: 10.5, fill: s.color, weight: 700, halo: true }); }
  });
  labels.forEach((lab, i) => { if (lab && i % every === 0) o += T(X(i), h - 6, lab, { anchor: 'middle', size: 10 }); });
  if (legendOn) o += legend(series.filter(s => s.name).map(s => [s.name, s.color, s.dash ? 'dash' : 'line']), m.l, 13);
  return `<svg width="${w}" height="${h}">${o}</svg>`;
}
function hbars({ w, h, items, fmt, labelW = 120, color = T10[0], ref, max: fx }) {
  const iw = w - labelW - 62, rowH = (h - (ref ? 16 : 4)) / items.length, max = fx || Math.max(...items.map(i => i.value), ref ? ref.v : 0);
  let o = '';
  items.forEach((it, i) => {
    const y = 2 + i * rowH, bh = Math.min(20, rowH * 0.68), bw = (it.value / max) * iw;
    o += T(labelW - 8, y + rowH / 2 + 4, it.label, { anchor: 'end', size: 11, fill: INK });
    o += `<rect x="${labelW}" y="${(y + (rowH - bh) / 2).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${it.color || color}"/>`;
    o += T(labelW + bw + 5, y + rowH / 2 + 4, it.text || fmt(it.value), { size: 11, fill: INK, weight: 600, halo: true });
  });
  if (ref) { const x = labelW + (ref.v / max) * iw; o += `<line x1="${x}" y1="0" x2="${x}" y2="${h - 14}" stroke="#555" stroke-dasharray="4 3"/>` + T(x, h - 2, ref.label, { anchor: 'middle', size: 10, fill: '#555' }); }
  return `<svg width="${w}" height="${h}">${o}</svg>`;
}
function xy({ w, h, series, fmtX, fmtY, xMax = 1, yMax = 1, diag = false, xLabel = '', yLabel = '' }) {
  const m = { l: 46, r: 12, t: 22, b: 30 }, iw = w - m.l - m.r, ih = h - m.t - m.b, X = x => m.l + (x / xMax) * iw, Y = y => m.t + ih - (y / yMax) * ih;
  let o = yAxis(m.l, m.t, iw, ih, 0, yMax, fmtY);
  for (let i = 0; i <= 4; i++) o += T(X(xMax * i / 4), h - 14, fmtX(xMax * i / 4), { anchor: 'middle', size: 10 });
  o += T(m.l + iw, h - 2, xLabel, { anchor: 'end', size: 10 }) + T(m.l, 13, '', {});
  if (diag) o += `<line x1="${X(0)}" y1="${Y(0)}" x2="${X(xMax)}" y2="${Y(yMax)}" stroke="#999" stroke-dasharray="4 3"/>`;
  series.forEach(s => { o += `<polyline points="${s.points.map(p => X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1)).join(' ')}" fill="none" stroke="${s.color}" stroke-width="2.4"/>`; });
  o += legend(series.map(s => [s.name, s.color, 'line']).concat(diag ? [['Chance', '#999', 'dash']] : []), m.l, 13);
  return `<svg width="${w}" height="${h}">${o}</svg>`;
}
function table(headers, rows, align = []) {
  return `<table><thead><tr>${headers.map((x, i) => `<th style="text-align:${align[i] || 'left'}">${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r => '<tr>' + r.map((c, i) => `<td style="text-align:${align[i] || 'left'};${c && c.style ? c.style : ''}">${c && c.text != null ? c.text : c}</td>`).join('') + '</tr>').join('')}</tbody></table>`;
}
// Tableau-style highlight table (sequential blue), null cells shown as "<11"
function highlight(rowLabels, colLabels, matrix, fmt, { lo, hi, cellH = 18, labelW = 120, nullText = '&lt;11', color = [78, 121, 167] } = {}) {
  const flat = matrix.flat().filter(v => v != null), mn = lo != null ? lo : Math.min(...flat), mx = hi != null ? hi : Math.max(...flat);
  const bg = v => { const t = Math.max(0, Math.min(1, (v - mn) / (mx - mn || 1))); const c = color.map(ch => Math.round(255 + (ch - 255) * (0.08 + 0.92 * t))); return `rgb(${c.join(',')})`; };
  let h = `<table class="hl"><thead><tr><th style="width:${labelW}px"></th>${colLabels.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>`;
  matrix.forEach((r, i) => { h += `<tr><td class="rl">${rowLabels[i]}</td>` + r.map(v => v == null ? `<td class="sup" style="height:${cellH}px">${nullText}</td>` : `<td style="height:${cellH}px;background:${bg(v)};color:${(v - mn) / (mx - mn || 1) > 0.55 ? '#fff' : INK}">${fmt(v)}</td>`).join('') + '</tr>'; });
  return h + '</tbody></table>';
}

// ---------- page shell (Tableau-like: white canvas, sheet titles, filter column on the right) ----------
const CSS = `*{box-sizing:border-box}body{margin:0;width:1600px;height:900px;background:#fff;font-family:Arial,'Helvetica Neue',sans-serif;color:${INK};overflow:hidden}
.top{height:58px;display:flex;align-items:center;padding:0 18px;border-bottom:1px solid #D9D9D9}
.top h1{font-size:21px;margin:0;font-weight:700;color:#2B2B2B}.top .sub{font-size:12px;color:#777;margin-top:3px}
.tabs{margin-left:auto;display:flex;gap:2px}.tab{font-size:11.5px;padding:6px 11px;border:1px solid #D9D9D9;border-bottom:none;background:#F5F5F5;color:#555;border-radius:3px 3px 0 0}.tab.on{background:#fff;color:#1F1F1F;font-weight:700;border-top:3px solid #4E79A7}
.body{display:flex;height:810px}.main{width:1356px;padding:10px 10px 0 10px;display:flex;flex-wrap:wrap;align-content:flex-start;gap:8px 10px}
.side{width:244px;border-left:1px solid #E3E3E3;padding:12px 14px;background:#FAFAFA}
.side h4{font-size:11.5px;margin:12px 0 4px;color:#333}.dd{border:1px solid #C9C9C9;background:#fff;font-size:11.5px;padding:5px 8px;border-radius:2px;display:flex;justify-content:space-between}
.lg{font-size:11px;display:flex;align-items:center;gap:6px;margin:3px 0}.sw{width:11px;height:11px;display:inline-block}
.note{font-size:10.5px;color:#777;line-height:1.35;margin-top:10px}
.sheet{overflow:hidden}.sheet .st{font-size:13px;font-weight:700;color:#3A3A3A;margin:0 0 4px}.sheet .ss{font-weight:400;color:#888;font-size:11px}
.bans{display:flex;width:100%;border-bottom:1px solid #E3E3E3;padding-bottom:6px}.ban{flex:1;padding:4px 12px;border-right:1px solid #EEE}.ban:last-child{border-right:none}
.ban .l{font-size:11.5px;color:#666}.ban .v{font-size:27px;font-weight:700;color:#2B2B2B;margin-top:2px}.ban .d{font-size:11px;color:#777;margin-top:1px}
.good{color:#3D8B37!important}.bad{color:#D1452F!important}
table{border-collapse:collapse;width:100%;font-size:11.5px}th{font-weight:700;color:#555;padding:4px 6px;border-bottom:1px solid #CFCFCF;background:#fff}td{padding:3px 6px;border-bottom:1px solid #EFEFEF}
table.hl td{text-align:center;border:1px solid #fff;font-size:11px;padding:1px 3px}table.hl td.rl{text-align:right;color:#333;background:#fff;padding-right:8px;white-space:nowrap}table.hl th{font-size:10.5px;padding:2px}
td.sup{background:repeating-linear-gradient(45deg,#F4F4F4,#F4F4F4 4px,#E9E9E9 4px,#E9E9E9 8px);color:#888;font-style:italic}
.foot{height:32px;border-top:1px solid #D9D9D9;display:flex;align-items:center;padding:0 18px;font-size:11px;color:#666;gap:18px}.foot b{color:#B03A2E}`;
const TABS = ['Executive Overview', 'Capacity & Flow', 'LOS & Readmissions', 'Revenue Cycle', 'Forecast & Risk'];
const dq = M.dq;
function page({ file, n, title, sub, bans, sheets, filters, legendItems = [], notes = '' }) {
  const banHtml = bans ? `<div class="bans">${bans.map(b => `<div class="ban"><div class="l">${b.l}</div><div class="v">${b.v}</div><div class="d ${b.c || ''}">${b.d || '&nbsp;'}</div></div>`).join('')}</div>` : '';
  const sh = sheets.map(s => `<div class="sheet" style="width:${s.w}px;height:${s.h}px"><div class="st">${s.t}${s.s ? ` <span class="ss">${s.s}</span>` : ''}</div>${s.body(s.w, s.h - 22)}</div>`).join('');
  const side = filters.map(([a, b]) => `<h4>${a}</h4><div class="dd"><span>${b}</span><span>▾</span></div>`).join('') +
    (legendItems.length ? `<h4>Legend</h4>` + legendItems.map(([l, c]) => `<div class="lg"><span class="sw" style="background:${c}"></span>${l}</div>`).join('') : '') +
    `<div class="note">${notes}</div><div class="note">Row-level security: rows filtered to the facilities in the viewer's entitlement (USERNAME()). Patient counts 1–10 are suppressed (shown as &lt;11).</div>`;
  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>${CSS}</style></head><body>
<div class="top"><div><h1>${title}</h1><div class="sub">${sub}</div></div><div class="tabs">${TABS.map((t, i) => `<div class="tab${i === n - 1 ? ' on' : ''}">${t}</div>`).join('')}</div></div>
<div class="body"><div class="main">${banHtml}${sh}</div><div class="side">${side}</div></div>
<div class="foot"><b>Design mockup rendered from demo data — not a Tableau screenshot</b><span>Synthetic 3-hospital network · seed ${M.run.seed} · as of ${M.run.as_of_date}</span><span>DQ gate: ${dq.block_passed}/${dq.block_checks} BLOCK checks passed</span><span style="margin-left:auto">Source: python/outputs/metrics.json</span></div>
</body></html>`;
  fs.writeFileSync(path.join(OUT, file), html, 'utf8');
}
const months = uniq(D.network_monthly.map(r => r.month_start)).sort();
const mlab = months.map(ml);
const chg = (a, b, inv = false, f = v => pct(v)) => { const d = a - b; return { d: `${d >= 0 ? '▲' : '▼'} ${f(Math.abs(d))} vs 2024`, c: (d >= 0) !== inv ? 'good' : 'bad' }; };
const facs = ['F01', 'F02', 'F03'];
const facName = { F01: 'F01 North', F02: 'F02 Central', F03: 'F03 South' };
const legendFac = facs.map(f => [facName[f], FAC[f]]);
const baseFilters = [['Facility', '(All)'], ['Period', 'Jan 2024 – Dec 2025'], ['Payer', '(All)']];

// ===== 1. Executive overview =====
(function () {
  const adm = facs.map(f => ({ name: facName[f], color: FAC[f], values: months.map(m => (D.admissions_by_facility_month.find(r => r.facility_id === f && r.month_start === m) || {}).n || 0) }));
  const cd = D.census_daily;
  const rf = D.readmission_by_facility_2025, sat = D.satisfaction_facility_2025, mix = D.payer_mix_encounters_2025;
  page({
    file: '01-executive-overview.html', n: 1, title: 'Hospital Network — Executive Overview', sub: 'Inpatient volume, capacity, quality and revenue cycle · calendar 2025 vs 2024',
    filters: baseFilters, legendItems: legendFac,
    notes: `Readmissions: index discharges Jan–Nov 2025 (complete 30-day follow-up). Census = midnight census across ${cd[0].staffed_beds} staffed beds.`,
    bans: [
      { l: 'Inpatient discharges', v: num(K.ip_discharges), d: `${K.ip_discharges >= K0.ip_discharges ? '▲' : '▼'} ${pct(Math.abs(K.ip_discharges / K0.ip_discharges - 1))} vs 2024` },
      { l: 'Average LOS (days)', v: K.alos_days.toFixed(2), ...chg(K.alos_days, K0.alos_days, true, v => v.toFixed(2)) },
      { l: 'LOS O/E ratio', v: K.los_oe_ratio.toFixed(3), ...chg(K.los_oe_ratio, K0.los_oe_ratio, true, v => v.toFixed(3)) },
      { l: '30-day readmission rate', v: pct(K.readmission_rate_30d), ...chg(K.readmission_rate_30d, K0.readmission_rate_30d, true, v => pct(v) .replace('%', ' pts')) },
      { l: 'Bed occupancy', v: pct(K.occupancy_rate), d: `ADC ${K.avg_daily_census.toFixed(1)} · 2024 ${pct(K0.occupancy_rate)}` },
      { l: 'Patient top-box %', v: pct(K.top_box_rate), d: `rating 9–10 · 2024 ${pct(K0.top_box_rate)}` },
      { l: 'Initial denial rate', v: pct(K.initial_denial_rate), d: `Days in A/R ${M.ar_days_network_asof.toFixed(1)} (as of)` },
    ],
    sheets: [
      { t: 'Inpatient Admissions by Month', s: 'stacked by facility', w: 830, h: 390, body: (w, h) => bars({ w, h, labels: mlab, series: adm, fmt: num, every: 2 }) },
      { t: 'Daily Midnight Census vs Staffed Beds', s: 'network', w: 496, h: 390, body: (w, h) => { const idx = cd.map((r, i) => i); const lab = cd.map(r => r.census_date.slice(8, 10) === '01' && ['01', '04', '07', '10'].includes(r.census_date.slice(5, 7)) ? ml(r.census_date) : ''); return lines({ w, h, labels: lab, series: [{ name: 'Midnight census', color: T10[0], values: cd.map(r => r.midnight_census), area: true, width: 1.4 }, { name: 'Staffed beds', color: '#555', values: cd.map(r => r.staffed_beds), dash: true, width: 1.5 }], fmt: num, min: 100, max: 260 }); } },
      { t: '30-Day Readmission Rate by Facility', s: '2025', w: 440, h: 300, body: (w, h) => hbars({ w, h, items: rf.map(r => ({ label: facName[r.facility_id], value: r.rate, color: FAC[r.facility_id], text: `${pct(r.rate)}  (${num(r.r)} / ${num(r.n)})` })), fmt: pct, labelW: 92, ref: { v: K.readmission_rate_30d, label: 'Network ' + pct(K.readmission_rate_30d) }, max: 0.2 }) },
      { t: 'Inpatient Payer Mix', s: 'admissions 2025', w: 440, h: 300, body: (w, h) => { const t = sum(mix, r => r.n); return hbars({ w, h, items: mix.map((r, i) => ({ label: r.payer_name, value: r.n / t, color: r.payer_name === 'Commercial Plan B' ? T10[2] : T10[0], text: `${pct(r.n / t)}  (${num(r.n)})` })), fmt: pct, labelW: 124, max: 0.7 }); } },
      { t: 'Patient Experience: Top-Box %', s: '2025 surveys', w: 436, h: 300, body: (w, h) => hbars({ w, h, items: sat.map(r => ({ label: facName[r.facility_id], value: r.top_box, color: FAC[r.facility_id], text: `${pct(r.top_box)}  (n=${num(r.n)})` })), fmt: pct, labelW: 92, max: 0.8 }) },
    ],
  });
})();

// ===== 2. Capacity & flow =====
(function () {
  const units = uniq(D.occupancy_unit_month.map(r => r.dept_id)).sort();
  const mat = units.map(u => months.map(m => (D.occupancy_unit_month.find(r => r.dept_id === u && r.month_start === m) || {}).occupancy_rate ?? null));
  const ed = D.ed_monthly, orm = D.or_monthly;
  const ser = (arr, key) => facs.map(f => ({ name: facName[f], color: FAC[f], values: months.map(m => { const r = arr.find(x => x.facility_id === f && x.month_start === m); return r ? r[key] : null; }) }));
  const edh = D.ed_by_hour_2025;
  page({
    file: '02-capacity-and-flow.html', n: 2, title: 'Capacity & Patient Flow', sub: 'Unit occupancy, ED throughput and operating-room utilisation',
    filters: [['Facility', '(All)'], ['Period', 'Jan 2024 – Dec 2025'], ['Unit type', 'Inpatient units']], legendItems: legendFac,
    notes: `Occupancy = midnight census ÷ staffed beds (ratio of sums). OR utilisation = weekday in-room minutes ÷ (rooms × 600 min). Winter census was ${pct(M.planted_signals.winter_census_surge.winter_vs_summer)} above summer.`,
    sheets: [
      { t: 'Occupancy by Unit and Month', s: 'highlight table · midnight census ÷ staffed beds', w: 1336, h: 300, body: () => highlight(units, months.map(m => MON[+m.slice(5, 7) - 1] + '<br>' + m.slice(2, 4)), mat, v => Math.round(v * 100), { lo: 0.4, hi: 1.2, cellH: 16, labelW: 70 }) + `<div class="note" style="margin-top:4px">Values in %. F02-MED runs hottest as its LOS rises; ICU and F01-MED peak in winter.</div>` },
      { t: 'ED Median Door-to-Provider (min)', s: 'by month', w: 440, h: 230, body: (w, h) => lines({ w, h, labels: mlab, series: ser(ed, 'median_door_to_provider_min'), fmt: v => v.toFixed(0), every: 4, min: 0, max: 60 }) },
      { t: 'ED Left Without Being Seen %', s: 'by month', w: 440, h: 230, body: (w, h) => lines({ w, h, labels: mlab, series: ser(ed, 'lwbs_rate'), fmt: v => pct(v, 0), every: 4, max: 0.12, ref: { v: 0.02, label: '2% goal' } }) },
      { t: 'OR Utilisation', s: 'weekday block time', w: 436, h: 230, body: (w, h) => lines({ w, h, labels: mlab, series: ser(orm, 'or_utilization'), fmt: v => pct(v, 0), every: 4, min: 0.3, max: 0.9, ref: { v: 0.75, label: '75% target' } }) },
      { t: 'Average ED Arrivals by Hour of Day', s: '2025, stacked by facility', w: 1336, h: 170, body: (w, h) => bars({ w, h, labels: [...Array(24).keys()].map(x => String(x).padStart(2, '0')), series: facs.map(f => ({ name: facName[f], color: FAC[f], values: [...Array(24).keys()].map(hr => (edh.find(r => r.facility_id === f && r.arrival_hour === hr) || {}).arrivals_per_day || 0) })), fmt: v => v.toFixed(0), legendOn: false, ml: 40 }) },
    ],
  });
})();

// ===== 3. LOS & readmissions =====
(function () {
  const units = uniq(D.los_oe_unit_month.map(r => r.dept_id)).sort();
  const hot = M.planted_signals.rising_los_unit.detected;
  const series = units.map(u => ({ name: u === hot ? u + ' (highlighted)' : null, color: u === hot ? T10[1] : '#C9C9C9', width: u === hot ? 3 : 1.2, values: months.map(m => { const r = D.los_oe_unit_month.find(r => r.dept_id === u && r.month_start === m); return r && r.n >= 11 ? r.oe : null; }), endLabel: u === hot ? u : null }));
  series.sort((a, b) => (a.width > b.width) - (b.width > a.width));
  const drg = D.los_by_drg_2025;
  const rq = D.rpt_readmission_unit_quarter_2025, rUnits = uniq(rq.map(r => r.dept_id)).sort(), qs = uniq(rq.map(r => r.year_quarter)).sort();
  const rmat = rUnits.map(u => qs.map(q => { const r = rq.find(x => x.dept_id === u && x.year_quarter === q); return r ? r.readmission_rate : null; }));
  const sup = rq.filter(r => r.is_suppressed).length;
  const rd = D.readmission_by_drg_network;
  const DRGN = Object.fromEntries(drg.map(r => [r.drg_group_id, r.drg_group_name]));
  const s = M.planted_signals.rising_los_unit;
  page({
    file: '03-los-and-readmissions.html', n: 3, title: 'Length of Stay & Readmissions', sub: 'Observed vs expected LOS by unit and DRG group · 30-day all-cause unplanned readmissions',
    filters: [['Facility', '(All)'], ['Discharge period', 'Jan 2024 – Dec 2025'], ['Unit', '(All)']],
    legendItems: [[hot + ' (selected)', T10[1]], ['Other inpatient units', '#C9C9C9'], ['Suppressed cell (n<11)', '#E9E9E9']],
    notes: `${hot} LOS O/E moved from ${s.oe_h1_2024.toFixed(2)} (H1 2024) to ${s.oe_h2_2025.toFixed(2)} (H2 2025), +${pct(s.change_pct, 0)}; median change in other units ${pct(s.median_change_other_units, 1)}. O/E = Σ actual LOS ÷ Σ expected LOS.`,
    sheets: [
      { t: 'LOS O/E Ratio by Inpatient Unit', s: 'monthly, highlight on the outlier unit', w: 850, h: 330, body: (w, h) => lines({ w, h, labels: mlab, series, fmt: v => v.toFixed(2), every: 2, min: 0.6, max: 1.8, ref: { v: 1, label: 'O/E = 1.0' } }) },
      { t: 'LOS O/E by DRG Group', s: '2025 discharges', w: 476, h: 330, body: (w, h) => hbars({ w, h, items: drg.map(r => ({ label: r.drg_group_name.length > 26 ? r.drg_group_name.slice(0, 25) + '…' : r.drg_group_name, value: r.oe, color: T10[0], text: `${r.oe.toFixed(2)}  (${num(r.n)})` })), fmt: v => v.toFixed(2), labelW: 178, ref: { v: 1, label: '1.0' }, max: 1.4 }) },
      { t: 'Readmission Rate by Unit and Quarter', s: `rpt view · ${sup} of ${rq.length} cells suppressed`, w: 560, h: 400, body: () => highlight(rUnits, qs, rmat, v => pct(v), { lo: 0.05, hi: 0.2, cellH: 20, labelW: 80, color: [225, 87, 89] }) },
      { t: '30-Day Readmission Rate by DRG Group', s: 'network, Jan 2024 – Nov 2025', w: 766, h: 400, body: (w, h) => hbars({ w, h, items: rd.map(r => ({ label: (DRGN[r.drg_group_id] || r.drg_group_id).slice(0, 30), value: r.rate, color: r.rate > 0.16 ? T10[2] : T10[0], text: `${pct(r.rate)}  (${num(r.r)} / ${num(r.n)})` })), fmt: pct, labelW: 196, ref: { v: sum(rd, r => r.r) / sum(rd, r => r.n), label: 'Network ' + pct(sum(rd, r => r.r) / sum(rd, r => r.n)) }, max: 0.25 }) },
    ],
  });
})();

// ===== 4. Revenue cycle =====
(function () {
  const p = D.payer_2025, ar = D.ar_days_asof, dr = D.denial_reasons;
  const hp = M.planted_signals.high_denial_payer;
  const pay = uniq(D.denial_rate_payer_month.map(r => r.payer_id)).filter(x => x !== 'P06').sort();
  const pname = Object.fromEntries(p.map(r => [r.payer_id, r.payer_name]));
  const drs = pay.map((id, i) => ({ name: pname[id], color: id === hp.detected ? T10[2] : ['#4E79A7', '#76B7B2', '#59A14F', '#B07AA1', '#9C755F'][i], width: id === hp.detected ? 2.8 : 1.5, values: months.map(m => m >= '2025-12' ? null : (D.denial_rate_payer_month.find(r => r.payer_id === id && r.month_start === m) || {}).rate ?? null) }));
  const ard = D.ar_days_network_month;
  page({
    file: '04-revenue-cycle.html', n: 4, title: 'Revenue Cycle — Claims, Denials & A/R', sub: 'Inpatient and outpatient claims by submit date · 2025 unless stated',
    filters: [['Facility', '(All)'], ['Submit period', 'Jan 2025 – Dec 2025'], ['Payer', '(All)']],
    legendItems: [[`${pname[hp.detected]} (outlier)`, T10[2]], ['Other payers', T10[0]]],
    notes: `${pname[hp.detected]}: initial denial rate ${pct(hp.denial_rate)} vs median ${pct(hp.median_other_insured_payers)} for other insured payers; ${pct(hp.top_reason_share, 0)} of its denials are ${hp.top_reason} (prior authorization). Self-pay has no payer adjudication and is excluded from denial rates.`,
    bans: [
      { l: 'Gross charges (billed)', v: usd(K.billed_amount), d: `${num(K.claims)} claims` },
      { l: 'Allowed (expected net)', v: usd(K.allowed_amount), d: `${pct(K.allowed_amount / K.billed_amount)} of billed` },
      { l: 'Paid to date', v: usd(K.paid_amount), d: 'open claims not yet paid' },
      { l: 'Net collection (closed)', v: pct(K.net_collection_rate_closed), d: 'paid ÷ allowed, closed claims' },
      { l: 'Initial denial rate', v: pct(K.initial_denial_rate), d: `2024 ${pct(K0.initial_denial_rate)}` },
      { l: 'Days in A/R', v: M.ar_days_network_asof.toFixed(1), d: `as of ${M.run.as_of_date}` },
    ],
    sheets: [
      { t: 'Initial Denial Rate by Payer', s: 'adjudicated claims, 2025', w: 440, h: 290, body: (w, h) => hbars({ w, h, items: p.filter(r => r.payer_id !== 'P06').sort((a, b) => b.denial_rate - a.denial_rate).map(r => ({ label: r.payer_name, value: r.denial_rate, color: r.payer_id === hp.detected ? T10[2] : T10[0] })), fmt: v => pct(v), labelW: 124, ref: { v: K.initial_denial_rate, label: 'All payers ' + pct(K.initial_denial_rate) }, max: 0.2 }) },
      { t: 'Initial Denial Rate by Month', s: 'by payer · Jan 24 – Nov 25 (Dec still adjudicating)', w: 460, h: 290, body: (w, h) => lines({ w, h, labels: mlab, series: drs, fmt: v => pct(v, 0), every: 4, max: 0.24, legendOn: false }) },
      { t: 'Days in A/R by Payer', s: `as of ${M.run.as_of_date}`, w: 416, h: 290, body: (w, h) => hbars({ w, h, items: ar.map(r => ({ label: r.payer_name, value: r.days_in_ar, color: r.payer_id === hp.detected ? T10[2] : r.payer_id === 'P06' ? '#BAB0AC' : T10[0], text: `${r.days_in_ar.toFixed(1)} d  (${usd(r.open_ar_amount)})` })), fmt: v => v.toFixed(1), labelW: 124, ref: { v: M.ar_days_network_asof, label: 'Network ' + M.ar_days_network_asof.toFixed(1) }, max: 115 }) },
      { t: 'Top Denial Reasons', s: `all denials Jan 2024 – Dec 2025 · ${pname[hp.detected]} highlighted`, w: 660, h: 320, body: (w, h) => bars({ w, h, labels: dr.map(r => r.denial_reason_code), series: [{ name: pname[hp.detected], color: T10[2], values: dr.map(r => r.n_p04) }, { name: 'Other payers', color: T10[0], values: dr.map(r => r.n - r.n_p04) }], fmt: num }) },
      { t: 'Billed → Allowed → Paid by Payer', s: '2025', w: 666, h: 320, body: (w, h) => bars({ w, h, labels: p.map(r => r.payer_name.replace('Commercial ', 'Comm. ')), series: [{ name: 'Billed', color: '#A0CBE8', values: p.map(r => r.billed) }, { name: 'Allowed', color: T10[0], values: p.map(r => r.allowed) }, { name: 'Paid', color: T10[4], values: p.map(r => r.paid) }], stacked: false, fmt: usd, ml: 54 }) },
    ],
  });
})();

// ===== 5. Forecast & risk =====
(function () {
  const fc = M.census_forecast, rm = M.readmission_model;
  const hist = D.census_daily.filter(r => r.census_date >= '2025-06-01');
  const bt = Object.fromEntries(fc.series.map(r => [r.date, r.forecast]));
  const fwd = fc.forward_forecast;
  const dates = hist.map(r => r.census_date).concat(fwd.map(r => r.date));
  const lab = dates.map(d => d.slice(8, 10) === '01' ? ml(d) : '');
  const actual = dates.map(d => { const r = hist.find(x => x.census_date === d); return r ? r.midnight_census : null; });
  const back = dates.map(d => bt[d] ?? null);
  const fw = dates.map(d => { const r = fwd.find(x => x.date === d); return r ? r.forecast : null; });
  const dec = rm.deciles;
  page({
    file: '05-forecast-and-risk.html', n: 5, title: 'Census Forecast & Readmission Risk', sub: 'Daily census forecast with rolling-origin back-test · logistic-regression readmission risk on a time-based hold-out',
    filters: [['Facility', '(All — network)'], ['Back-test origins', 'Jul – Dec 2025'], ['Horizon', `${fc.horizon_days} days`]],
    legendItems: [['Actual census', T10[0]], ['Back-test forecast', T10[1]], ['Forward forecast', T10[2]]],
    notes: `Forecast: ${fc.method}. Model: ${rm.model}. ${rm.split}. Scores are decision support for discharge planning, not a clinical diagnosis.`,
    bans: [
      { l: 'Back-test MAPE (model)', v: pct(fc.mape_model, 2), d: `6 origins × ${fc.horizon_days} days` },
      { l: 'Seasonal-naive MAPE', v: pct(fc.mape_seasonal_naive, 2), d: 'same weekday last week' },
      { l: 'Same-day-last-year MAPE', v: pct(fc.mape_same_weekday_last_year, 2), d: 't − 364 days' },
      { l: 'Readmission AUC (test)', v: rm.auc_test.toFixed(3), d: `train ${rm.auc_train.toFixed(3)} · n=${num(rm.test_rows)}` },
      { l: 'Top-decile readmit rate', v: pct(rm.top_decile_rate), d: `${rm.top_decile_lift.toFixed(2)}× base rate ${pct(rm.test_base_rate)}` },
    ],
    sheets: [
      { t: 'Network Midnight Census — Actual, Back-test and Forward Forecast', s: 'Jun 2025 – Jan 2026', w: 1336, h: 300, body: (w, h) => lines({ w, h, labels: lab, series: [{ name: 'Actual', color: T10[0], values: actual, width: 1.6 }, { name: 'Back-test forecast (28-day horizon from each month start)', color: T10[1], values: back, width: 1.6 }, { name: 'Forward forecast from as-of date', color: T10[2], values: fw, dash: true, width: 2 }], fmt: num, min: 100, max: 260 }) },
      { t: 'ROC Curve — Test Set', s: `AUC ${rm.auc_test.toFixed(3)}`, w: 330, h: 330, body: (w, h) => xy({ w, h, series: [{ name: 'Logistic regression', color: T10[0], points: rm.roc_curve }], fmtX: v => v.toFixed(2), fmtY: v => v.toFixed(2), diag: true, xLabel: 'false-positive rate' }) },
      { t: 'Observed vs Predicted by Risk Decile', s: 'test set', w: 470, h: 330, body: (w, h) => bars({ w, h, labels: dec.map(d => 'D' + d.decile), series: [{ name: 'Observed readmission rate', color: T10[0], values: dec.map(d => d.observed_rate) }], lines: [{ name: 'Mean predicted', color: T10[1], values: dec.map(d => d.mean_predicted) }], fmt: v => pct(v, 0), max: 0.6 }) },
      { t: 'Back-test by Origin', s: 'MAPE', w: 516, h: 330, body: () => table(['Origin', 'Model', 'Seasonal naive', 'Last year'], fc.origins.map(o => [o.origin, { text: pct(o.mape_model), style: o.mape_model <= Math.min(o.mape_seasonal_naive, o.mape_same_weekday_last_year) ? 'font-weight:700;color:#3D8B37' : '' }, pct(o.mape_seasonal_naive), pct(o.mape_same_weekday_last_year)]), ['left', 'right', 'right', 'right']) + `<div class="note">Model wins ${fc.origins.filter(o => o.mape_model <= Math.min(o.mape_seasonal_naive, o.mape_same_weekday_last_year)).length} of ${fc.origins.length} origins (bold). Strongest model coefficients: ${rm.top_coefficients.slice(0, 3).map(c => c[0].replace(/^(num|cat)__/, '') + ' ' + (c[1] > 0 ? '+' : '') + c[1]).join(', ')}.</div>` },
    ],
  });
})();
console.log('pages:', fs.readdirSync(OUT).filter(f => f.endsWith('.html')).join(', '));
