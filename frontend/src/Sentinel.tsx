import {useCallback, useEffect, useMemo, useRef, useState, type ReactNode} from 'react'
import {CAG, crore, E, inr, SEV, srcLabel, upload, type Decision, type EFinding, type Pack, type RegCell, type Run, type Src} from './engineApi'
import './engine.css'
import {AlignmentStrips, Assurance, AssuranceSummary, Reliability, TruthBox, VerticalCurves} from './Inference'

const TABS = [['dashboard', 'Overview'], ['findings', 'Observations'], ['register', 'Structure register'], ['geometry', 'Geometry & TCS'],
  ['assurance', 'Assurance'], ['benchmark', 'Accuracy'], ['integrity', 'Tamper check']] as const
type Tab = typeof TABS[number][0]
type OnDecision = (d: Decision, fid: string, h: {confirmed: number; reviewed: number}) => void
export const ch = (m?: number | null) => m == null ? '—' : `${Math.floor(m / 1000)}+${String(Math.round(m % 1000)).padStart(3, '0')}`

/* ------------------------------------------------------------------ primitives */
export function Sev({s}: {s: string}) {
  const v = SEV[s] || SEV.ADVISORY
  return <span className="r-tag" style={{color: v.color, background: v.bg}}><span aria-hidden>{v.icon}</span>{v.label}</span>
}
export function Badge({children}: {children: ReactNode; tone?: string}) {return <span className="r-tag neutral">{children}</span>}
export function Card({title, children, action, className = '', id}: {title?: ReactNode; children: ReactNode; action?: ReactNode; className?: string; id?: string}) {
  return <section className={`r-card ${className}`} id={id}>{title && <header><h3 className="r-h">{title}</h3>{action}</header>}{children}</section>
}
export function More({children, label = 'Method'}: {children: ReactNode; label?: string}) {
  return <details className="r-more"><summary>{label}</summary><div>{children}</div></details>
}

/* ------------------------------------------------------------------ shell */
export function Sentinel() {
  const [packs, setPacks] = useState<Pack[]>([])
  const [llmAvail, setLlmAvail] = useState(false)
  const [run, setRun] = useState<Run>()
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('dashboard')
  const [open, setOpen] = useState<string>()
  const [how, setHow] = useState(false)
  useEffect(() => {E.packs().then(p => {setPacks(p.packs); setLlmAvail(p.llm_mode_available)}).catch(e => setError(e.message))}, [])

  async function start(fn: () => Promise<Run>) {
    setBusy(true); setError(''); setProgress(8)
    const timer = setInterval(() => setProgress(p => Math.min(p + (92 - p) * 0.18, 92)), 150)
    try {const r = await fn(); setRun(r); setTab('dashboard'); setOpen(r.findings[0]?.finding_id); window.scrollTo(0, 0)}
    catch (e) {setError((e as Error).message)}
    finally {clearInterval(timer); setProgress(100); setTimeout(() => setProgress(0), 300); setBusy(false)}
  }
  const onDecision: OnDecision = (d, _fid, hist) => setRun(r => r && ({...r, decisions: [...r.decisions, d],
    findings: r.findings.map(f => f.rule_id === d.rule_id ? {...f, data: {...f.data, rule_history: {...f.data.rule_history, ...hist}}} : f)}))
  const openFinding = useCallback((id: string) => {setOpen(id); setTab('findings'); window.scrollTo(0, 0)}, [])
  const tabIdx = TABS.findIndex(t => t[0] === tab)
  const counts: Partial<Record<Tab, number>> = run ? {findings: run.findings.length, register: run.technical?.register?.summary?.structures} : {}

  return <div className="eng" style={{minHeight: '100vh'}}>
    <div className="r-top">
      <div className="r-strip" aria-hidden />
      <div className="r-bar">
        <a href="#/engine" className="r-brand" onClick={e => {e.preventDefault(); setRun(undefined)}}><b>RAKSHAK</b><span className="deva" style={{fontSize: 15}}>रक्षक</span><small>DPR technical review</small></a>
        <span style={{flex: 1}} />
        <button className="r-btn ghost" onClick={() => setHow(true)}>How it works</button>
      </div>
      <div className="r-progress" aria-hidden><i style={{width: `${progress}%`, opacity: progress ? 1 : 0}} /></div>
    </div>
    <main className="r-main">
      {error && <p role="alert" className="r-card" style={{borderLeft: '3px solid #a2191f', marginBottom: 16}}>{error}</p>}
      {!run ? <Landing packs={packs} busy={busy} start={start} llmAvail={llmAvail} /> : <div className="r-fade">
        <RunHeader run={run} newReview={() => setRun(undefined)} />
        <div role="tablist" aria-label="Review views" className="r-tabs" onKeyDown={e => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {const n = TABS[(tabIdx + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length][0]; setTab(n); (document.getElementById('tab-' + n) as HTMLElement)?.focus()}}}>
          {TABS.map(([k, label]) => <button key={k} id={'tab-' + k} role="tab" aria-selected={tab === k} tabIndex={tab === k ? 0 : -1} className="r-tab" onClick={() => setTab(k)}>
            {label}{counts[k] != null && <span className="n">{counts[k]}</span>}</button>)}
        </div>
        <div className="r-fade" key={tab}>
          {tab === 'dashboard' && <Dashboard run={run} openFinding={openFinding} rerun={setRun} go={setTab} />}
          {tab === 'findings' && <Findings run={run} open={open} setOpen={setOpen} onDecision={onDecision} />}
          {tab === 'register' && <Register run={run} openFinding={openFinding} />}
          {tab === 'geometry' && <Geometry run={run} openFinding={openFinding} />}
          {tab === 'assurance' && <Assurance run={run} />}
          {tab === 'integrity' && <Integrity run={run} />}
          {tab === 'benchmark' && <Benchmark />}
        </div>
      </div>}
    </main>
    <footer className="r-foot">RAKSHAK · NHAI Hackathon 8.0 · Assists the reviewing officer; every observation is for the officer's decision.</footer>
    {how && <HowItWorks close={() => setHow(false)} />}
  </div>
}

