import {useMemo, useState} from 'react'
import type {EFinding, Run} from './engineApi'
import {Card, ch, More, Sev} from './Sentinel'

const pct = (x: number, d = 1) => `${(x * 100).toFixed(d)}%`
const sc = (x: number) => `${Math.max(0, Math.min(100, (x - 0.5) / 0.5 * 100))}%`  // reliability bars: 50–100 %
const ROLE: Record<string, string> = {schedule: 'Schedule B', report: 'DPR report', plan_profile: 'Plan & profile', gad: 'GAD', estimate: 'Estimate'}

/* ------------------------------------------------------------------ inside an observation */
export function TruthBox({t}: {t: any}) {
  const top = t.likely_wrong?.[0]
  return <section style={{margin: '16px 0', padding: '12px 16px', background: 'var(--s1)'}} data-testid="truth-box">
    <h4 className="r-h" style={{marginBottom: 10}}>{t.verdict === 'balanced' ? 'Documents evenly balanced' : <>Most likely wrong: {ROLE[top?.role] || top?.role}</>}</h4>
    {t.candidates.map((c: any) => <div key={c.display} style={{display: 'grid', gridTemplateColumns: '120px 1fr 56px', gap: 10, alignItems: 'center', marginBottom: 6}}>
      <span className="mono" style={{fontSize: 13}}>{c.display}</span>
      <span className="r-bar-h" title={c.sources.join(' · ')}><i style={{width: pct(c.posterior), background: 'var(--primary)'}} /></span>
      <span className="mono r" style={{fontSize: 12, textAlign: 'right'}}>{pct(c.posterior)}</span>
      <span className="r-cap" style={{gridColumn: '1 / -1', marginTop: -4}}>{c.roles.map((r: string) => ROLE[r] || r).join(', ')}</span></div>)}
    <More>Probability that each value is correct, from every document's track record across all structures (Dawid–Skene EM). {top ? `${top.source}: reliability ${pct(top.reliability)}.` : ''}</More>
  </section>
}

/* ------------------------------------------------------------------ document reliability */
export function Reliability({run}: {run: Run}) {
  const T = run.technical?.truth
  if (!T?.sources?.length) return null
  return <Card title="Document reliability">
    <table className="r-table" data-testid="reliability"><thead><tr><th>Document</th><th>Role</th><th style={{width: '34%'}}>Reliability</th><th className="r">Values</th><th className="r">Disputed</th></tr></thead>
      <tbody>{T.sources.map((s: any) => <tr key={s.source}>
        <td>{s.source}</td><td>{ROLE[s.role] || s.role}</td>
        <td><div style={{display: 'flex', gap: 8, alignItems: 'center'}}><span className="r-bar-h" style={{flex: 1}}>
          <i style={{left: sc(s.ci90[0]), width: `calc(${sc(s.ci90[1])} - ${sc(s.ci90[0])})`, background: '#a6c8ff'}} />
          <i style={{left: sc(s.reliability), width: 2, background: 'var(--primary)'}} /></span><span className="mono" style={{fontSize: 12, width: 48, textAlign: 'right'}}>{pct(s.reliability)}</span></div></td>
        <td className="r">{s.items}</td><td className="r">{s.in_disputes}</td></tr>)}</tbody></table>
    <More>Learnt from {T.items_total} attributes (chainage, span, clearance); {T.disputed} disputed. Bars span 50–100 % with the 90 % credible interval shaded. {T.model}.</More>
  </Card>
}

