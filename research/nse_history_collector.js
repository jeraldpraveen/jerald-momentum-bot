// NSE history collector — runs inside the user's own Chrome (gentle mode).
//
// Step B (tab on https://www.nseindia.in/...): corporate actions, quarter by
//   quarter, 2006-2026 -> nse_ca_all.json.gz (one file).
// Step A (tab on https://nsearchives.nseindia.in/...): every daily equity
//   bhavcopy 2006-2026, unzipped in the browser, one gzipped bundle per month
//   -> nse_bhav_YYYY-MM.json.gz  {month, days: {YYYY-MM-DD: csvText}, missing: [...]}.
//
// Gentle mode: PACE_MS between requests; work WORK_MIN minutes then rest
// REST_MIN minutes; a 404 (holiday) is recorded and skipped; ANY other failure
// stops the run (no retry loop), after saving what the month already has.
// Files land in Downloads; research/download_watcher.py moves them into
// src/backend/app/data/backtest/nse_history/raw/.

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PACE_MS = 6000, WORK_MIN = 60, REST_MIN = 20;

async function gzipJson(obj) {
  const s = new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream("gzip"));
  return await new Response(s).blob();
}
function saveBlob(name, blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
}
const pad = (n) => String(n).padStart(2, "0");
const MON = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];

// ---- Step B: corporate actions -----------------------------------------------
async function collectActions(fromYear = 2006, toYear = 2026) {
  const st = (window.__ca = { done: 0, total: (toYear - fromYear + 1) * 4, rows: [], error: null });
  const qs = [["01-01", "31-03"], ["01-04", "30-06"], ["01-07", "30-09"], ["01-10", "31-12"]];
  for (let y = fromYear; y <= toYear; y++) {
    for (const [a, b] of qs) {
      try {
        const r = await fetch(`/api/corporates-corporateActions?index=equities&from_date=${a}-${y}&to_date=${b}-${y}`);
        if (!r.ok) throw new Error(`actions ${a}-${y} HTTP ${r.status}`);
        const j = await r.json();
        st.rows.push(...(Array.isArray(j) ? j : j.data || []));
      } catch (e) { st.error = String(e); break; }
      st.done++;
      await sleep(PACE_MS);
    }
    if (st.error) break;
  }
  saveBlob("nse_ca_all.json.gz", await gzipJson({ error: st.error, quarters: st.done, rows: st.rows }));
  st.saved = true;
}