/* ------------------------------------------------------------------ landing */
function Landing({packs, busy, start, llmAvail}: {packs: Pack[]; busy: boolean; start: (fn: () => Promise<Run>) => void; llmAvail: boolean}) {
  const [useLlm, setUseLlm] = useState(false)
  const [financial, setFinancial] = useState(false)
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const mods = financial ? ['technical', 'core', 'financial'] : undefined
  const files = (fl: FileList | null) => fl && fl.length && start(() => upload([...fl], financial))
  const label = (p: Pack) => p.key === 'supplied' ? 'Supplied DPR (NH-753B)' : p.key === 'moderate' ? 'Sample DPR' : `Sample DPR – ${p.key}`
  return <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(420px, 100%), 1fr))', alignItems: 'stretch'}}>
    <section className="r-card" style={{padding: 'clamp(20px, 4vw, 32px)'}}>
      <h1 className="r-title" style={{fontSize: 'clamp(28px, 4vw, 36px)'}}>DPR technical review</h1>
      <p style={{marginTop: 8, color: 'var(--muted)', fontSize: 16, maxWidth: 620}}>Schedule B, reports, plan &amp; profile, GADs and estimate – checked against each other and against IRC / MoRTH, with every observation traced to its page.</p>
      <div style={{display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 28}}>
        <button className="r-btn pri lg" disabled={busy || !packs.length} onClick={() => start(() => E.run('moderate', useLlm, mods))} data-testid="load-sample">{busy ? 'Reviewing…' : 'Review sample DPR'}</button>
        {packs.filter(p => p.key !== 'moderate').sort((a, b) => (a.key === 'supplied' ? -1 : 0) - (b.key === 'supplied' ? -1 : 0)).map(p =>
          <button key={p.key} className="r-btn lg" disabled={busy} onClick={() => start(() => E.run(p.key, useLlm, mods))}>{label(p)}</button>)}
      </div>
      <details className="r-more" style={{marginTop: 20}}><summary>Options</summary><div style={{display: 'grid', gap: 8, color: 'var(--ink)', fontSize: 13}}>
        <label className="r-check"><input type="checkbox" checked={useLlm} disabled={!llmAvail} onChange={e => setUseLlm(e.target.checked)} />AI assist for unreadable rows and the covering memo {llmAvail ? '' : '(no local model configured)'}</label>
        <label className="r-check"><input type="checkbox" checked={financial} onChange={e => setFinancial(e.target.checked)} data-testid="financial" />Post-sanction financial screening</label>
      </div></details>
    </section>
    <section className="r-card" style={{padding: 0, display: 'flex', minHeight: 200}}>
      <div role="button" tabIndex={0} aria-label="Upload DPR files" onClick={() => input.current?.click()} onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
        onDragOver={e => {e.preventDefault(); setDrag(true)}} onDragLeave={() => setDrag(false)} onDrop={e => {e.preventDefault(); setDrag(false); files(e.dataTransfer.files)}}
        style={{flex: 1, display: 'grid', placeItems: 'center', textAlign: 'center', padding: 32, cursor: 'pointer', border: `1px dashed ${drag ? 'var(--primary)' : 'var(--line2)'}`, margin: 16, background: drag ? '#eef2fa' : 'var(--s1)'}}>
        <div><p className="r-h">Upload a DPR</p><p className="r-cap" style={{marginTop: 6}}>Drop PDF, XLSX or CSV files, or click to choose · processed on this machine</p></div>
      </div>
      <input ref={input} type="file" multiple accept=".pdf,.xlsx,.xlsm,.csv" hidden onChange={e => files(e.target.files)} />
    </section>
  </div>
}

function RunHeader({run, newReview}: {run: Run; newReview: () => void}) {
  const sample = run.project.provenance !== 'REAL'
  const name = run.project.name.replace(/^Synthetic Corridor/i, 'Sample corridor').replace(/\s*\(restricted\)/i, '')
  return <div style={{display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, marginBottom: 16}}>
    <div style={{minWidth: 0}}>
      <h2 className="r-title">{name}</h2>
      <p className="r-cap" style={{marginTop: 4}}>{sample ? 'Sample · ' : 'Processed locally · '}{run.documents.length} documents · {run.technical?.structures ?? 0} structure mentions · {(run.timings.total_ms / 1000).toFixed(1)} s</p>
    </div>
    <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
      <a className="r-btn pri" href={`/api/engine/runs/${run.run_id}/export.xlsx`} data-testid="export-xlsx">Observation sheet (Excel)</a>
      <span className="r-seg">{(['pdf', 'json', 'csv'] as const).map(f => <a key={f} className="r-btn" href={`/api/engine/runs/${run.run_id}/export.${f}`}>{f.toUpperCase()}</a>)}</span>
      <button className="r-btn ghost" onClick={newReview}>New review</button>
    </div>
  </div>
}

