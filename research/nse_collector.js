// NSE quarterly-results collector — runs inside the user's own Chrome tabs.
//
// NSE serves these pages only to a real browser, so collection happens in two
// tabs, slowly, and stops at the first refusal:
//   Phase 1 (tab on https://www.nseindia.in/...): for each symbol, list its
//     quarterly result filings from the legacy feed (to Dec 2024) and the
//     Integrated Filing feed (Mar 2025 on). Saves nse_index_<tag>.json.
//   Phase 2 (tab on https://nsearchives.nseindia.in/...): the index is uploaded,
//     the first-announced STANDALONE filing of each quarter is read (consolidated
//     only when no standalone exists) and the needed XBRL facts extracted.
//     Saves nse_facts_<tag>.json.
// Both files land in Downloads; research code moves them under
// src/backend/app/data/backtest/fundamentals/raw/.

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PACE_MS = 1500;

function saveJson(name, obj) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(obj)], { type: "application/json" }));
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// ---- Phase 1 -----------------------------------------------------------------
async function listSymbol(sym) {
  const rows = [];
  const r1 = await fetch(`/api/corporates-financial-results?index=equities&symbol=${encodeURIComponent(sym)}&period=Quarterly`);
  if (!r1.ok) throw new Error(`legacy ${sym} HTTP ${r1.status}`);
  const a = await r1.json();
  for (const x of Array.isArray(a) ? a : a.data || [])
    rows.push(["L", x.toDate, x.broadCastDate, x.consolidated, x.xbrl, x.resultDetailedDataLink || "", x.reInd || ""]);
  await sleep(PACE_MS);
  for (let page = 1; ; page++) {
    const r2 = await fetch(`/api/integrated-filing-results?symbol=${encodeURIComponent(sym)}&type=Integrated%20Filing-%20Financials&page=${page}&size=20`);
    if (!r2.ok) throw new Error(`integrated ${sym} HTTP ${r2.status}`);
    const j = await r2.json();
    for (const x of j.data || [])
      rows.push(["I", x.qe_Date, x.broadcast_Date, x.consolidated, x.xbrl, x.type_Sub || "", x.revised_Date || ""]);
    if (page * 20 >= (j.totalCount || 0)) break;
    await sleep(PACE_MS);
  }
  return rows;
}

async function phase1(symbols, tag) {
  const st = (window.__p1 = { tag, done: 0, total: symbols.length, error: null, index: {} });
  for (const s of symbols) {
    try {
      st.index[s] = await listSymbol(s);
    } catch (e) {
      st.error = String(e);
      break;                                 // stop at the first refusal
    }
    st.done++;
    await sleep(PACE_MS);
  }
  saveJson(`nse_index_${tag}.json`, { tag, error: st.error, index: st.index });
  st.saved = true;
}

// ---- Phase 2 -----------------------------------------------------------------
const FACTS = [
  "Symbol", "DateOfStartOfReportingPeriod", "DateOfEndOfReportingPeriod",
  "NatureOfReportStandaloneConsolidated", "RevenueFromOperations", "OtherIncome", "Income",
  "FinanceCosts", "DepreciationDepletionAndAmortisationExpense", "ProfitBeforeExceptionalItemsAndTax",
  "ExceptionalItemsBeforeTax", "ProfitBeforeTax", "TaxExpense", "ProfitLossForPeriod",
  "PaidUpValueOfEquityShareCapital", "FaceValueOfEquityShareCapital",
  "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
  "BasicEarningsLossPerShareFromContinuingOperations",
  // balance sheet (half-year / year-end filings only)
  "Equity", "EquityShareCapital", "OtherEquity", "BorrowingsNoncurrent", "BorrowingsCurrent",
  "Assets", "CashAndCashEquivalents",
  // banks / NBFC variants
  "InterestEarned", "TotalIncome", "InterestExpended",
];

function extract(xml) {
  const out = {};
  for (const tag of FACTS) {
    for (const ctx of ["OneD", "OneI", "FourD"]) {
      const m = xml.match(new RegExp(`<in-[a-z-]+:${tag}\\b[^>]*contextRef="${ctx}"[^>]*>([^<]*)<`));
      if (m) out[`${tag}@${ctx}`] = m[1];
    }
  }
  return out;
}

async function gzipJson(obj) {
  const stream = new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream("gzip"));
  return await new Response(stream).blob();
}

