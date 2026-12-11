import {useMemo, useState} from 'react'
import type {EFinding, Run} from './engineApi'
import {Card, Sev} from './Sentinel'

const pct = (x: number, d = 1) => `${(x * 100).toFixed(d)}%`
const chs = (m?: number | null) => m == null ? '—' : `${Math.floor(m / 1000)}+${String(Math.round(m % 1000)).padStart(3, '0')}`
const sc = (x: number) => `${Math.max(0, Math.min(100, (x - 0.5) / 0.5 * 100))}%`  // reliability bars: 50–100 %
const ROLE: Record<string, string> = {schedule: 'Schedule B', report: 'DPR report', plan_profile: 'Plan & profile', gad: 'GAD', estimate: 'Estimate'}

/* ------------------------------------------------------------------ truth discovery, inside an observation */
export function TruthBox({t}: {t: any}) {
  const top = t.likely_wrong?.[0]
  return <div className="mb-3 rounded-lg border border-violet-200 bg-violet-50 p-3 text-sm" data-testid="truth-box">
    <div className="mb-1 font-bold text-violet-950">Which document is most likely wrong?</div>
    <p className="m-0 mb-2 text-xs text-violet-900">Every document's reliability is learnt from all the structures it lists (Dawid–Skene, EM). Probability that each value is the right one:</p>
    {t.candidates.map((c: any) => <div key={c.display} className="mb-1.5">
      <div className="grid grid-cols-[130px_1fr_56px] items-center gap-2">
        <span className="mono text-xs font-semibold">{c.display}</span>
        <span className="h-3 overflow-hidden rounded bg-white"><span style={{width: pct(c.posterior)}} className="block h-3 bg-violet-600" /></span>
        <span className="text-right mono text-xs">{pct(c.posterior)}</span></div>
      <div className="text-[11px] text-slate-600">{c.roles.map((r: string) => ROLE[r] || r).join(', ')} · {c.sources.join(' · ')}</div></div>)}
    <p className="m-0 mt-1 text-xs text-violet-950">{t.verdict === 'balanced'
      ? 'The documents are evenly balanced: confirm against the design basis before correcting.'
      : <>Correct first: <strong>{ROLE[top?.role] || top?.role}</strong> ({top?.source}; track record {pct(top?.reliability || 0)}).</>}</p>
  </div>
}

/* ------------------------------------------------------------------ document reliability table */
export function Reliability({run}: {run: Run}) {
  const T = run.technical?.truth
  if (!T?.sources?.length) return null
  return <Card title="How reliable is each document?">
    <p className="mt-0 text-sm text-slate-700">Learnt from {T.items_total} structure attributes (chainage, span, clearance) across all documents; {T.disputed} are disputed. A document that disagrees with the others on many structures earns a lower reliability, and its values weigh less when two documents disagree.</p>
    <table className="w-full text-xs" data-testid="reliability"><thead><tr className="text-left text-slate-600"><th className="p-1">Document</th><th>Role</th><th className="w-1/3">Reliability (90 % interval; bar 50–100 %)</th><th>Values</th><th>In disputes</th><th>Expected errors</th></tr></thead>
      <tbody>{T.sources.map((s: any) => <tr key={s.source} className="border-t border-slate-100">
        <td className="p-1">{s.source}</td><td>{ROLE[s.role] || s.role}</td>
        <td><div className="relative h-3 rounded bg-slate-100" title="scale 50 % – 100 %"><span className="absolute h-3 rounded bg-violet-200" style={{left: sc(s.ci90[0]), width: `calc(${sc(s.ci90[1])} - ${sc(s.ci90[0])})`}} />
          <span className="absolute top-[-2px] h-4 w-0.5 bg-violet-800" style={{left: sc(s.reliability)}} /></div>
          <span className="mono text-[11px]">{pct(s.reliability)} ({pct(s.ci90[0], 0)}–{pct(s.ci90[1], 0)})</span></td>
        <td>{s.items}</td><td>{s.in_disputes}</td><td>{s.expected_errors}</td></tr>)}</tbody></table>
    <p className="m-0 mt-2 text-xs text-slate-600">{T.model}. Advisory: the posterior ranks which document to correct first; the officer decides.</p>
  </Card>
}