/* ------------------------------------------------------------------ overview */
function Dashboard({run, openFinding, rerun, go}: {run: Run; openFinding: (id: string) => void; rerun: (r: Run) => void; go: (t: Tab) => void}) {
  const fin = (run.modules || []).includes('financial')
  const reg = run.technical?.register
  const comp = run.meta.completeness
  const top = run.findings.slice(0, 6)
  const T = run.technical || {}
  const roles: Record<string, number> = {}
  Object.values(T.roles || {}).forEach((r: any) => {roles[r] = (roles[r] || 0) + 1})
  const L: Record<string, string> = {schedule: 'Schedule B', schedule_d: 'Schedule D', report: 'DPR report', plan_profile: 'Plan & profile', gad: 'GADs', estimate: 'Estimate / BOQ', tcs: 'TCS schedule', alignment: 'Alignment report', other: 'Other'}
  return <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(380px, 100%), 1fr))'}}>
    <div className="span-all" style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 16}}>
      {['CRITICAL', 'MAJOR', 'MINOR', 'ADVISORY'].map(k => <button key={k} className="r-tile" style={{borderLeftColor: SEV[k].color, textAlign: 'left', cursor: 'pointer'}} onClick={() => go('findings')}>
        <div className="r-num">{run.by_severity[k] || 0}</div><div className="r-cap">{SEV[k].label}</div></button>)}
      {reg && <button className="r-tile" style={{borderLeftColor: '#198038', textAlign: 'left', cursor: 'pointer'}} onClick={() => go('register')}>
        <div className="r-num">{reg.summary.consistent}<span style={{fontSize: 16, color: 'var(--muted)'}}> / {reg.summary.structures}</span></div><div className="r-cap">Structures consistent</div></button>}
    </div>
    <Card title="Highest-priority observations" className="span-2" action={<button className="r-btn ghost sm" onClick={() => go('findings')}>All {run.findings.length}</button>}>
      <ul style={{listStyle: 'none', margin: 0, padding: 0}}>{top.map(f => <li key={f.finding_id}>
        <button className="r-row" style={{gridTemplateColumns: '84px 1fr', borderLeft: 0}} onClick={() => openFinding(f.finding_id)}><Sev s={f.severity} /><span className="t">{f.title}</span></button></li>)}
        {!top.length && <li className="r-cap">No observations.</li>}</ul>
    </Card>
    <Card title="Documents read">
      <table className="r-table" data-testid="coverage"><tbody>
        {Object.entries(roles).sort().map(([r, n]) => <tr key={r}><td>{L[r] || r}</td><td className="r">{n}</td></tr>)}
        <tr><td>Structure mentions</td><td className="r">{T.structures ?? 0}</td></tr>
        <tr><td>Horizontal / vertical curves</td><td className="r">{T.curves?.length ?? 0} / {T.vertical_curves?.length ?? 0}</td></tr>
        <tr><td>Gradients · TCS stretches</td><td className="r">{T.gradients?.length ?? 0} · {T.tcs_segments?.length ?? 0}</td></tr>
        <tr><td>Estimate lines</td><td className="r">{run.project.boq_lines}</td></tr>
      </tbody></table>
    </Card>
    <AssuranceSummary run={run} go={() => go('assurance')} />
    <Card title={`DPR completeness${comp?.score != null ? ' · ' + Math.round(comp.score * 100) + '%' : ''}`}>
      {comp?.sections ? <table className="r-table"><tbody>{Object.entries<any>(comp.sections).map(([k, s]) => <tr key={k}>
        <td style={{width: 20, color: s.present ? '#198038' : '#a2191f'}} aria-label={s.present ? 'present' : 'missing'}>{s.present ? '✓' : '✗'}</td><td>{s.title}</td><td className="r r-cap">{s.present ? `p.${s.page}` : 'not found'}</td></tr>)}</tbody></table>
        : <p className="r-cap">{comp?.note || 'No DPR text.'}</p>}
    </Card>
    <Card title="AI assist">
      <table className="r-table"><tbody>
        <tr><td>Status</td><td className="r">{run.ai?.status || 'off'}</td></tr>
        <tr><td>Rows read by AI</td><td className="r">{run.ai?.row_recovery?.accepted ?? 0} accepted · {run.ai?.row_recovery?.rejected ?? 0} rejected</td></tr>
        <tr><td>Facts grounded</td><td className="r">{run.grounding.accepted} / {run.grounding.candidates}</td></tr>
        <tr><td>Memo drafted by</td><td className="r">{run.memo?.by || '—'}</td></tr></tbody></table>
      <More>AI output is used only when every value it returns is printed in the cited row. Restricted data goes only to a model on this machine.</More>
    </Card>
    {fin && <Card title="Financial screening">
      <div className="r-num">{crore(run.exposure_inr)}</div><p className="r-cap">{inr(run.exposure_inr)} exposure, maximum per line item</p>
      <Esc meta={run.meta} />
      {Object.entries(run.by_cag_mode).length > 0 && <table className="r-table" style={{marginTop: 8}}><tbody>{Object.entries(run.by_cag_mode).sort((a, b) => b[1] - a[1]).map(([k, n]) =>
        <tr key={k}><td>{CAG[k] || k}</td><td className="r">{n}</td></tr>)}</tbody></table>}
    </Card>}
    {run.meta.quantity?.implied_length_km != null && <Card title="Quantity check">
      <p>BOQ pavement quantities imply <b>{run.meta.quantity.implied_length_km} km</b>; stated <b>{Number(run.meta.quantity.stated_length_km).toFixed(3)} km</b>.</p>
      <More>Non-negative least squares over the pavement layers; ‖Ax − b‖ = {Math.round(run.meta.quantity.residual_norm).toLocaleString('en-IN')}.</More>
    </Card>}
    <MemoCard run={run} />
    <CustomRule run={run} rerun={rerun} />
  </div>
}

function MemoCard({run}: {run: Run}) {
  const [copied, setCopied] = useState(false)
  if (!run.memo?.text) return null
  return <Card title="Covering memo (draft)" className="span-all" action={<button className="r-btn sm" onClick={() => navigator.clipboard?.writeText(run.memo.text).then(() => setCopied(true)).catch(() => {})}>{copied ? 'Copied' : 'Copy'}</button>}>
    <details className="r-more" style={{marginTop: 0}}><summary>Show memo</summary>
      <pre className="mono" style={{whiteSpace: 'pre-wrap', margin: 0, maxHeight: 360, overflow: 'auto', fontSize: 12, color: 'var(--ink)'}} data-testid="memo">{run.memo.text}</pre></details>
  </Card>
}

function Esc({meta}: {meta: Record<string, any>}) {
  const e = meta.escalation
  if (!e || typeof e === 'string') return null
  return <p style={{marginTop: 8}}>Cost per km ₹{e.sanctioned_cr_per_km} → ₹{e.current_cr_per_km} Cr/km (<b style={{color: e.escalation > 0.25 ? '#8a3800' : undefined}}>{(e.escalation * 100).toFixed(1)}%</b>)</p>
}