/* ------------------------------------------------------------------ alignment strips */
export function AlignmentStrips({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const A = run.technical?.alignment
  const shiftF = run.findings.filter(f => f.rule_id === 'TS-CHAINAGE-SHIFT')
  const strips = (A?.strips || []).filter((s: any) => s.points.length >= 4)
  const [x0, x1] = useMemo(() => {const xs = strips.flatMap((s: any) => s.points.map((p: number[]) => p[0])); return xs.length ? [Math.min(...xs), Math.max(...xs)] : [0, 1]}, [strips])
  if (!strips.length) return null
  const W = 880, H = 44, pad = 6
  const ymax = Math.min(400, Math.max(60, ...strips.flatMap((s: any) => s.points.map((p: number[]) => Math.abs(p[1])))))
  const X = (m: number) => pad + (m - x0) / Math.max(1, x1 - x0) * (W - 2 * pad)
  const Y = (d: number) => H / 2 - Math.max(-ymax, Math.min(ymax, d)) / ymax * (H / 2 - 5)
  return <Card title={`Chainage alignment · ${shiftF.length ? shiftF.length + ' shift' + (shiftF.length > 1 ? 's' : '') : 'no shift'}`}>
    <div style={{display: 'grid', gap: 6}}>{strips.map((s: any) => <div key={s.document + (s.sheet || '')} style={{display: 'grid', gridTemplateColumns: '220px 1fr 64px', gap: 12, alignItems: 'center'}}>
      <span style={{fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}} title={s.document + (s.sheet ? ` › ${s.sheet}` : '')}>{ROLE[s.role] || s.role}{s.sheet ? ` › ${s.sheet}` : ''}</span>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{width: '100%', height: H, background: 'var(--s1)'}} role="img" aria-label={`Chainage differences, ${s.document}`}>
        <line x1={pad} x2={W - pad} y1={H / 2} y2={H / 2} stroke="#c6c6c6" vectorEffect="non-scaling-stroke" />
        {s.segments.map((g: number[], i: number) => Math.abs(g[2]) > 10 ? <line key={i} x1={X(g[0])} x2={Math.max(X(g[1]), X(g[0]) + 2)} y1={Y(g[2])} y2={Y(g[2])} stroke="#b8470a" strokeWidth={3} vectorEffect="non-scaling-stroke" /> : null)}
        {s.points.map((p: number[], i: number) => <circle key={i} cx={X(p[0])} cy={Y(p[1])} r={1.8} fill={Math.abs(p[1]) <= 5 ? '#525252' : '#b8470a'}><title>{ch(p[0])}: {p[1] > 0 ? '+' : ''}{p[1]} m</title></circle>)}
      </svg>
      <span className="r-cap mono" style={{textAlign: 'right'}}>{s.matched}/{s.n_records}</span></div>)}</div>
    <div className="r-cap" style={{display: 'grid', gridTemplateColumns: '220px 1fr 64px', gap: 12, marginTop: 4}}><span /><span style={{display: 'flex', justifyContent: 'space-between'}}><span className="mono">{ch(x0)}</span><span className="mono">{ch(x1)}</span></span><span /></div>
    {shiftF.map(f => <button key={f.finding_id} className="r-btn ghost sm" style={{height: 'auto', whiteSpace: 'normal', textAlign: 'left', gap: 6, marginTop: 8}} onClick={() => openFinding(f.finding_id)}><Sev s={f.severity} /><span style={{color: 'var(--ink)'}}>{f.title}</span></button>)}
    <More>Each document's structures are aligned to Schedule B in road order (Needleman–Wunsch on the type sequence), so a structure is matched even when its chainage is far off. Dots: chainage difference of each match (± {Math.round(ymax)} m). Orange line: a stretch with one constant offset (optimal change-point segmentation) – reported once, compared at the corrected chainage.</More>
  </Card>
}