/* ------------------------------------------------------------------ alignment strips */
export function AlignmentStrips({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const A = run.technical?.alignment
  const shiftF = run.findings.filter(f => f.rule_id === 'TS-CHAINAGE-SHIFT')
  const strips = (A?.strips || []).filter((s: any) => s.points.length >= 4)
  const [x0, x1] = useMemo(() => {const xs = strips.flatMap((s: any) => s.points.map((p: number[]) => p[0])); return xs.length ? [Math.min(...xs), Math.max(...xs)] : [0, 1]}, [strips])
  if (!strips.length) return null
  const W = 880, H = 64, pad = 8
  const ymax = Math.min(400, Math.max(60, ...strips.flatMap((s: any) => s.points.map((p: number[]) => Math.abs(p[1])))))
  const X = (m: number) => pad + (m - x0) / Math.max(1, x1 - x0) * (W - 2 * pad)
  const Y = (d: number) => H / 2 - Math.max(-ymax, Math.min(ymax, d)) / ymax * (H / 2 - 6)
  return <Card title="Alignment along the road – every document against Schedule B">
    <p className="mt-0 text-sm text-slate-700">Each document's structures are aligned to Schedule B in order along the road (Needleman–Wunsch on the type sequence), so a structure is matched even when its chainage is far off. Dots: the chainage difference of each matched structure (± {Math.round(ymax)} m shown); lines: constant-offset stretches found by optimal change-point segmentation. A red stretch is a systematic shift – one cause, one observation.</p>
    <div className="space-y-2">{strips.map((s: any) => <div key={s.document + (s.sheet || '')}>
      <div className="flex items-baseline justify-between text-xs"><span className="font-semibold">{ROLE[s.role] || s.role}: {s.document}{s.sheet ? ` › ${s.sheet}` : ''}</span><span className="text-slate-600">{s.matched} of {s.n_records} aligned</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded border border-slate-200 bg-white" role="img" aria-label={`Chainage differences for ${s.document}`}>
        <line x1={pad} x2={W - pad} y1={H / 2} y2={H / 2} stroke="#cbd5e1" />
        {s.segments.map((g: number[], i: number) => <line key={i} x1={X(g[0])} x2={Math.max(X(g[1]), X(g[0]) + 2)} y1={Y(g[2])} y2={Y(g[2])} stroke={Math.abs(g[2]) > 10 ? '#c2410c' : '#0369a1'} strokeWidth={Math.abs(g[2]) > 10 ? 4 : 2} opacity={0.8} />)}
        {s.points.map((p: number[], i: number) => <circle key={i} cx={X(p[0])} cy={Y(p[1])} r={2.2} fill={Math.abs(p[1]) <= 5 ? '#059669' : '#ea580c'}><title>{chs(p[0])}: {p[1] > 0 ? '+' : ''}{p[1]} m</title></circle>)}
      </svg></div>)}</div>
    <div className="mt-2 flex justify-between text-[11px] text-slate-500"><span>Km {chs(x0)}</span><span>Km {chs(x1)}</span></div>
    {shiftF.length ? <div className="mt-2">{shiftF.map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} className="mb-1 block w-full cursor-pointer rounded border border-slate-200 bg-white px-2 py-1 text-left text-xs hover:border-sky-500"><Sev s={f.severity} /> {f.title}</button>)}</div>
      : <p className="m-0 mt-2 text-xs text-emerald-800">No systematic chainage shift in any document.</p>}
  </Card>
}