function CustomRule({run, rerun}: {run: Run; rerun: (r: Run) => void}) {
  const [text, setText] = useState('carriageway width must be at least 10 m')
  const [parsed, setParsed] = useState<any>()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  return <Card title="Add a rule" className="span-all">
    <form style={{display: 'flex', gap: 8, flexWrap: 'wrap'}} onSubmit={async e => {e.preventDefault(); setErr(''); setParsed(undefined); try {setParsed((await E.parseRule(text)).rule)} catch (x) {setErr((x as Error).message)}}}>
      <label className="sr-only" htmlFor="rule">Rule in plain English</label>
      <input id="rule" className="r-input" style={{flex: 1, minWidth: 260}} value={text} maxLength={200} onChange={e => setText(e.target.value)} />
      <button className="r-btn">Check rule</button></form>
    {err && <p role="alert" style={{color: '#a2191f', marginTop: 8}}>{err}</p>}
    {parsed && <div style={{display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', marginTop: 12}}>
      <code className="mono" style={{fontSize: 12}}>{parsed.attribute} {parsed.operator} {parsed.threshold}{parsed.threshold_high != null ? `–${parsed.threshold_high}` : ''} {parsed.unit}</code>
      <button className="r-btn pri sm" disabled={busy} onClick={async () => {setBusy(true); try {rerun(await E.applyRule(run.run_id, text))} catch (x) {setErr((x as Error).message)} finally {setBusy(false)}}}>Run</button></div>}
  </Card>
}

/* ------------------------------------------------------------------ observations: master–detail */
function Findings({run, open, setOpen, onDecision}: {run: Run; open?: string; setOpen: (id?: string) => void; onDecision: OnDecision}) {
  const [filter, setFilter] = useState('ALL')
  const [q, setQ] = useState('')
  const search = useRef<HTMLInputElement>(null)
  const latest = useMemo(() => Object.fromEntries(run.decisions.map(d => [d.finding_id, d])), [run.decisions])
  const list = useMemo(() => {const s = q.trim().toLowerCase()
    return run.findings.filter(f => (filter === 'ALL' || f.severity === filter) && (!s || (f.title + ' ' + f.rule_id + ' ' + f.location).toLowerCase().includes(s)))}, [run.findings, filter, q])
  const cur = list.find(f => f.finding_id === open) || list[0]
  const idx = cur ? list.indexOf(cur) : -1
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName)
      if (e.key === '/' && !typing) {e.preventDefault(); search.current?.focus(); return}
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if ((e.key === 'j' || e.key === 'k') && list.length) {const n = list[Math.max(0, Math.min(list.length - 1, idx + (e.key === 'j' ? 1 : -1)))]; setOpen(n.finding_id)
        document.getElementById('f-' + n.finding_id)?.scrollIntoView({block: 'nearest'})}
    }
    addEventListener('keydown', k); return () => removeEventListener('keydown', k)
  }, [list, idx])
  useEffect(() => {if (cur) document.getElementById('f-' + cur.finding_id)?.scrollIntoView({block: 'nearest'})}, [])
  const n = (s: string) => s === 'ALL' ? run.findings.length : run.findings.filter(f => f.severity === s).length
  return <div>
    <div style={{display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginBottom: 12}}>
      {['ALL', 'CRITICAL', 'MAJOR', 'MINOR', 'ADVISORY'].map(s => <button key={s} className="r-chip" aria-pressed={filter === s} onClick={() => setFilter(s)}>{s === 'ALL' ? 'All' : SEV[s].label} <span style={{opacity: .7}}>{n(s)}</span></button>)}
      <input ref={search} className="r-input" style={{marginLeft: 'auto', width: 260, height: 32}} placeholder="Search  /" value={q} onChange={e => setQ(e.target.value)} aria-label="Search observations" />
    </div>
    <div className="r-md">
      <nav className="r-list" aria-label="Observations">
        {list.map(f => {const d = latest[f.finding_id]
          return <button key={f.finding_id} id={'f-' + f.finding_id} className="r-row" aria-current={cur?.finding_id === f.finding_id} onClick={() => setOpen(f.finding_id)} data-testid="finding-card">
            <span><Sev s={f.severity} /></span>
            <span><span className="t" style={{display: 'block'}}>{f.title}</span><span className="m" style={{display: 'block'}}>{f.rule_id}{d ? ` · ${d.decision === 'confirm' ? 'Accepted' : d.decision === 'dismiss' ? 'Not accepted' : 'Referred'}` : ''}</span></span>
          </button>})}
        {!list.length && <p className="r-cap" style={{padding: 16}}>Nothing matches.</p>}
      </nav>
      {cur ? <FindingDetail key={cur.finding_id} f={cur} run={run} decision={latest[cur.finding_id]} onDecision={onDecision} pos={`${idx + 1} of ${list.length}`} />
        : <div className="r-detail r-cap">No observation selected.</div>}
    </div>
  </div>
}