/* ------------------------------------------------------------------ assurance */
export function Assurance({run}: {run: Run}) {
  const R = run.technical?.risk
  const cr = R?.capture_recapture
  const sp = R?.sampling
  const [marks, setMarks] = useState<boolean[]>([])
  if (!R) return <Card><p className="r-cap">No structure register in this review.</p></Card>
  const errs = marks.filter(m => !m).length
  const llr = errs * (sp?.step_err || 0) + (marks.length - errs) * (sp?.step_ok || 0)
  const state = !sp ? '' : llr <= sp.accept_at ? 'accept' : llr >= sp.reject_at ? 'reject' : 'continue'
  const next = sp?.sample?.[marks.length]
  const pos = sp ? (llr - sp.accept_at) / (sp.reject_at - sp.accept_at) : 0
  return <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(560px, 100%), 1fr))'}}>
    <Card title="Unread structures">
      {cr ? <>
        <div style={{display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 16}}>
          <div><div className="r-num">{cr.seen}</div><div className="r-cap">read</div></div>
          <div><div className="r-num">{cr.n_hat}</div><div className="r-cap">estimated in project</div></div>
          <div><div className="r-num" style={{color: '#198038'}}>≤ {cr.unseen_ci95_upper}</div><div className="r-cap">unread, 95 % bound</div></div></div>
        <More label="By type">
          <table className="r-table" style={{color: 'var(--ink)'}}><thead><tr><th>Type</th><th className="r">Schedule B</th><th className="r">Plan &amp; profile</th><th className="r">Both</th><th className="r">N̂</th></tr></thead>
            <tbody>{cr.strata.map((s: any) => <tr key={s.stype}><td>{s.label}</td><td className="r">{s.n_a}</td><td className="r">{s.n_b}</td><td className="r">{s.m}</td><td className="r">{s.n_hat}</td></tr>)}</tbody></table></More>
        <More>Capture–recapture: Schedule B lists and plan &amp; profile labels are two independent reads. N̂ = (n_A+1)(n_B+1)/(m+1) − 1 per type (Chapman); the bound uses Clopper–Pearson capture rates ≥ {Object.values(cr.capture_rate_lower || {}).map((x: any) => pct(x)).join(', ')}. {cr.assumption}</More></>
        : <p className="r-cap">Needs structure lists from Schedule B and the plan &amp; profile.</p>}
    </Card>
    <Card title="Spot-check consistent structures">
      {sp && sp.population ? <>
        <div className="r-bar-h" style={{height: 10, background: 'linear-gradient(90deg,#defbe6,#f4f4f4 50%,#ffd7d9)'}} aria-label="Sequential test position">
          <i style={{left: `calc(${Math.max(0, Math.min(100, pos * 100))}% - 1px)`, width: 3, background: 'var(--ink)', top: -3, bottom: -3}} /></div>
        <div className="r-cap" style={{display: 'flex', justifyContent: 'space-between', marginTop: 4}}><span>accept</span><span>{marks.length} checked · {errs} wrong</span><span>reject</span></div>
        {state === 'accept' && <p style={{background: '#defbe6', padding: 8, marginTop: 12}}><b>Accepted.</b> Miss rate among consistent structures below {pct(sp.p1, 0)}.</p>}
        {state === 'reject' && <p style={{background: '#ffd7d9', padding: 8, marginTop: 12}}><b>Rejected.</b> Review the register in full.</p>}
        {state === 'continue' && next && <div style={{display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginTop: 12}}>
          <span style={{flex: 1, minWidth: 160}}>{next.type} <span className="mono">{next.chainage.replace(/^Km /, '')}</span></span>
          <button className="r-btn pri sm" onClick={() => setMarks([...marks, true])} data-testid="sprt-ok">Correct</button>
          <button className="r-btn sm" onClick={() => setMarks([...marks, false])}>Error</button></div>}
        {marks.length > 0 && <button className="r-btn ghost sm" style={{marginTop: 8}} onClick={() => setMarks([])}>Restart</button>}
        <More>{sp.population} structures agree across documents. Check them in this order; a Wald sequential test (miss rate ≤ {pct(sp.p0, 0)} vs ≥ {pct(sp.p1, 0)}, α = β = {sp.alpha}) stops as soon as the evidence suffices – {sp.clean_checks_to_accept} clean checks with no error. Fixed-sample alternative: {sp.fixed_zero_failure_n} checks (hypergeometric, N = {sp.population}).</More></>
        : <p className="r-cap">No consistent structures to sample.</p>}
    </Card>
    <Card title="Rule precision" className="span-all">
      {R.precision?.length ? <table className="r-table"><thead><tr><th>Rule</th><th className="r">Accepted / reviewed</th><th className="r">Precision</th><th className="r">95 % lower bound</th></tr></thead>
        <tbody>{R.precision.map((p: any) => <tr key={p.rule_id}><td className="mono">{p.rule_id}</td><td className="r">{p.confirmed} / {p.reviewed}</td><td className="r">{pct(p.precision)}</td><td className="r"><b>{pct(p.lower95)}</b></td></tr>)}</tbody></table>
        : <p className="r-cap">Appears once observations have decisions.</p>}
      <More>Exact one-sided Clopper–Pearson bound: k of n accepted gives precision ≥ B(0.05; k, n−k+1); n of n gives 0.05^(1/n).</More>
    </Card>
  </div>
}