/* ------------------------------------------------------------------ residual risk */
export function Assurance({run}: {run: Run}) {
  const R = run.technical?.risk
  const cr = R?.capture_recapture
  const sp = R?.sampling
  const [marks, setMarks] = useState<boolean[]>([])
  if (!R) return <Card><p className="m-0 text-sm">No structure register in this run.</p></Card>
  const errs = marks.filter(m => !m).length
  const llr = errs * (sp?.step_err || 0) + (marks.length - errs) * (sp?.step_ok || 0)
  const state = !sp ? '' : llr <= sp.accept_at ? 'accept' : llr >= sp.reject_at ? 'reject' : 'continue'
  const next = sp?.sample?.[marks.length]
  const pos = sp ? (llr - sp.accept_at) / (sp.reject_at - sp.accept_at) : 0
  return <div className="grid gap-5 lg:grid-cols-2">
    <Card title="Structures that may not have been read at all">
      {cr ? <>
        <p className="mt-0 text-sm text-slate-700">Schedule B's lists and the plan &amp; profile labels are two independent reads of the project. From how much they overlap, capture–recapture estimates how many structures neither read found.</p>
        <div className="grid grid-cols-3 gap-3 text-center">
          <div className="rounded-lg border border-slate-200 p-3"><div className="text-3xl font-black">{cr.seen}</div><div className="text-xs text-slate-600">structures read</div></div>
          <div className="rounded-lg border border-slate-200 p-3"><div className="text-3xl font-black">{cr.n_hat}</div><div className="text-xs text-slate-600">estimated in the project</div></div>
          <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-3"><div className="text-3xl font-black text-emerald-900">≤ {cr.unseen_ci95_upper}</div><div className="text-xs text-emerald-900">unread (95 % bound)</div></div></div>
        <details className="mt-3 text-sm"><summary className="cursor-pointer font-semibold">By structure type</summary>
          <table className="mt-2 w-full text-xs"><thead><tr className="text-left text-slate-600"><th className="p-1">Type</th><th>Schedule B</th><th>Plan &amp; profile</th><th>Both</th><th>N̂</th></tr></thead>
            <tbody>{cr.strata.map((s: any) => <tr key={s.stype} className="border-t border-slate-100"><td className="p-1">{s.label}</td><td>{s.n_a}</td><td>{s.n_b}</td><td>{s.m}</td><td>{s.n_hat}</td></tr>)}</tbody></table></details>
        <p className="m-0 mt-2 mono text-[11px] text-slate-600">N̂ = (n_A+1)(n_B+1)/(m+1) − 1 per type (Chapman); bound from Clopper–Pearson capture rates ≥ {Object.values(cr.capture_rate_lower || {}).map((x: any) => pct(x)).join(', ')}.</p>
        <p className="m-0 mt-1 text-xs text-slate-600">{cr.assumption}</p></>
        : <p className="text-sm text-slate-600">Needs structure lists from both Schedule B and the plan &amp; profile.</p>}
    </Card>
    <Card title="Spot-check the structures marked consistent">
      {sp && sp.population ? <>
        <p className="mt-0 text-sm text-slate-700">{sp.population} structures agree across all documents. Check them in this random order against the drawings; a sequential test (Wald SPRT) says when to stop. Miss rate ≤ {pct(sp.p0, 0)} accepted, ≥ {pct(sp.p1, 0)} rejected, α = β = {sp.alpha}.</p>
        <div className="relative my-3 h-4 rounded bg-gradient-to-r from-emerald-200 via-slate-100 to-rose-200" aria-label="Test statistic">
          <span className="absolute top-[-3px] h-6 w-1 rounded bg-slate-900" style={{left: `${Math.max(0, Math.min(100, pos * 100))}%`}} /></div>
        <div className="flex justify-between text-[11px] text-slate-600"><span>accept</span><span>Λ = {llr.toFixed(2)} after {marks.length} checks ({errs} wrong)</span><span>reject</span></div>
        {state === 'accept' && <p className="m-0 mt-2 rounded bg-emerald-50 p-2 text-sm font-semibold text-emerald-900">Accepted: the miss rate among consistent structures is below {pct(sp.p1, 0)} (α = β = {sp.alpha}).</p>}
        {state === 'reject' && <p className="m-0 mt-2 rounded bg-rose-50 p-2 text-sm font-semibold text-rose-900">Rejected: too many errors among structures the tool found consistent – review the register in full.</p>}
        {state === 'continue' && next && <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          <span>Next: <strong>{next.type}</strong> at <span className="mono">{next.chainage}</span></span>
          <button className="cursor-pointer rounded border border-emerald-800 bg-emerald-800 px-3 py-1 text-white" onClick={() => setMarks([...marks, true])} data-testid="sprt-ok">Matches the drawings</button>
          <button className="cursor-pointer rounded border border-rose-800 bg-white px-3 py-1 text-rose-900" onClick={() => setMarks([...marks, false])}>Error found</button></div>}
        {marks.length > 0 && <button className="mt-2 cursor-pointer border-0 bg-transparent p-0 text-xs text-sky-800 underline" onClick={() => setMarks([])}>Start again</button>}
        <p className="m-0 mt-2 text-xs text-slate-600">With no errors, the sequential test accepts after {sp.clean_checks_to_accept} checks{sp.clean_checks_to_accept >= sp.population ? ' – more than there are, so use the fixed sample' : ''}. Fixed sample for a finite register: {sp.fixed_zero_failure_n} checks with no error (hypergeometric, N = {sp.population}) show the miss rate is below {pct(sp.p1, 0)} at 95 %.</p></>
        : <p className="text-sm text-slate-600">No structures to sample.</p>}
    </Card>
    <Card title="Precision of each rule from the officer's decisions" className="lg:col-span-2">
      {R.precision?.length ? <table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th className="p-1">Rule</th><th>Confirmed / reviewed</th><th>Precision</th><th>95 % lower bound</th></tr></thead>
        <tbody>{R.precision.map((p: any) => <tr key={p.rule_id} className="border-t border-slate-100"><td className="p-1">{p.rule_id}</td><td>{p.confirmed} / {p.reviewed}</td><td>{pct(p.precision)}</td><td className="font-semibold">{pct(p.lower95)}</td></tr>)}</tbody></table>
        : <p className="m-0 text-sm text-slate-600">No decisions recorded yet. Each Accept / Not accept adds to the rule's track record; the lower bound is exact (Clopper–Pearson): k of n confirmed gives precision ≥ B(0.05; k, n−k+1), and n of n gives 0.05^(1/n).</p>}
    </Card>
  </div>
}

/* ------------------------------------------------------------------ vertical curves */
export function VerticalCurves({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const vcs = run.technical?.vertical_curves || []
  const ev: Record<number, any> = Object.fromEntries((run.meta.vertical_curve_eval || []).map((e: any) => [e.pvi_m, e]))
  const st = run.technical?.geometry_checked
  const kt = run.technical?.k_table || []
  const fsAt = (pvi: number) => run.findings.filter((f: EFinding) => f.location === `vc@${Math.round(pvi)}`)
  return <Card title={`Vertical curves (${vcs.length})`} className="lg:col-span-2">
    {vcs.length ? <div className="max-h-[420px] overflow-auto"><table className="w-full text-xs" data-testid="vcurves"><thead className="sticky top-0 bg-white"><tr className="text-left text-slate-600"><th className="p-1">PVI</th><th>Type</th><th>A (%)</th><th>Sight</th><th>K</th><th>K required</th><th>L (m)</th><th>K × A</th><th>L min</th><th></th></tr></thead>
      <tbody>{vcs.map((v: any) => {const e = ev[v.pvi_m] || {}; const fs = fsAt(v.pvi_m)
        return <tr key={v.pvi_m} className={`border-t border-slate-100 ${fs.length ? 'bg-orange-50' : ''}`}><td className="p-1 mono">{chs(v.pvi_m)}</td><td>{v.ctype}</td><td>{v.a_pct?.toFixed(2)}</td><td>{v.sight || '—'}</td>
          <td className={e.k_req && v.k < e.k_req ? 'font-bold text-orange-800' : ''}>{v.k}</td><td>{e.k_req ?? '—'} <span className="text-slate-500">{e.col?.toUpperCase()}</span></td>
          <td>{v.length_m ?? '—'}</td><td>{e.ka ?? '—'}</td><td>{e.l_min ?? '—'}</td>
          <td>{fs.map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} className="mr-1 cursor-pointer border-0 bg-transparent p-0"><Sev s={f.severity} /></button>)}</td></tr>})}</tbody></table></div>
      : <p className="text-sm text-slate-600">No vertical profile table found.</p>}
    {st && <p className="m-0 mt-2 text-xs text-slate-600">Recomputed: {st.curves_checked} horizontal curves ({st.transitions_checked} transition lengths, {st.superelevation_checked} superelevations), {st.vertical_curves_checked} vertical curves, {st.k_table_rows_checked} rows of the project's K table against IRC:SP:23{kt.length ? ` (project table: ${kt[0].source.document})` : ''}. K required is the larger of the project table and the code; code values marked VERIFY.</p>}
  </Card>
}

/* ------------------------------------------------------------------ overview summary */
export function AssuranceSummary({run, go}: {run: Run; go: () => void}) {
  const T = run.technical
  if (!T?.truth && !T?.risk) return null
  const sched = (T.truth?.items || []).filter((i: any) => i.likely_wrong?.some((w: any) => w.role === 'schedule') && i.verdict !== 'balanced').length
  const ties = (T.truth?.items || []).filter((i: any) => i.majority_tie).length
  const cr = T.risk?.capture_recapture
  return <Card title="Beyond the rules">
    <ul className="m-0 space-y-2 pl-4 text-sm">
      <li><strong>{T.truth?.disputed ?? 0}</strong> disputed values resolved by document track record{sched ? <> – in <strong>{sched}</strong> Schedule B itself is the likely error</> : ''}{ties ? <>; <strong>{ties}</strong> tie(s) majority vote could not break</> : ''}.</li>
      <li><strong>{T.alignment?.shifts?.length ?? 0}</strong> systematic chainage shift(s) found by sequence alignment.</li>
      {cr && <li>Structures possibly unread by both Schedule B and the drawings: <strong>≤ {cr.unseen_ci95_upper}</strong> (95 %).</li>}
      {T.geometry_checked && <li><strong>{T.geometry_checked.vertical_curves_checked + T.geometry_checked.curves_checked}</strong> curves recomputed from first principles.</li>}
    </ul>
    <button onClick={go} className="mt-3 cursor-pointer rounded border border-sky-800 bg-white px-3 py-1 text-sm text-sky-900">Open assurance</button>
  </Card>
}