function FindingDetail({f, run, decision, onDecision, pos}: {f: EFinding; run: Run; decision?: Decision; onDecision: OnDecision; pos: string}) {
  const h = f.data.rule_history || {confirmed: 0, reviewed: 0}
  return <article className="r-detail r-fade" aria-label="Observation">
    <div style={{display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap'}}><Sev s={f.severity} /><span className="r-cap mono">{f.rule_id}</span>
      <span className="r-cap" style={{marginLeft: 'auto'}}>{pos} · <span className="r-kbd">J</span> <span className="r-kbd">K</span></span></div>
    <h3 style={{fontSize: 20, fontWeight: 400, margin: '10px 0 6px', lineHeight: 1.3}}>{f.title}</h3>
    <p style={{color: 'var(--ink)'}}>{f.explanation}</p>
    <div className="r-formula mono" aria-label="Formula with values">{f.formula}</div>
    {f.data.requirement && <dl className="r-dl">
      <dt>Value found</dt><dd>{f.data.value_found}</dd>
      <dt>Requirement</dt><dd>{f.data.requirement}</dd>
      <dt>Relied on</dt><dd>{f.data.code_ref}</dd>
      <dt>Action</dt><dd>{f.data.action}</dd></dl>}
    {f.data.truth && <TruthBox t={f.data.truth} />}
    <h4 className="r-h" style={{margin: '20px 0 8px'}}>Evidence</h4>
    <div className="r-grid" style={{gridTemplateColumns: f.evidence.length > 1 ? 'repeat(auto-fit, minmax(280px, 1fr))' : '1fr'}}>{f.evidence.map((e, i) => <Evidence key={i} s={e} run={run} />)}</div>
    <Review f={f} run={run} decision={decision} onDecision={onDecision} />
    <p className="r-cap" style={{marginTop: 12}}>Confidence {(f.confidence * 100).toFixed(0)}%{h.reviewed ? ` · rule accepted ${h.confirmed} of ${h.reviewed} times` : ''}{f.cag_failure_mode ? ` · ${CAG[f.cag_failure_mode] || f.cag_failure_mode}` : ''}</p>
  </article>
}

export function Evidence({s, run}: {s: Src; run: Run}) {
  const [rows, setRows] = useState<{row: number; text: string; cited: boolean}[]>()
  const doc = run.documents.find(d => d.name === s.document)
  useEffect(() => {if (doc && s.sheet && s.row) E.rows(run.run_id, s).then(r => setRows(r.rows)).catch(() => setRows([]))}, [s.document, s.sheet, s.row])
  return <figure style={{margin: 0, border: '1px solid var(--line)', padding: 12, minWidth: 0}}>
    <figcaption className="r-cap" style={{marginBottom: 8, color: 'var(--ink)'}}>{srcLabel(s)}</figcaption>
    {s.quote && <blockquote className="r-quote">“{s.quote}”</blockquote>}
    {doc && s.page && doc.kind === 'dpr_pdf' && <img alt={`${s.document} page ${s.page}`} loading="lazy" decoding="async" style={{width: '100%', maxHeight: 440, objectFit: 'contain', objectPosition: 'top', border: '1px solid var(--line)', background: '#fff'}}
      src={`/api/engine/runs/${run.run_id}/source?` + new URLSearchParams({document: s.document, page: String(s.page), hl: (s.quote || '').slice(0, 240)})} />}
    {rows && <div style={{overflowX: 'auto'}}><table className="r-table mono" style={{fontSize: 11}}><tbody>{rows.map(r => <tr key={r.row} style={r.cited ? {background: '#fcf4d6', fontWeight: 600} : undefined}>
      <td className="r-cap">{r.row}</td><td style={{whiteSpace: 'nowrap'}}>{r.text.slice(0, 160)}</td></tr>)}</tbody></table></div>}
  </figure>
}

function Review({f, run, decision, onDecision}: {f: EFinding; run: Run; decision?: Decision; onDecision: OnDecision}) {
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  async function act(d: string) {
    if (reason.trim().length < 3) {setErr('A reason is required.'); return}
    setBusy(true); setErr('')
    try {const r = await E.decide(run.run_id, f.finding_id, d, reason); onDecision(r.decision, f.finding_id, r.rule_history); setReason('')}
    catch (e) {setErr((e as Error).message)} finally {setBusy(false)}
  }
  return <div style={{marginTop: 20, paddingTop: 16, borderTop: '1px solid var(--line)'}}>
    <h4 className="r-h" style={{marginBottom: 8}}>Decision</h4>
    {decision && <p style={{marginBottom: 8}}>Last decision: <b>{decision.decision}</b> – “{decision.reason}” <span className="r-cap">{decision.reviewer}, {decision.at}</span></p>}
    <label className="sr-only" htmlFor={'r-' + f.finding_id}>Reason</label>
    <textarea id={'r-' + f.finding_id} className="r-input" style={{width: '100%'}} value={reason} onChange={e => {setReason(e.target.value); setErr('')}} rows={2} maxLength={1000} placeholder="Reason" data-testid="reason" />
    {err && <p role="alert" style={{color: '#a2191f', fontSize: 12, marginTop: 4}}>{err}</p>}
    <div style={{display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap'}}>
      <button className="r-btn pri" disabled={busy} onClick={() => act('confirm')}>Accept</button>
      <button className="r-btn" disabled={busy} onClick={() => act('dismiss')} data-testid="dismiss">Not accept</button>
      <button className="r-btn ghost" disabled={busy} onClick={() => act('escalate')}>Refer to domain expert</button></div>
  </div>
}

/* ------------------------------------------------------------------ register */
const CELL: Record<string, string> = {ok: 'ok', differs: 'differs', missing: 'missing', 'n/a': 'na'}

function Register({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const reg = run.technical?.register
  const [only, setOnly] = useState(true)
  const [sel, setSel] = useState<{key: string; role: string; cell: RegCell}>()
  const [type, setType] = useState('ALL')
  useEffect(() => {const k = (e: KeyboardEvent) => e.key === 'Escape' && setSel(undefined); addEventListener('keydown', k); return () => removeEventListener('keydown', k)}, [])
  if (!reg || !reg.rows.length) return <Card><p className="r-cap">No structure lists found.</p></Card>
  const types = ['ALL', ...Array.from(new Set(reg.rows.map(r => r.type)))]
  const rows = reg.rows.filter(r => (!only || r.findings.length) && (type === 'ALL' || r.type === type))
  const fById = Object.fromEntries(run.findings.map(f => [f.finding_id, f]))
  return <div className="r-grid">
    <Card title={`${reg.summary.structures} structures · ${reg.summary.consistent} consistent · ${reg.summary.with_observations} with observations`}
      action={<div style={{display: 'flex', gap: 16, alignItems: 'center'}}>
        <label className="r-check"><input type="checkbox" checked={only} onChange={e => setOnly(e.target.checked)} data-testid="only-issues" />With observations only</label>
        <select className="r-input" style={{height: 32}} value={type} onChange={e => setType(e.target.value)} aria-label="Structure type">{types.map(t => <option key={t} value={t}>{t === 'ALL' ? 'All types' : t}</option>)}</select></div>}>
      <div className="r-scroll" style={{maxHeight: 'calc(100vh - 260px)'}}><table className="r-table" data-testid="register">
        <thead><tr><th>Structure</th><th>Chainage</th>{reg.roles.map(r => <th key={r.key}>{r.label.replace(/ \(.*\)/, '')}</th>)}<th>Observations</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.key}>
          <td style={{fontWeight: 600}}>{r.type}</td><td className="mono">{r.chainage.replace(/^Km /, '')}</td>
          {reg.roles.map(role => {const c = r.cells[role.key] || {status: 'n/a' as const}
            return <td key={role.key} className={`r-cell ${CELL[c.status]} ${sel?.key === r.key && sel.role === role.key ? 'sel' : ''}`}
              onClick={() => c.source && setSel({key: r.key, role: role.key, cell: c})} title={c.source?.quote || ''}>
              {c.status === 'missing' ? 'not found' : c.status === 'n/a' ? '—' : <><span className="mono">{c.chainage?.replace(/^Km /, '')}</span>
                {c.shift_m ? <span className="r-tag" style={{marginLeft: 4, background: '#ffd9be', color: '#8a3800'}} title="Compared at the corrected chainage">{c.shift_m > 0 ? '+' : ''}{c.shift_m} m</span> : null}
                {c.method === 'ai' && <span className="r-tag neutral" style={{marginLeft: 4}} title="Read by AI assist; values checked against the row">AI</span>}
                <br /><span style={{fontWeight: 400}}>{c.span}{c.clearance ? ` · VC ${c.clearance.toFixed(2)}` : ''}</span></>}</td>})}
          <td>{r.findings.map(id => fById[id] ? <button key={id} className="r-btn ghost sm" style={{display: 'flex', height: 'auto', padding: '2px 0', whiteSpace: 'normal', textAlign: 'left', gap: 6, justifyContent: 'flex-start'}} onClick={() => openFinding(id)}>
            <Sev s={fById[id].severity} /><span style={{color: 'var(--ink)', fontSize: 12}}>{fById[id].rule_id === 'TS-CHAINAGE-SHIFT'
              ? `On a stretch offset by ${fById[id].data.shift?.offset_m > 0 ? '+' : ''}${fById[id].data.shift?.offset_m} m` : fById[id].title.slice(0, 64)}</span></button> : null)}</td>
        </tr>)}</tbody></table></div>
      {!rows.length && <p className="r-cap" style={{marginTop: 8}}>All structures agree across the documents.</p>}
      <More label="Legend">Green: agrees · orange: different chainage, span or clearance · red: not in that document. Matching window ±60 m for culverts, up to ±150 m for large structures. Click a cell for its source.</More>
    </Card>
    <AlignmentStrips run={run} openFinding={openFinding} />
    <Reliability run={run} />
    {sel?.cell.source && <><div className="r-scrim" onClick={() => setSel(undefined)} />
      <aside className="r-drawer r-fade" aria-label="Source">
        <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12}}><h3 className="r-h">{reg.roles.find(r => r.key === sel.role)?.label}</h3>
          <button className="r-btn sm" onClick={() => setSel(undefined)} autoFocus>Close <span className="r-kbd">Esc</span></button></div>
        <Evidence s={sel.cell.source} run={run} /></aside></>}
  </div>
}