/* ------------------------------------------------------------------ vertical curves */
export function VerticalCurves({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const vcs = run.technical?.vertical_curves || []
  const ev: Record<number, any> = Object.fromEntries((run.meta.vertical_curve_eval || []).map((e: any) => [e.pvi_m, e]))
  const st = run.technical?.geometry_checked
  const fsAt = (pvi: number) => run.findings.filter((f: EFinding) => f.location === `vc@${Math.round(pvi)}`)
  return <Card title={`Vertical curves · ${vcs.length}`} className="span-all">
    {vcs.length ? <div className="r-scroll" style={{maxHeight: 420}}><table className="r-table" data-testid="vcurves"><thead><tr><th>PVI</th><th>Type</th><th className="r">A %</th><th>Sight</th><th className="r">K</th><th className="r">K req.</th><th className="r">L</th><th className="r">K × A</th><th className="r">L min</th><th></th></tr></thead>
      <tbody>{vcs.map((v: any) => {const e = ev[v.pvi_m] || {}; const fs = fsAt(v.pvi_m)
        return <tr key={v.pvi_m} className={fs.length ? 'hit' : ''}><td className="mono">{ch(v.pvi_m)}</td><td>{v.ctype}</td><td className="r">{v.a_pct?.toFixed(2)}</td><td>{v.sight || '—'}</td>
          <td className="r" style={e.k_req && v.k < e.k_req ? {color: '#8a3800', fontWeight: 600} : undefined}>{v.k}</td><td className="r">{e.k_req ?? '—'}</td>
          <td className="r">{v.length_m ?? '—'}</td><td className="r">{e.ka ?? '—'}</td><td className="r">{e.l_min ?? '—'}</td>
          <td>{fs.map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} style={{border: 0, background: 'none', padding: 0, cursor: 'pointer', marginRight: 4}}><Sev s={f.severity} /></button>)}</td></tr>})}</tbody></table></div>
      : <p className="r-cap">No vertical profile table found.</p>}
    {st && <More>Recomputed {st.curves_checked} horizontal curves ({st.transitions_checked} transitions, {st.superelevation_checked} superelevations), {st.vertical_curves_checked} vertical curves and {st.k_table_rows_checked} rows of the project's K table. K required is the larger of the project table and IRC:SP:23 for the sight distance claimed (sag: headlight); L = K × A; minimum length per IRC:SP:23. Code values marked VERIFY.</More>}
  </Card>
}

/* ------------------------------------------------------------------ overview summary */
export function AssuranceSummary({run, go}: {run: Run; go: () => void}) {
  const T = run.technical
  if (!T?.truth && !T?.risk) return null
  const sched = (T.truth?.items || []).filter((i: any) => i.likely_wrong?.some((w: any) => w.role === 'schedule') && i.verdict !== 'balanced').length
  const cr = T.risk?.capture_recapture
  const g = T.geometry_checked
  return <Card title="Assurance" action={<button className="r-btn ghost sm" onClick={go}>Open</button>}>
    <table className="r-table"><tbody>
      <tr><td>Disputed values resolved</td><td className="r">{T.truth?.disputed ?? 0}{sched ? ` · ${sched} Schedule B` : ''}</td></tr>
      <tr><td>Chainage shifts</td><td className="r">{T.alignment?.shifts?.length ?? 0}</td></tr>
      {cr && <tr><td>Unread structures (95 %)</td><td className="r">≤ {cr.unseen_ci95_upper}</td></tr>}
      {g && <tr><td>Curves recomputed</td><td className="r">{g.vertical_curves_checked + g.curves_checked}</td></tr>}
    </tbody></table>
  </Card>
}