function saveBlob(name, blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function pickFilings(index) {
  // First-announced standalone filing per quarter (consolidated as fallback).
  const pick = [];
  const parseD = (s) => new Date(String(s).replace(/-/g, " "));
  for (const [sym, rows] of Object.entries(index)) {
    const byQ = {};
    for (const r of rows) {
      const [, qEnd, bcast, cons, xbrl] = r;
      if (!xbrl || xbrl.endsWith("/-") || xbrl.endsWith("/null")) continue;
      const std = /non-consolidated|standalone/i.test(cons || "");
      const k = String(qEnd).toUpperCase();
      const cur = byQ[k];
      const better = !cur || (std && !cur.std) || (std === cur.std && parseD(bcast) < parseD(cur.bcast));
      if (better) byQ[k] = { sym, qEnd, bcast, std, xbrl };
    }
    pick.push(...Object.values(byQ));
  }
  return pick;
}

async function fetchRetry(url) {
  // Retry temporary server errors (5xx) and dropped connections up to 30 times,
  // a minute apart (rides out a short sleep or outage); a 4xx answer is returned at once for the caller to judge.
  for (let i = 0; ; i++) {
    try {
      const r = await fetch(url);
      if (r.ok || r.status < 500 || i >= 30) return r;
    } catch (e) {
      if (i >= 30) throw e;
    }
    await sleep(60000);
  }
}

// Batched phase 2: per batch of symbols, one gzipped file holding the extracted
// facts AND the full original XBRL text, so filings never need downloading
// again. A file NSE no longer has (404) is recorded as missing and skipped;
// any other refusal stops the run, which resumes with startBatch/startItem.
async function phase2Batches(index, tag, batchSize = 25, startBatch = 0, startItem = 0) {
  const syms = Object.keys(index);
  const st = (window.__p2 = { tag, batch: startBatch, batches: Math.ceil(syms.length / batchSize),
                              done: 0, total: 0, error: null, missing: [], savedBatches: [] });
  for (let b = startBatch; b * batchSize < syms.length; b++) {
    st.batch = b;
    const sub = Object.fromEntries(syms.slice(b * batchSize, (b + 1) * batchSize).map((s) => [s, index[s]]));
    const skip = b === startBatch ? startItem : 0;
    const pick = pickFilings(sub).slice(skip);
    st.done = 0; st.total = pick.length;
    const facts = [], raw = {}, missing = [];
    for (const p of pick) {
      const path = p.xbrl.replace(/^https:\/\/nsearchives\.nseindia\.(in|com)/, "");
      try {
        const r = await fetchRetry(path);
        if (r.status === 404) { missing.push({ ...p, status: 404 }); st.missing.push(`${p.sym} ${p.qEnd}`); }
        else if (!r.ok) throw new Error(`xbrl ${p.sym} ${p.qEnd} HTTP ${r.status}`);
        else { const text = await r.text(); raw[path] = text; facts.push({ ...p, f: extract(text) }); }
      } catch (e) {
        st.error = String(e);
        break;
      }
      st.done++;
      await sleep(PACE_MS);
    }
    const id = `${tag}_b${String(b).padStart(2, "0")}` + (skip ? `_from${skip}` : "");
    saveBlob(`nse_${id}.json.gz`,
             await gzipJson({ tag, batch: b, startItem: skip, symbols: Object.keys(sub), error: st.error,
                              facts, missing, raw }));
    st.savedBatches.push(b);
    if (st.error) return;
    await sleep(PACE_MS);
  }
  st.finished = true;
}

async function phase2(index, tag) {
  // first-announced standalone filing per quarter (consolidated as fallback)
  const pick = [];
  const parseD = (s) => new Date(s.replace(/-/g, " "));
  for (const [sym, rows] of Object.entries(index)) {
    const byQ = {};
    for (const r of rows) {
      const [, qEnd, bcast, cons, xbrl] = r;
      if (!xbrl || xbrl.endsWith("/-") || xbrl.endsWith("/null")) continue;
      const std = /non-consolidated|standalone/i.test(cons || "");
      const k = String(qEnd).toUpperCase();
      const cur = byQ[k];
      const better = !cur || (std && !cur.std) || (std === cur.std && parseD(bcast) < parseD(cur.bcast));
      if (better) byQ[k] = { sym, qEnd, bcast, std, xbrl };
    }
    pick.push(...Object.values(byQ));
  }
  const st = (window.__p2 = { tag, done: 0, total: pick.length, error: null, facts: [] });
  for (const p of pick) {
    const path = p.xbrl.replace(/^https:\/\/nsearchives\.nseindia\.(in|com)/, "");
    try {
      const r = await fetch(path);
      if (!r.ok) throw new Error(`xbrl ${p.sym} ${p.qEnd} HTTP ${r.status}`);
      st.facts.push({ ...p, f: extract(await r.text()) });
    } catch (e) {
      st.error = String(e);
      break;
    }
    st.done++;
    await sleep(PACE_MS);
  }
  saveJson(`nse_facts_${tag}.json`, { tag, error: st.error, facts: st.facts });
  st.saved = true;
}