/* ------------------------------------------------------------------ geometry */
function Geometry({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const t = run.technical
  const byLoc = (rid: string, loc: string) => run.findings.filter(f => f.rule_id.startsWith(rid) && f.location === loc)
  const curves = (t?.curves || []).filter((c: any) => c.role !== 'plan_profile')
  const drawn: Record<string, any> = Object.fromEntries((t?.curves || []).filter((c: any) => c.role === 'plan_profile').map((c: any) => [c.curve_id, c]))
  const obsBtn = (fs: EFinding[]) => fs.map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} style={{border: 0, background: 'none', padding: 0, cursor: 'pointer', marginRight: 4}}><Sev s={f.severity} /></button>)
  return <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(460px, 100%), 1fr))'}}>
    <Card title={`Horizontal curves · ${curves.length}`} className="span-all">
      {curves.length ? <div className="r-scroll"><table className="r-table"><thead><tr><th>Curve</th><th>Chainage</th><th className="r">R report</th><th className="r">R drawing</th><th className="r">V</th><th className="r">R min</th><th className="r">e %</th><th className="r">e req.</th><th className="r">Ls</th><th className="r">Ls req.</th><th></th></tr></thead>
        <tbody>{curves.map((c: any) => {const v = c.design_speed_kmph; const rmin = v ? Math.ceil(v * v / (127 * 0.22) / 5) * 5 : null; const ev = (run.meta.curve_eval || {})[c.curve_id] || {}
          const fs = run.findings.filter(f => (f.rule_id.startsWith('TS-CURVE') || f.rule_id === 'TS-TRANSITION' || f.rule_id.startsWith('TS-SUPERELEV')) && f.location === c.curve_id)
          return <tr key={c.curve_id + c.source.document} className={fs.length ? 'hit' : ''}><td style={{fontWeight: 600}}>{c.curve_id}</td><td className="mono">{ch(c.chainage_m)}</td><td className="r">{c.radius_m}</td><td className="r">{drawn[c.curve_id]?.radius_m ?? '—'}</td><td className="r">{v ?? '—'}</td><td className="r">{rmin ?? '—'}</td>
            <td className="r">{c.superelevation_pct ?? '—'}</td><td className="r">{ev.e_req ?? '—'}</td><td className="r">{c.transition_m ?? '—'}</td><td className="r">{c.transition_m ? ev.ls_req ?? '—' : '—'}</td><td>{obsBtn(fs)}</td></tr>})}</tbody></table></div>
        : <p className="r-cap">No curve table found.</p>}
      <More>R min = V²/127(e + f), e = 0.07, f = 0.15. e required = V²/225R, capped at 7 % below the 400 m desirable minimum radius and 5 % above it (IRC:SP:84 cl. 2.9.3). Ls ≥ max(0.0215V³/CR, 2.7V²/R). Code values marked VERIFY in the rule pack.</More>
    </Card>
    <VerticalCurves run={run} openFinding={openFinding} />
    <Card title={`Gradients · ${t?.gradients?.length || 0}`}>
      {t?.gradients?.length ? <div className="r-scroll" style={{maxHeight: 420}}><table className="r-table"><thead><tr><th>From</th><th>To</th><th className="r">Gradient</th><th></th></tr></thead>
        <tbody>{t.gradients.map((g: any) => {const fs = byLoc('TS-GRADIENT', `${Math.trunc(g.from_m)}-${Math.trunc(g.to_m)}`)
          return <tr key={g.from_m} className={fs.length ? 'hit' : ''}><td className="mono">{ch(g.from_m)}</td><td className="mono">{ch(g.to_m)}</td><td className="r mono">{g.gradient_pct > 0 ? '+' : ''}{g.gradient_pct.toFixed(2)} %</td><td>{obsBtn(fs)}</td></tr>})}</tbody></table></div>
        : <p className="r-cap">No gradient table found.</p>}
      <More>Ruling 2.5 %, limiting 3.3 % (plain / rolling; VERIFY).</More>
    </Card>
    <Card title="Typical cross-sections">
      {t?.tcs_segments?.length ? <div className="r-scroll" style={{maxHeight: 420}}><table className="r-table"><thead><tr><th>Document</th><th>From</th><th>To</th><th>TCS</th></tr></thead>
        <tbody>{t.tcs_segments.map((s: any, i: number) => <tr key={i}><td>{s.source.document}</td><td className="mono">{ch(s.from_m)}</td><td className="mono">{ch(s.to_m)}</td><td>{s.tcs_type}</td></tr>)}</tbody></table></div>
        : <p className="r-cap">No TCS schedule found.</p>}
      <div style={{marginTop: 8}}>{run.findings.filter(f => f.rule_id === 'TS-TCS-COVERAGE').map(f => <button key={f.finding_id} className="r-btn ghost sm" style={{height: 'auto', whiteSpace: 'normal', textAlign: 'left', gap: 6}} onClick={() => openFinding(f.finding_id)}><Sev s={f.severity} /><span style={{color: 'var(--ink)'}}>{f.title}</span></button>)}</div>
    </Card>
  </div>
}