// ---- Step A: daily bhavcopies --------------------------------------------------
// Minimal zip reader: the archive holds one CSV; sizes come from the central
// directory (local headers may defer them to a data descriptor).
async function unzipFirst(buf) {
  const dv = new DataView(buf);
  let eocd = -1;
  for (let i = buf.byteLength - 22; i >= Math.max(0, buf.byteLength - 70000); i--) {
    if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error("not a zip");
  const cd = dv.getUint32(eocd + 16, true);
  const method = dv.getUint16(cd + 10, true);
  const csize = dv.getUint32(cd + 20, true);
  const lho = dv.getUint32(cd + 42, true);
  const start = lho + 30 + dv.getUint16(lho + 26, true) + dv.getUint16(lho + 28, true);
  const data = buf.slice(start, start + csize);
  if (method === 0) return new TextDecoder().decode(data);
  const s = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return await new Response(s).text();
}

function bhavUrls(d) {
  const y = d.getFullYear(), m = d.getMonth(), dd = pad(d.getDate());
  const oldU = `/content/historical/EQUITIES/${y}/${MON[m]}/cm${dd}${MON[m]}${y}bhav.csv.zip`;
  const newU = `/content/cm/BhavCopy_NSE_CM_0_0_0_${y}${pad(m + 1)}${dd}_F_0000.csv.zip`;
  return y > 2024 || (y === 2024 && m >= 6) ? [newU, oldU] : [oldU, newU];
}

async function fetchDay(d) {
  for (const u of bhavUrls(d)) {
    const r = await fetch(u);                      // a network failure throws -> run stops
    if (r.status === 404) continue;
    if (!r.ok) throw new Error(`bhav ${d.toISOString().slice(0, 10)} HTTP ${r.status}`);
    const buf = await r.arrayBuffer();
    if (new DataView(buf).getUint32(0, true) !== 0x04034b50) continue;   // not a zip (holiday page)
    return await unzipFirst(buf);
  }
  return null;                                     // no file: holiday
}

async function collectBhav(fromMonth = "2006-01", toDate = "2026-12-09") {
  const end = new Date(toDate + "T00:00:00");
  let [y, m] = fromMonth.split("-").map(Number); m -= 1;
  const st = (window.__bhav = { month: null, months: 0, days: 0, missing: 0, error: null,
                                resting: false, finished: false });
  let workStart = Date.now();
  while (new Date(y, m, 1) <= end) {
    const key = `${y}-${pad(m + 1)}`;
    st.month = key;
    const bundle = { month: key, days: {}, missing: [] };
    for (let d = new Date(y, m, 1); d.getMonth() === m && d <= end; d.setDate(d.getDate() + 1)) {
      if (d.getDay() === 0 || d.getDay() === 6) continue;
      if ((Date.now() - workStart) / 60000 > WORK_MIN) {           // gentle: rest
        st.resting = true; await sleep(REST_MIN * 60000); st.resting = false; workStart = Date.now();
      }
      const iso = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
      try {
        const csv = await fetchDay(new Date(d));
        if (csv === null) { bundle.missing.push(iso); st.missing++; } else { bundle.days[iso] = csv; st.days++; }
      } catch (e) { st.error = `${iso}: ${e}`; break; }
      await sleep(PACE_MS);
    }
    bundle.error = st.error;
    saveBlob(`nse_bhav_${key}${st.error ? "_partial" : ""}.json.gz`, await gzipJson(bundle));
    st.months++;
    if (st.error) return;
    m += 1; if (m > 11) { m = 0; y += 1; }
  }
  st.finished = true;
}

// ---- Step E: shareholding (pledging) ---------------------------------------------
// E1 (tab on https://www.nseindia.in/...): the quarterly shareholding master
//   list per symbol -> nse_shpm_NNN.json.gz {symbols: {SYM: [rows]}, empty: [...]}.
// E2 (tab on https://nsearchives.nseindia.in/...): the XBRL file of each needed
//   quarter -> nse_shpx_NNN.json.gz {files: {"SYM|DATE": xmlText}}.
// Same gentle rules: pace, work/rest, stop at the first failure (no retries).
const SHP_KEEP = ["date", "broadcastDate", "submissionDate", "xbrl", "pr_and_prgrp",
                  "public_val", "recordId", "revisedData", "revisedDate", "isin", "name"];

async function gentle(st) {
  if ((Date.now() - st.workStart) / 60000 > WORK_MIN) {
    st.resting = true; await sleep(REST_MIN * 60000); st.resting = false; st.workStart = Date.now();
  }
}

async function collectShpMaster(symbols, batch = 100, startIndex = 0) {
  const st = (window.__shpm = { done: startIndex, total: symbols.length, empty: 0, error: null,
                                resting: false, finished: false, workStart: Date.now() });
  for (let b = Math.floor(startIndex / batch) * batch; b < symbols.length; b += batch) {
    const out = { symbols: {}, empty: [] };
    for (let i = Math.max(b, startIndex); i < Math.min(b + batch, symbols.length); i++) {
      await gentle(st);
      const sym = symbols[i];
      try {
        const r = await fetch(`/api/corporate-share-holdings-master?index=equities&symbol=${encodeURIComponent(sym)}`,
                              { headers: { accept: "application/json" } });
        if (!r.ok) throw new Error(`master ${sym} HTTP ${r.status}`);
        const j = await r.json();
        const rows = (Array.isArray(j) ? j : j.data || []).map(
          (x) => Object.fromEntries(SHP_KEEP.map((k) => [k, x[k] ?? null])));
        if (rows.length) out.symbols[sym] = rows; else { out.empty.push(sym); st.empty++; }
      } catch (e) { st.error = String(e); break; }
      st.done = i + 1;
      await sleep(PACE_MS);
    }
    out.error = st.error;
    saveBlob(`nse_shpm_${String(b / batch).padStart(3, "0")}${st.error ? "_partial" : ""}.json.gz`,
             await gzipJson(out));
    if (st.error) return;
  }
  st.finished = true;
}

// items: [{key: "SYM|DATE", path: "/corporate/xbrl/SHP_....xml"}]
async function collectShpXbrl(items, batch = 100, startIndex = 0) {
  const st = (window.__shpx = { done: startIndex, total: items.length, missing: 0, error: null,
                                resting: false, finished: false, workStart: Date.now() });
  for (let b = Math.floor(startIndex / batch) * batch; b < items.length; b += batch) {
    const out = { files: {}, missing: [] };
    for (let i = Math.max(b, startIndex); i < Math.min(b + batch, items.length); i++) {
      await gentle(st);
      const it = items[i];
      try {
        const r = await fetch(it.path);
        if (r.status === 404) { out.missing.push(it.key); st.missing++; }
        else if (!r.ok) throw new Error(`xbrl ${it.key} HTTP ${r.status}`);
        else out.files[it.key] = await r.text();
      } catch (e) { st.error = String(e); break; }
      st.done = i + 1;
      await sleep(PACE_MS);
    }
    out.error = st.error;
    saveBlob(`nse_shpx_${String(b / batch).padStart(3, "0")}${st.error ? "_partial" : ""}.json.gz`,
             await gzipJson(out));
    if (st.error) return;
  }
  st.finished = true;
}