/* ------------------------------------------------------------------ tamper check */
function Integrity({run}: {run: Run}) {
  const [t, setT] = useState<any>()
  const [diff, setDiff] = useState<any>()
  const [led, setLed] = useState<any>()
  const [err, setErr] = useState('')
  useEffect(() => {E.diff(run.run_id).then(setDiff).catch(e => setErr(e.message)); E.ledger().then(setLed).catch(e => setErr(e.message))}, [run.run_id])
  return <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(460px, 100%), 1fr))'}}>
    {err && <p role="alert" className="span-all" style={{color: '#a2191f'}}>{err}</p>}
    <Card title="Tamper test" action={<button className="r-btn pri sm" onClick={async () => {try {setT(await E.tamper(run.run_id))} catch (e) {setErr((e as Error).message)}}} data-testid="tamper">Run</button>}>
      {!t ? <p className="r-cap">Changes one estimate amount by ₹1 in a copy and finds where the documents' hashes diverge.</p> : t.error ? <p>{t.error}</p> : <div style={{display: 'grid', gap: 6}}>
        <p>Edited <b>{t.edited.label}</b>: {inr(t.edited.before)} → {inr(t.edited.after)}</p>
        <p style={{background: '#defbe6', padding: 8}}>Divergence localised to: <b>{t.diverged.map((d: any) => d.label).join(', ')}</b></p>
        <More label="Hashes"><span className="mono">before {t.root_before}<br />after&nbsp; {t.root_after}<br />{t.leaves} leaves · proof path {t.proof_path_length} · proof valid before {String(t.proof_valid_before)}, after {String(t.proof_valid_after)}</span></More></div>}
    </Card>
    <Card title="Document fingerprints">
      <div className="r-scroll" style={{maxHeight: 300}}><table className="r-table"><thead><tr><th>Document</th><th className="r">Leaves</th><th>Merkle root</th></tr></thead>
        <tbody>{Object.entries(run.merkle).map(([d, m]) => <tr key={d}><td>{d}</td><td className="r">{m.leaves}</td><td className="mono">{m.root.slice(0, 16)}…</td></tr>)}</tbody></table></div>
      <More>SHA-256 over every page and estimate row. Detects and localises a change; it is not a blockchain.</More>
    </Card>
    {diff && !diff.error && <Card title={`Estimate versions · ${diff.changed.length} changed, ${diff.added.length} added, ${diff.removed.length} removed`}>
      <div className="r-scroll" style={{maxHeight: 300}}><table className="r-table"><thead><tr><th>Item</th><th>Change</th></tr></thead><tbody>
        {diff.added.map((a: any) => <tr key={'a' + a.item}><td>{a.item}</td><td>added: {a.description.slice(0, 60)} ({inr(a.amount)})</td></tr>)}
        {diff.changed.map((c: any) => <tr key={c.item}><td>{c.item}</td><td>{Object.entries<any>(c.fields).map(([k, [a, b]]) => `${k}: ${typeof a === 'number' ? a.toLocaleString('en-IN') : a} → ${typeof b === 'number' ? b.toLocaleString('en-IN') : b}`).join('; ')}</td></tr>)}
      </tbody></table></div></Card>}
    <Card title={`Review ledger${led ? (led.valid ? ' · chain valid' : ' · broken at #' + led.first_invalid_seq) : ''}`}>
      <div className="r-scroll" style={{maxHeight: 300}}><table className="r-table"><tbody>{led?.entries.slice().reverse().slice(0, 25).map((e: any) => <tr key={e.seq}><td>#{e.seq}</td><td>{e.label}</td><td>{e.actor}</td><td className="mono">{e.entry_hash.slice(0, 12)}…</td></tr>)}</tbody></table></div>
    </Card>
  </div>
}

/* ------------------------------------------------------------------ accuracy */
function Benchmark() {
  const [b, setB] = useState<any>()
  const [err, setErr] = useState('')
  useEffect(() => {E.benchmark().then(setB).catch(e => setErr(e.message))}, [])
  if (err) return <Card><p>{err}</p></Card>
  if (!b) return <Card><p className="r-cap">Loading…</p></Card>
  const o = b.held_out.overall
  const f = (x: number | null) => x == null ? '—' : x.toFixed(3)
  const tb = b.technical_bounds, ab = b.ablation_alignment_off, td = b.truth_discovery
  return <div className="r-grid">
    <div style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 16}}>
      {[['Precision', f(o.precision)], ['Recall', f(o.recall)], ['F1', f(o.f1)], ['False alarms on clean packs (max)', String(b.held_out.clean_fp_max)],
        ...(tb ? [['Technical recall, 95 % lower bound', f(tb.recall_lower95)]] : [])].map(([k, v]) =>
        <div key={k} className="r-tile" style={{borderLeftColor: 'var(--primary)'}}><div className="r-num">{v}</div><div className="r-cap">{k}</div></div>)}
    </div>
    <div className="r-grid" style={{gridTemplateColumns: 'repeat(auto-fit, minmax(min(460px, 100%), 1fr))'}}>
      <Card title="Per rule · held-out packs"><div className="r-scroll"><table className="r-table"><thead><tr><th>Rule</th><th className="r">TP</th><th className="r">FP</th><th className="r">FN</th><th className="r">P</th><th className="r">R</th></tr></thead>
        <tbody>{Object.entries<any>(b.held_out.per_rule).map(([k, v]) => <tr key={k}><td className="mono">{k}</td><td className="r">{v.tp}</td><td className="r">{v.fp}</td><td className="r">{v.fn}</td><td className="r">{f(v.precision)}</td><td className="r">{f(v.recall)}</td></tr>)}</tbody></table></div>
        <More>Generated packs with injected discrepancies; thresholds tuned on seed {b.train_seeds.join(', ')}, reported on seeds {b.held_out_seeds[0]}–{b.held_out_seeds[b.held_out_seeds.length - 1]}. Real-pack results are in the technical documentation.</More></Card>
      <div className="r-grid" style={{alignContent: 'start'}}>
        {ab && <Card title="Sequence alignment"><table className="r-table"><thead><tr><th></th><th className="r">False</th><th className="r">Missed</th><th className="r">Shown</th></tr></thead><tbody>
          <tr><td>With alignment</td><td className="r">{tb.fp}</td><td className="r">{tb.fn}</td><td className="r">{ab.technical_observations_with_alignment}</td></tr>
          <tr><td>Without</td><td className="r">{ab.technical.fp}</td><td className="r">{ab.technical.fn}</td><td className="r">{ab.technical_observations}</td></tr></tbody></table></Card>}
        {td && <Card title="Which document is wrong"><table className="r-table"><tbody>
          <tr><td>Schedule B always right</td><td className="r">{f(td.schedule_authority)}</td></tr>
          <tr><td>Majority vote</td><td className="r">{f(td.majority)}</td></tr>
          <tr><td>Truth discovery (RAKSHAK)</td><td className="r"><b>{f(td.dawid_skene)}</b></td></tr></tbody></table>
          <p className="r-cap" style={{marginTop: 8}}>{td.n} cases, {td.schedule_wrong_cases} with Schedule B wrong.</p></Card>}
        <Card title="Robustness"><table className="r-table"><tbody>
          <tr><td>Invented AI facts accepted</td><td className="r">{b.hallucination_test.llm_facts_accepted}</td></tr>
          <tr><td>Mean run time per pack</td><td className="r">{b.held_out.runtime_s.mean} s</td></tr></tbody></table></Card>
      </div>
    </div>
  </div>
}

/* ------------------------------------------------------------------ help */
function HowItWorks({close}: {close: () => void}) {
  useEffect(() => {const k = (e: KeyboardEvent) => e.key === 'Escape' && close(); addEventListener('keydown', k); return () => removeEventListener('keydown', k)}, [])
  const items: [string, string][] = [
    ['Read', 'Each file is classified (Schedule B, report, plan & profile, GAD, estimate, TCS, alignment report) and read page by page; tables are rebuilt from word positions.'],
    ['Match', 'Every structure is matched across documents by type and chainage; each document is aligned to Schedule B along the road.'],
    ['Check', 'Omissions, chainage, span, clearance, type and count differences; curves, gradients, transitions, superelevation and vertical curves against IRC / MoRTH; TCS coverage; table arithmetic.'],
    ['Weigh', 'Where documents disagree, each document\'s track record decides which value is most likely right.'],
    ['Report', 'Critical / Major / Minor / Advisory, each with page, value, requirement, clause and action. Excel observation sheet for the consultant.'],
    ['Decide', 'The officer accepts, does not accept or refers each observation, with a reason.'],
  ]
  return <><div className="r-scrim eng" onClick={close} />
    <aside role="dialog" aria-modal="true" aria-labelledby="how-title" className="r-drawer r-fade eng">
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16}}><h2 id="how-title" className="r-title" style={{fontSize: 24}}>How it works</h2>
        <button className="r-btn sm" onClick={close} autoFocus>Close <span className="r-kbd">Esc</span></button></div>
      <ol style={{margin: 0, padding: 0, listStyle: 'none', display: 'grid', gap: 16}}>{items.map(([k, v], i) => <li key={k} style={{display: 'grid', gridTemplateColumns: '28px 1fr'}}>
        <span className="mono r-cap">{String(i + 1).padStart(2, '0')}</span><div><b>{k}</b><p style={{color: 'var(--muted)', marginTop: 2}}>{v}</p></div></li>)}</ol>
      <h3 className="r-h" style={{margin: '24px 0 8px'}}>Keyboard</h3>
      <table className="r-table"><tbody><tr><td><span className="r-kbd">←</span> <span className="r-kbd">→</span></td><td>Switch tab</td></tr><tr><td><span className="r-kbd">J</span> <span className="r-kbd">K</span></td><td>Next / previous observation</td></tr>
        <tr><td><span className="r-kbd">/</span></td><td>Search observations</td></tr><tr><td><span className="r-kbd">Esc</span></td><td>Close a panel</td></tr></tbody></table>
    </aside></>
}
