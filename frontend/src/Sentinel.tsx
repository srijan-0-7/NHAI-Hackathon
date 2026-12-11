import {lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode} from 'react'
import {Bar, BarChart, CartesianGrid, Cell, Legend, PolarAngleAxis, RadialBar, RadialBarChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from 'recharts'
import {CAG, crore, E, inr, SEV, srcLabel, upload, type Decision, type EFinding, type Pack, type RegCell, type Run, type Src} from './engineApi'
import './engine.css'
import {AlignmentStrips, Assurance, AssuranceSummary, Reliability, TruthBox, VerticalCurves} from './Inference'

const ForceGraph2D = lazy(() => import('react-force-graph-2d'))
const STAGES = ['Read documents', 'Extract', 'Match structures', 'Check', 'Observations'] as const
const TABS = [['dashboard', 'Overview'], ['register', 'Structure register'], ['geometry', 'Geometry & TCS'], ['findings', 'Observations'], ['assurance', 'Assurance'], ['benchmark', 'Accuracy'], ['integrity', 'Tamper check']] as const
type Tab = typeof TABS[number][0]

export function Badge({children, tone = 'slate'}: {children: ReactNode; tone?: 'slate' | 'amber' | 'green' | 'blue' | 'red'}) {
  const c = {slate: 'bg-slate-100 text-slate-700 border-slate-300', amber: 'bg-amber-50 text-amber-900 border-amber-300', green: 'bg-emerald-50 text-emerald-900 border-emerald-300',
    blue: 'bg-sky-50 text-sky-900 border-sky-300', red: 'bg-orange-50 text-orange-900 border-orange-300'}[tone]
  return <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${c}`}>{children}</span>
}
export function Sev({s}: {s: string}) {
  const v = SEV[s] || SEV.INFO
  return <span className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-bold" style={{color: v.color, background: v.bg}}><span aria-hidden>{v.icon}</span>{v.label}</span>
}
export function Card({title, children, action, className = ''}: {title?: ReactNode; children: ReactNode; action?: ReactNode; className?: string}) {
  return <section className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>
    {title && <header className="mb-3 flex items-center justify-between gap-3"><h3 className="m-0 text-base font-bold text-slate-900">{title}</h3>{action}</header>}{children}</section>
}
const btn = 'inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition disabled:opacity-50 cursor-pointer border'
const primary = `${btn} border-sky-800 bg-sky-800 text-white hover:bg-sky-900`
const secondary = `${btn} border-slate-300 bg-white text-slate-800 hover:bg-slate-50`

export function Sentinel() {
  const [packs, setPacks] = useState<Pack[]>([])
  const [llmAvail, setLlmAvail] = useState(false)
  const [useLlm, setUseLlm] = useState(false)
  const [financial, setFinancial] = useState(false)
  const [run, setRun] = useState<Run>()
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState(-1)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('dashboard')
  const [open, setOpen] = useState<string>()
  const [how, setHow] = useState(false)
  useEffect(() => {E.packs().then(p => {setPacks(p.packs); setLlmAvail(p.llm_mode_available)}).catch(e => setError(e.message))}, [])

  async function start(fn: () => Promise<Run>) {
    setBusy(true); setError(''); setStage(0)
    const timer = setInterval(() => setStage(s => Math.min(s + 1, STAGES.length - 1)), 220)
    try {const r = await fn(); setRun(r); setTab('dashboard'); setOpen(undefined); setStage(STAGES.length)}
    catch (e) {setError((e as Error).message); setStage(-1)}
    finally {clearInterval(timer); setBusy(false)}
  }
  const refreshDecisions = (d: Decision, fid: string, hist: {confirmed: number; reviewed: number}) => setRun(r => r && ({...r, decisions: [...r.decisions, d],
    findings: r.findings.map(f => f.rule_id === d.rule_id ? {...f, data: {...f.data, rule_history: {...f.data.rule_history, ...hist}}} : f)}))

  return <div className="eng min-h-screen bg-slate-50">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-900 px-6 py-3 text-white">
      <a href="#/engine" onClick={() => setRun(undefined)} className="flex items-center gap-3 text-white no-underline">
        <span className="grid h-10 w-10 place-items-center rounded-lg bg-emerald-300 text-lg font-black text-slate-900" aria-hidden>R</span>
        <span><strong className="block text-lg tracking-widest">RAKSHAK</strong><small className="block text-[10px] tracking-[0.2em] text-slate-300">DPR APPRAISAL ASSISTANT</small></span></a>
      <nav className="flex flex-wrap items-center gap-2 text-sm">
        <button className={`${btn} border-slate-600 bg-slate-800 text-white hover:bg-slate-700`} onClick={() => setHow(true)}>How it works</button>

      </nav>
    </header>
    {run?.synthetic_notice ? <div role="note" className="border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-900"><strong>SYNTHETIC DATA.</strong> {run.synthetic_notice}. Rule values marked VERIFY must be confirmed against the current IRC / MoRTH edition.</div>
      : run ? <div role="note" className="border-b border-sky-300 bg-sky-50 px-6 py-2 text-sm text-sky-900"><strong>Project data (restricted).</strong> Processed locally; never sent to an external service. Every observation is machine-generated and needs the officer's review.</div> : null}
    <main className="mx-auto max-w-[1400px] px-6 py-6">
      {error && <p role="alert" className="mb-4 rounded-lg border border-orange-300 bg-orange-50 px-4 py-3 text-sm text-orange-900">{error}</p>}
      {!run ? <Landing packs={packs} busy={busy} stage={stage} start={start} llmAvail={llmAvail} useLlm={useLlm} setUseLlm={setUseLlm} financial={financial} setFinancial={setFinancial}/> : <>
        <RunHeader run={run} />
        <div role="tablist" aria-label="Audit views" className="mb-5 flex flex-wrap gap-1 border-b border-slate-200">
          {TABS.map(([k, label]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`cursor-pointer rounded-t-lg border-0 border-b-4 px-4 py-2.5 text-sm font-semibold ${tab === k ? 'border-sky-700 bg-white text-sky-900' : 'border-transparent bg-transparent text-slate-600 hover:text-slate-900'}`}>
            {label}{k === 'findings' ? ` (${run.findings.length})` : k === 'register' ? ` (${run.technical?.register?.summary?.structures ?? 0})` : ''}</button>)}
        </div>
        {tab === 'dashboard' && <Dashboard run={run} openFinding={id => {setOpen(id); setTab('findings')}} rerun={r => setRun(r)} goAssurance={() => setTab('assurance')} />}
        {tab === 'assurance' && <Assurance run={run} />}
        {tab === 'register' && <Register run={run} openFinding={id => {setOpen(id); setTab('findings')}} />}
        {tab === 'geometry' && <Geometry run={run} openFinding={id => {setOpen(id); setTab('findings')}} />}
        {tab === 'findings' && <Findings run={run} open={open} setOpen={setOpen} onDecision={refreshDecisions} />}
        {tab === 'integrity' && <Integrity run={run} />}
        {tab === 'benchmark' && <Benchmark />}
      </>}
    </main>
    <footer className="border-t border-slate-200 px-6 py-4 text-xs text-slate-600">RAKSHAK assists – and does not replace – NHAI's Principal and Domain Experts and Appraisal Committees. Every observation is machine-generated and marked for the officer's review. Sample packs are synthetic.</footer>
    {how && <HowItWorks close={() => setHow(false)} />}
  </div>
}

function Landing({packs, busy, stage, start, llmAvail, useLlm, setUseLlm, financial, setFinancial}: {packs: Pack[]; busy: boolean; stage: number; start: (fn: () => Promise<Run>) => void; llmAvail: boolean; useLlm: boolean; setUseLlm: (v: boolean) => void; financial: boolean; setFinancial: (v: boolean) => void}) {
  const mods = financial ? ['technical', 'core', 'financial'] : undefined
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const files = (fl: FileList | null) => fl && fl.length && start(() => upload([...fl], financial))
  return <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
    <Card>
      <p className="m-0 text-xs font-bold tracking-[0.18em] text-sky-800">NHAI HACKATHON 8.0 · DPR REVIEW</p>
      <h1 className="mb-3 mt-2 text-4xl font-black leading-tight tracking-tight text-slate-900">Check a DPR against itself – every structure, every schedule, every drawing.</h1>
      <p className="mb-5 max-w-2xl text-base text-slate-700">RAKSHAK reads Schedule B, the DPR reports, the plan &amp; profile, the GADs and the estimate, matches every bridge, underpass and culvert across them, checks geometry against the schedule and IRC requirements, and writes the observation sheet – each observation with its page, the value read, the clause relied on and a suggested action. The reviewing officer decides.</p>
      <div className="flex flex-wrap items-center gap-3">
        <button className={`${primary} px-6 py-3 text-base`} disabled={busy || !packs.length} onClick={() => start(() => E.run('moderate', useLlm, mods))} data-testid="load-sample">Load sample DPR</button>
        {packs.filter(p => p.key !== 'moderate').map(p => <button key={p.key} className={secondary} disabled={busy} onClick={() => start(() => E.run(p.key, useLlm, mods))} title={p.description}>
          {p.key === 'supplied' ? 'Supplied DPR pack (restricted)' : `${p.key[0].toUpperCase() + p.key.slice(1)} sample`}</button>)}
      </div>
      <label className="mt-4 flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={useLlm} disabled={!llmAvail} onChange={e => setUseLlm(e.target.checked)} />
        AI assist – reads table rows the rules cannot and drafts the covering memo {llmAvail ? '(grounded; restricted data only to a local model)' : '(not configured: set RAKSHAK_LLM_PROVIDER=ollama for a local model)'}</label>
      <label className="mt-1 flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={financial} onChange={e => setFinancial(e.target.checked)} data-testid="financial" />
        Also run post-sanction financial screening (rates, change orders, escalation, tender) – optional, not DPR-stage</label>
      <ol aria-label="Pipeline progress" className="mt-6 flex list-none flex-wrap gap-2 p-0">
        {STAGES.map((s, i) => <li key={s} className={`flex items-center gap-2 rounded-full border px-3 py-1 text-sm font-semibold ${stage > i ? 'border-emerald-400 bg-emerald-50 text-emerald-900' : stage === i ? 'border-sky-500 bg-sky-50 text-sky-900' : 'border-slate-200 bg-slate-50 text-slate-500'}`}>
          <span aria-hidden>{stage > i ? '✓' : i + 1}</span>{s}</li>)}
      </ol>
      {busy && <p role="status" className="mt-2 text-sm text-slate-600">Reviewing the pack…</p>}
    </Card>
    <Card title="Review your own pack">
      <div role="button" tabIndex={0} aria-label="Upload DPR files" onClick={() => input.current?.click()} onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
        onDragOver={e => {e.preventDefault(); setDrag(true)}} onDragLeave={() => setDrag(false)} onDrop={e => {e.preventDefault(); setDrag(false); files(e.dataTransfer.files)}}
        className={`grid min-h-44 cursor-pointer place-items-center rounded-xl border-2 border-dashed p-6 text-center ${drag ? 'border-sky-600 bg-sky-50' : 'border-slate-300 bg-slate-50'}`}>
        <div><p className="m-0 text-base font-semibold text-slate-800">Drop PDF / XLSX / CSV files here</p><p className="m-0 mt-1 text-sm text-slate-600">Schedule B, DPR reports, plan &amp; profile, GADs, TCS schedule, cost estimate · max 50 MB each · processed locally</p></div>
      </div>
      <input ref={input} type="file" multiple accept=".pdf,.xlsx,.xlsm,.csv" className="hidden" onChange={e => files(e.target.files)} />
      <ul className="mt-4 space-y-1 pl-5 text-sm text-slate-700">
        <li>Runs fully offline; no API key needed; uploads are never sent to an external service.</li>
        <li>Every observation: document, page or sheet-row, value read, requirement and clause, suggested action.</li>
        <li>Severity as Critical / Major / Minor / Advisory; Accept / Not accept / Refer with a reason.</li>
        <li>Exports the observation sheet (Excel) with columns for the consultant's reply.</li></ul>
    </Card>
  </div>
}

function RunHeader({run}: {run: Run}) {
  return <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
    <div><div className="mb-1 flex flex-wrap gap-2"><Badge tone={run.project.provenance === 'REAL' ? 'blue' : 'amber'}>{run.project.provenance}</Badge>
      <Badge tone={run.mode === 'LLM-assisted' ? 'green' : 'slate'}>{run.mode}</Badge>{run.project.dpr_id && <Badge>{run.project.dpr_id}</Badge>}
      <Badge>{run.timings.total_ms?.toFixed(0)} ms</Badge></div>
      <h2 className="m-0 text-2xl font-black text-slate-900">{run.project.name}</h2>
      <p className="m-0 mt-1 text-sm text-slate-600">{run.documents.length} documents · {run.technical?.structures ?? 0} structure mentions · {run.technical?.curves?.length ?? 0} curve entries · {run.project.boq_lines} estimate lines · {run.project.facts} grounded facts</p></div>
    <div className="flex flex-wrap gap-2"><a className={primary + ' no-underline'} href={`/api/engine/runs/${run.run_id}/export.xlsx`} data-testid="export-xlsx">Observation sheet (Excel)</a>
      {(['pdf', 'json', 'csv'] as const).map(f => <a key={f} className={secondary + ' no-underline'} href={`/api/engine/runs/${run.run_id}/export.${f}`}>{f.toUpperCase()}</a>)}
      <a className={secondary + ' no-underline'} href="#/engine" onClick={() => location.reload()}>New audit</a></div>
  </div>
}

function Gauge({value}: {value: number}) {
  const color = value >= 75 ? '#B3400B' : value >= 40 ? '#B07A00' : '#0072B2'
  return <div className="relative h-52 w-full" aria-label={`Review priority index ${value.toFixed(1)} of 100`}>
    <ResponsiveContainer><RadialBarChart innerRadius="72%" outerRadius="100%" data={[{v: value}]} startAngle={210} endAngle={-30}>
      <PolarAngleAxis type="number" domain={[0, 100]} tick={false} /><RadialBar dataKey="v" cornerRadius={8} fill={color} background={{fill: '#e2e8f0'}} isAnimationActive={false} />
    </RadialBarChart></ResponsiveContainer>
    <div className="absolute inset-0 grid place-items-center"><div className="text-center"><div className="text-5xl font-black" style={{color}}>{value.toFixed(1)}</div><div className="text-xs font-semibold text-slate-600">/ 100</div></div></div>
  </div>
}

function Dashboard({run, openFinding, rerun, goAssurance}: {run: Run; openFinding: (id: string) => void; rerun: (r: Run) => void; goAssurance: () => void}) {
  const [why, setWhy] = useState(false)
  const sevData = ['CRITICAL', 'MAJOR', 'MINOR', 'ADVISORY'].map(k => ({name: SEV[k].label, n: run.by_severity[k] || 0, fill: SEV[k].color}))
  const fin = (run.modules || []).includes('financial')
  const reg = run.technical?.register
  const cagData = Object.entries(run.by_cag_mode).map(([k, n]) => ({name: CAG[k] || k, n})).sort((a, b) => b.n - a.n)
  const comp = run.meta.completeness
  const ben = run.meta.benford
  const top = run.findings.slice(0, 5)
  const prodTerm = run.contributors.map(c => c.factor.toFixed(3)).join(' × ')
  return <div className="grid gap-5 lg:grid-cols-3">
    <Card title="Observations by severity" className="lg:col-span-2">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{sevData.map(d => <div key={d.name} className="rounded-xl border border-slate-200 p-4" style={{background: SEV[d.name.toUpperCase()]?.bg}}>
        <div className="text-4xl font-black" style={{color: d.fill}}>{d.n}</div><div className="text-sm font-semibold text-slate-800">{d.name}</div></div>)}</div>
      {reg && <p className="mb-0 mt-4 text-sm text-slate-700"><strong>{reg.summary.structures}</strong> structures matched across <strong>{reg.roles.length}</strong> document types ({reg.roles.map(r => r.label).join(', ')}): <strong className="text-emerald-800">{reg.summary.consistent} consistent</strong>, <strong className="text-orange-800">{reg.summary.with_observations} with observations</strong>.</p>}
      <p className="m-0 mt-1 text-xs text-slate-600">Critical = affects approval · Major = correct before acceptance · Minor = correct, no effect on design basis · Advisory = for justification.</p>
    </Card>
    <Card title="What was checked">
      {(() => {const roles: Record<string, number> = {}; Object.values(run.technical?.roles || {}).forEach((r: any) => {roles[r] = (roles[r] || 0) + 1})
        const L: Record<string, string> = {schedule: 'Schedule B', schedule_d: 'Schedule D', report: 'DPR report', plan_profile: 'Plan & profile', gad: 'GADs', estimate: 'Estimate / BOQ', tcs: 'TCS schedule', alignment: 'Alignment report', other: 'Other (read, not compared)'}
        return <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm" data-testid="coverage">
          {Object.entries(roles).sort().map(([r, n]) => <><dt key={r} className="text-slate-600">{L[r] || r}</dt><dd className="m-0 font-semibold">{n} doc{n > 1 ? 's' : ''}</dd></>)}
          <dt className="mt-2 text-slate-600">Structure mentions read</dt><dd className="m-0 mt-2 font-semibold">{run.technical?.structures ?? 0}</dd>
          <dt className="text-slate-600">Horizontal curves</dt><dd className="m-0 font-semibold">{run.technical?.curves?.length ?? 0}</dd>
          <dt className="text-slate-600">Vertical curves</dt><dd className="m-0 font-semibold">{run.technical?.vertical_curves?.length ?? 0}</dd>
          <dt className="text-slate-600">Gradients</dt><dd className="m-0 font-semibold">{run.technical?.gradients?.length ?? 0}</dd>
          <dt className="text-slate-600">TCS stretches</dt><dd className="m-0 font-semibold">{run.technical?.tcs_segments?.length ?? 0}</dd>
          <dt className="text-slate-600">Estimate lines</dt><dd className="m-0 font-semibold">{run.project.boq_lines}</dd>
        </dl>})()}
    </Card>
    {fin && <Card title="Exposure at risk (financial screening)">
      <div className="text-4xl font-black text-slate-900">{crore(run.exposure_inr)}</div>
      <p className="mt-1 text-sm text-slate-600">{inr(run.exposure_inr)} – maximum per line item across rules (never double-counted)</p>
      <div className="mt-4 h-36"><ResponsiveContainer><BarChart data={sevData} layout="vertical" margin={{left: 10}}><XAxis type="number" allowDecimals={false} /><YAxis type="category" dataKey="name" width={60} /><Tooltip />
        <Bar dataKey="n" name="Findings" isAnimationActive={false}>{sevData.map(d => <Cell key={d.name} fill={d.fill} />)}</Bar></BarChart></ResponsiveContainer></div>
    </Card>}
    <Card title="AI assist & grounding">
      <dl className="grid grid-cols-2 gap-2 text-sm">
        <dt className="text-slate-600">AI assist</dt><dd className="m-0 font-semibold">{run.ai?.status || 'off'}</dd>
        <dt className="text-slate-600">Rows read by AI</dt><dd className="m-0 font-semibold">{run.ai?.row_recovery?.accepted ?? 0} accepted · {run.ai?.row_recovery?.rejected ?? 0} rejected</dd>
        <dt className="text-slate-600">Facts grounded</dt><dd className="m-0 font-semibold">{run.grounding.accepted} of {run.grounding.candidates}</dd>
        <dt className="text-slate-600">Memo drafted by</dt><dd className="m-0 font-semibold">{run.memo?.by || '—'}</dd>
      </dl>
      <p className="m-0 mt-2 text-xs text-slate-600">AI output is used only when every value it returns is printed in the cited row; restricted data goes only to a model on this machine.</p>
      {!!run.ai?.row_recovery?.rejected_rows?.length && <details className="mt-2 text-sm"><summary className="cursor-pointer font-semibold">Rejected AI readings ({run.ai.row_recovery.rejected_rows.length})</summary>
        <ul className="mt-2 space-y-1 pl-4 text-xs">{run.ai.row_recovery.rejected_rows.slice(0, 15).map((r, i) => <li key={i}>{r.reason} – <span className="text-slate-500">“{r.row.slice(0, 70)}”</span></li>)}</ul></details>}
      {run.memo?.note && <p className="m-0 mt-2 text-xs text-orange-800">{run.memo.note}</p>}
    </Card>
    <Card title="Highest-priority observations" className="lg:col-span-2">
      <ul className="m-0 list-none space-y-2 p-0">{top.map(f => <li key={f.finding_id}><button onClick={() => openFinding(f.finding_id)} className="flex w-full cursor-pointer items-center gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left hover:border-sky-400">
        <Sev s={f.severity} /><span className="flex-1 text-sm font-semibold text-slate-900">{f.title}</span><span className="text-sm text-slate-700">{f.exposure_inr ? crore(f.exposure_inr) : ''}</span></button></li>)}
        {!top.length && <li className="text-sm text-slate-600">No observations. On the clean sample this is the expected result.</li>}</ul>
    </Card>
    {fin && <Card title="Findings by failure mode">
      {cagData.length ? <div className="h-56"><ResponsiveContainer><BarChart data={cagData} layout="vertical" margin={{left: 10}}><XAxis type="number" allowDecimals={false} /><YAxis type="category" dataKey="name" width={150} tick={{fontSize: 11}} /><Tooltip /><Bar dataKey="n" fill="#0072B2" isAnimationActive={false} /></BarChart></ResponsiveContainer></div> : <p className="text-sm text-slate-600">None.</p>}
    </Card>}
    <Card title={`DPR completeness ${comp?.score != null ? Math.round(comp.score * 100) + '%' : ''}`}>
      {comp?.sections ? <ul className="m-0 list-none space-y-1 p-0 text-sm">{Object.entries<any>(comp.sections).map(([k, s]) => <li key={k} className="flex items-start gap-2">
        <span aria-hidden className={s.present ? 'text-emerald-700' : 'text-orange-700'}>{s.present ? '✓' : '✗'}</span><span><strong>{s.title}</strong>{s.present ? <span className="text-slate-600"> – p.{s.page} ({s.strength})</span> : <span className="text-orange-800"> – not found</span>}</span></li>)}</ul>
        : <p className="text-sm text-slate-600">{comp?.note || 'No DPR text.'}</p>}
    </Card>
    {fin && <Card title="Benford screening (BOQ amounts)">
      {ben?.ran ? <><div className="h-44"><ResponsiveContainer><BarChart data={ben.observed_share.map((o: number, i: number) => ({d: i + 1, observed: +(o * 100).toFixed(1), expected: +(ben.expected_share[i] * 100).toFixed(1)}))}>
        <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="d" /><YAxis unit="%" /><Tooltip /><Legend /><Bar dataKey="observed" fill="#0072B2" isAnimationActive={false} /><Bar dataKey="expected" fill="#E69F00" isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
        <p className="m-0 mono text-xs">n = {ben.n} · χ² = {ben.chi2.toFixed(2)} (crit 15.51) · MAD = {ben.mad.toFixed(4)} ({ben.band})</p>
        <p className="m-0 text-xs text-slate-600">Verdict: {ben.chi2 > 15.507 && ben.mad > 0.015 ? 'deviates – flagged for review' : 'no flag'} (a flag needs both χ² and MAD; MAD bands are calibrated for large samples).</p></> : null}
      <p className="m-0 mt-1 text-xs text-slate-600">{ben?.note}</p>
    </Card>}
    <Card title="Estimate & quantity">
      {fin && <Esc meta={run.meta} />}
      {run.meta.quantity?.implied_length_km != null && <p className="mt-2 text-sm">NNLS reconstruction: BOQ pavement quantities imply <strong>{run.meta.quantity.implied_length_km} km</strong> vs stated <strong>{run.meta.quantity.stated_length_km?.toFixed?.(3) ?? run.meta.quantity.stated_length_km} km</strong> <span className="mono text-xs">(‖Ax−b‖ = {Math.round(run.meta.quantity.residual_norm).toLocaleString('en-IN')})</span></p>}
      {typeof run.meta.quantity === 'string' && <p className="text-sm text-slate-600">{run.meta.quantity}</p>}
      {fin && <p className="mt-2 text-xs text-slate-600">Unbenchmarked BOQ items (never flagged): {run.meta.unbenchmarked_items ?? '—'}</p>}
    </Card>
    <AssuranceSummary run={run} go={goAssurance} />
    <MemoCard run={run} />
    <CustomRule run={run} rerun={rerun} />
  </div>
}

function MemoCard({run}: {run: Run}) {
  const [copied, setCopied] = useState(false)
  if (!run.memo?.text) return null
  return <Card title="Covering memo to the consultant (draft)" className="lg:col-span-3" action={<button className={secondary} onClick={() => {navigator.clipboard?.writeText(run.memo.text).then(() => setCopied(true)).catch(() => {})}}>{copied ? 'Copied' : 'Copy'}</button>}>
    <p className="mt-0 text-xs text-slate-600">Drafted by: {run.memo.by}. Built only from the observations above; every observation id and number is checked against them.</p>
    <pre className="m-0 max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm" data-testid="memo">{run.memo.text}</pre>
  </Card>
}

function Esc({meta}: {meta: Record<string, any>}) {
  const e = meta.escalation
  if (!e || typeof e === 'string') return <p className="text-sm text-slate-600">Cost-per-km: {e || 'not computed'}</p>
  return <p className="m-0 text-sm">Cost per km: sanctioned <strong>₹{e.sanctioned_cr_per_km} Cr/km</strong> → current <strong>₹{e.current_cr_per_km} Cr/km</strong> (<span className={e.escalation > 0.25 ? 'font-bold text-orange-800' : ''}>{(e.escalation * 100).toFixed(1)}%</span>, threshold 25%)</p>
}

function CustomRule({run, rerun}: {run: Run; rerun: (r: Run) => void}) {
  const [text, setText] = useState('carriageway width must be at least 10 m')
  const [parsed, setParsed] = useState<any>()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  return <Card title="Plain-English rule" className="lg:col-span-3">
    <form className="flex flex-wrap items-center gap-2" onSubmit={async e => {e.preventDefault(); setErr(''); setParsed(undefined); try {setParsed((await E.parseRule(text)).rule)} catch (x) {setErr((x as Error).message)}}}>
      <label className="sr-only" htmlFor="rule">Rule</label>
      <input id="rule" value={text} maxLength={200} onChange={e => setText(e.target.value)} className="min-w-[320px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
      <button className={secondary}>Parse rule</button></form>
    {err && <p role="alert" className="mt-2 text-sm text-orange-800">{err}</p>}
    {parsed && <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3"><code className="mono text-xs">{JSON.stringify({attribute: parsed.attribute, operator: parsed.operator, threshold: parsed.threshold, threshold_high: parsed.threshold_high, unit: parsed.unit})}</code>
      <button className={primary} disabled={busy} onClick={async () => {setBusy(true); try {rerun(await E.applyRule(run.run_id, text))} catch (x) {setErr((x as Error).message)} finally {setBusy(false)}}}>Confirm and run</button></div>}
    <p className="m-0 mt-2 text-xs text-slate-600">Compiled into a restricted JSON rule (attribute, operator, threshold, unit) and validated – never executed as code. Shown for confirmation before it runs.</p>
  </Card>
}

function Findings({run, open, setOpen, onDecision}: {run: Run; open?: string; setOpen: (id?: string) => void; onDecision: (d: Decision, fid: string, h: {confirmed: number; reviewed: number}) => void}) {
  const [filter, setFilter] = useState('ALL')
  const latest = useMemo(() => Object.fromEntries(run.decisions.map(d => [d.finding_id, d])), [run.decisions])
  const list = run.findings.filter(f => filter === 'ALL' || f.severity === filter)
  useEffect(() => {if (open) document.getElementById('f-' + open)?.scrollIntoView({block: 'center'})}, [open])
  return <div>
    <div className="mb-3 flex flex-wrap items-center gap-2 text-sm"><span className="font-semibold">Severity:</span>
      {['ALL', 'CRITICAL', 'MAJOR', 'MINOR', 'ADVISORY'].map(s => <button key={s} className={filter === s ? primary : secondary} onClick={() => setFilter(s)} aria-pressed={filter === s}>{s === 'ALL' ? 'All' : SEV[s].label}</button>)}
      <span className="ml-auto text-slate-600">Sorted by severity and review priority</span></div>
    {!list.length && <Card><p className="m-0 text-sm text-slate-600">No observations in this view.</p></Card>}
    <ul className="m-0 list-none space-y-3 p-0">{list.map((f, i) => <li key={f.finding_id} id={'f-' + f.finding_id}>
      <FindingCard f={f} rank={i + 1} run={run} expanded={open === f.finding_id} toggle={() => setOpen(open === f.finding_id ? undefined : f.finding_id)} decision={latest[f.finding_id]} onDecision={onDecision} /></li>)}</ul>
  </div>
}

function FindingCard({f, rank, run, expanded, toggle, decision, onDecision}: {f: EFinding; rank: number; run: Run; expanded: boolean; toggle: () => void; decision?: Decision; onDecision: (d: Decision, fid: string, h: {confirmed: number; reviewed: number}) => void}) {
  const h = f.data.rule_history || {confirmed: 0, reviewed: 0}
  return <article className={`rounded-xl border bg-white shadow-sm ${expanded ? 'border-sky-500' : 'border-slate-200'}`}>
    <button onClick={toggle} aria-expanded={expanded} className="flex w-full cursor-pointer flex-wrap items-center gap-3 border-0 bg-transparent p-4 text-left" data-testid="finding-card">
      <span className="w-6 text-sm font-bold text-slate-500">{rank}</span><Sev s={f.severity} />
      <span className="min-w-[240px] flex-1"><span className="block text-sm font-bold text-slate-900">{f.title}</span>
        <span className="block text-xs text-slate-600">{f.rule_id} · {f.check} · confidence {(f.confidence * 100).toFixed(0)}% · {h.reviewed ? `this rule was confirmed ${h.confirmed} of ${h.reviewed} times` : 'rule not yet reviewed'}</span></span>
      {f.exposure_inr ? <span className="text-right"><span className="block text-sm font-bold">{crore(f.exposure_inr)}</span><span className="block text-[11px] text-slate-500">exposure</span></span> : null}
      {f.provenance.map(p => <Badge key={p} tone={p === 'REAL' ? 'blue' : 'amber'}>{p}</Badge>)}
      {decision && <Badge tone={decision.decision === 'confirm' ? 'green' : decision.decision === 'escalate' ? 'red' : 'slate'}>{decision.decision}d</Badge>}
    </button>
    {expanded && <div className="border-t border-slate-200 p-4">
      <p className="mt-0 text-sm text-slate-800">{f.explanation}</p>
      <div className="mb-3 rounded-lg bg-slate-900 p-3 text-sm text-emerald-200 mono" aria-label="Formula with values">{f.formula}</div>
      {f.data.truth && <TruthBox t={f.data.truth} />}
      {f.data.requirement && <dl className="mb-3 grid gap-x-4 gap-y-1 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm sm:grid-cols-[180px_1fr]">
        <dt className="font-semibold text-slate-600">Value found in DPR</dt><dd className="m-0">{f.data.value_found}</dd>
        <dt className="font-semibold text-slate-600">Requirement</dt><dd className="m-0">{f.data.requirement}</dd>
        <dt className="font-semibold text-slate-600">Relied on</dt><dd className="m-0">{f.data.code_ref}</dd>
        <dt className="font-semibold text-slate-600">Suggested action</dt><dd className="m-0">{f.data.action}</dd></dl>}
      <p className="m-0 mb-3 text-xs text-slate-600">{f.cag_failure_mode && <>Linked failure mode: <strong>{CAG[f.cag_failure_mode] || f.cag_failure_mode}</strong> · </>}{f.review_note}{f.uses_synthetic && run.project.provenance === 'REAL' ? ' Relies on synthetic/illustrative reference data.' : ''}</p>
      <h4 className="m-0 mb-2 text-sm font-bold">Evidence</h4>
      <div className={`grid gap-3 ${f.evidence.length > 1 ? 'md:grid-cols-2' : ''}`}>{f.evidence.map((e, i) => <Evidence key={i} s={e} run={run} />)}</div>
      <Review f={f} run={run} decision={decision} onDecision={onDecision} />
    </div>}
  </article>
}

function Evidence({s, run}: {s: Src; run: Run}) {
  const [rows, setRows] = useState<{row: number; text: string; cited: boolean}[]>()
  const inRun = run.documents.some(d => d.name === s.document)
  useEffect(() => {if (inRun && s.sheet && s.row) E.rows(run.run_id, s).then(r => setRows(r.rows)).catch(() => setRows([]))}, [s.document, s.sheet, s.row])
  return <figure className="m-0 rounded-lg border border-slate-200 bg-slate-50 p-3">
    <figcaption className="mb-2 flex flex-wrap items-center gap-2 text-xs font-semibold text-slate-800">{srcLabel(s)} <Badge tone={s.provenance === 'REAL' ? 'blue' : 'amber'}>{s.provenance}</Badge></figcaption>
    {s.quote && <blockquote className="m-0 mb-2 border-l-4 border-sky-600 bg-white px-3 py-1.5 text-sm">“{s.quote}”</blockquote>}
    {inRun && s.page && run.documents.find(d => d.name === s.document)?.kind === 'dpr_pdf' && <img alt={`${s.document} page ${s.page}`} loading="lazy" className="max-h-[420px] w-full rounded border border-slate-200 bg-white object-contain object-top"
      src={`/api/engine/runs/${run.run_id}/source?` + new URLSearchParams({document: s.document, page: String(s.page), hl: (s.quote || '').slice(0, 240)})} />}
    {rows && <div className="overflow-x-auto"><table className="w-full text-[11px] mono"><tbody>{rows.map(r => <tr key={r.row} className={r.cited ? 'bg-amber-200 font-bold' : ''}><td className="pr-2 text-slate-500">{r.row}</td><td className="whitespace-nowrap">{r.text.slice(0, 160)}</td></tr>)}</tbody></table></div>}
  </figure>
}

function Review({f, run, decision, onDecision}: {f: EFinding; run: Run; decision?: Decision; onDecision: (d: Decision, fid: string, h: {confirmed: number; reviewed: number}) => void}) {
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  async function act(d: string) {
    if (reason.trim().length < 3) {setErr('A reason is required for every decision.'); return}
    setBusy(true); setErr('')
    try {const r = await E.decide(run.run_id, f.finding_id, d, reason); onDecision(r.decision, f.finding_id, r.rule_history); setReason('')}
    catch (e) {setErr((e as Error).message)} finally {setBusy(false)}
  }
  return <div className="mt-4 rounded-lg border border-slate-200 p-3">
    <h4 className="m-0 mb-2 text-sm font-bold">Reviewer decision</h4>
    {decision && <p className="m-0 mb-2 text-sm">Last decision: <strong>{decision.decision}</strong> by {decision.reviewer} – “{decision.reason}” <span className="text-xs text-slate-500">{decision.at}</span></p>}
    <label className="block text-xs font-semibold text-slate-700" htmlFor={'r-' + f.finding_id}>Reason (mandatory)</label>
    <textarea id={'r-' + f.finding_id} value={reason} onChange={e => setReason(e.target.value)} rows={2} maxLength={1000} className="mt-1 w-full rounded-lg border border-slate-300 p-2 text-sm" placeholder="e.g. Checked BOQ row 37 against the revised estimate" data-testid="reason" />
    {err && <p role="alert" className="m-0 mt-1 text-sm text-orange-800">{err}</p>}
    <div className="mt-2 flex flex-wrap gap-2">
      <button className={`${btn} border-emerald-800 bg-emerald-800 text-white`} disabled={busy} onClick={() => act('confirm')}>Confirm</button>
      <button className={secondary} disabled={busy} onClick={() => act('dismiss')} data-testid="dismiss">Dismiss</button>
      <button className={`${btn} border-orange-800 bg-white text-orange-900`} disabled={busy} onClick={() => act('escalate')}>Escalate</button></div>
  </div>
}

function Graph({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const box = useRef<HTMLDivElement>(null)
  const fg = useRef<any>(null)
  const [w, setW] = useState(900)
  useEffect(() => {const ro = new ResizeObserver(e => setW(e[0].contentRect.width)); if (box.current) ro.observe(box.current); return () => ro.disconnect()}, [])
  const data = useMemo(() => ({nodes: run.graph.nodes.map(n => ({...n})), links: run.graph.edges.map(e => ({...e}))}), [run.graph])
  const color: Record<string, string> = {project: '#0f172a', document: '#0072B2', fact: '#009E73', boq_item: '#E69F00', finding: '#D55E00'}
  return <Card title="Knowledge graph" action={<span className="text-xs text-slate-600">Red edges = contradictions · click a finding to open its evidence</span>}>
    <div className="mb-2 flex flex-wrap gap-3 text-xs">{Object.entries(color).map(([k, c]) => <span key={k} className="flex items-center gap-1"><span className="inline-block h-3 w-3 rounded-full" style={{background: c}} />{k.replace('_', ' ')}</span>)}</div>
    <div ref={box} className="h-[560px] overflow-hidden rounded-lg border border-slate-200 bg-white">
      <Suspense fallback={<p className="p-4 text-sm">Loading graph…</p>}><ForceGraph2D ref={fg} onEngineStop={() => fg.current?.zoomToFit(400, 40)} graphData={data} width={w} height={560} nodeLabel={(n: any) => `${n.type}: ${n.label}`} nodeColor={(n: any) => color[n.type] || '#64748b'}
        nodeVal={(n: any) => n.type === 'project' ? 8 : n.type === 'document' ? 5 : 2} linkColor={(l: any) => l.type === 'conflicts' ? '#D55E00' : '#cbd5e1'}
        linkWidth={(l: any) => l.type === 'conflicts' ? 3 : 0.6} cooldownTicks={120} onNodeClick={(n: any) => n.type === 'finding' && openFinding(String(n.id).replace('finding:', ''))} /></Suspense>
    </div>
  </Card>
}

function Integrity({run}: {run: Run}) {
  const [t, setT] = useState<any>()
  const [diff, setDiff] = useState<any>()
  const [led, setLed] = useState<any>()
  const [err, setErr] = useState('')
  useEffect(() => {E.diff(run.run_id).then(setDiff).catch(e => setErr(e.message)); E.ledger().then(setLed).catch(e => setErr(e.message))}, [run.run_id])
  return <div className="grid gap-5 lg:grid-cols-2">
    {err && <p role="alert" className="text-sm text-orange-800">{err}</p>}
    <Card title="Merkle roots (SHA-256 over every page and BOQ row)">
      <table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th>Document</th><th>Leaves</th><th>Root</th></tr></thead>
        <tbody>{Object.entries(run.merkle).map(([d, m]) => <tr key={d} className="border-t border-slate-100"><td className="py-1 pr-2">{d}</td><td>{m.leaves}</td><td className="mono">{m.root.slice(0, 20)}…</td></tr>)}</tbody></table>
      <p className="mb-0 mt-2 text-xs text-slate-600">Tamper-evident (detects change), not tamper-proof, and not a blockchain.</p>
    </Card>
    <Card title="Tamper test" action={<button className={primary} onClick={async () => {try {setT(await E.tamper(run.run_id))} catch (e) {setErr((e as Error).message)}}} data-testid="tamper">Run tamper test</button>}>
      {!t ? <p className="m-0 text-sm text-slate-600">Edits one number (+₹1) in a copy of the reported BOQ, rebuilds the Merkle tree and localises the change by descending only into subtrees whose hashes differ.</p> : t.error ? <p>{t.error}</p> : <div className="space-y-2 text-sm">
        <p className="m-0">Edited: <strong>{t.edited.label}</strong> – amount {inr(t.edited.before)} → {inr(t.edited.after)}</p>
        <p className="m-0 mono text-xs">root before: {t.root_before}</p><p className="m-0 mono text-xs text-orange-800">root after:&nbsp; {t.root_after}</p>
        <p className="m-0 rounded-lg bg-emerald-50 p-2 text-emerald-900">Divergence localised to: <strong>{t.diverged.map((d: any) => d.label).join(', ')}</strong> ({t.leaves} leaves, proof path of {t.proof_path_length} hashes)</p>
        <p className="m-0 text-xs">Original row's Merkle proof valid against old root: {String(t.proof_valid_before)} · against new root: {String(t.proof_valid_after)}</p></div>}
    </Card>
    <Card title="Version diff: sanctioned BOQ (v1) → reported BOQ (v2)">
      {!diff ? <p className="text-sm">Loading…</p> : diff.error ? <p className="text-sm text-slate-600">{diff.error}</p> : <>
        <p className="m-0 text-xs mono">v1 root {diff.root_v1.slice(0, 16)}… · v2 root {diff.root_v2.slice(0, 16)}…</p>
        <p className="text-sm">{diff.changed.length} changed · {diff.added.length} added · {diff.removed.length} removed rows</p>
        <div className="max-h-72 overflow-auto"><table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th>Item</th><th>Change</th></tr></thead><tbody>
          {diff.added.map((a: any) => <tr key={'a' + a.item} className="border-t border-slate-100"><td className="py-1">{a.item}</td><td className="text-orange-800">added: {a.description.slice(0, 60)} ({inr(a.amount)})</td></tr>)}
          {diff.changed.map((c: any) => <tr key={c.item} className="border-t border-slate-100"><td className="py-1">{c.item}</td><td>{Object.entries<any>(c.fields).map(([k, [a, b]]) => `${k}: ${typeof a === 'number' ? a.toLocaleString('en-IN') : a} → ${typeof b === 'number' ? b.toLocaleString('en-IN') : b}`).join('; ')}</td></tr>)}
        </tbody></table></div></>}
    </Card>
    <Card title={`Append-only ledger ${led ? (led.valid ? '– chain valid ✓' : '– CHAIN BROKEN at #' + led.first_invalid_seq) : ''}`}>
      <p className="m-0 mb-2 mono text-[11px] text-slate-600">entry_hash = SHA-256(prev_hash ‖ root ‖ timestamp ‖ actor)</p>
      <div className="max-h-72 overflow-auto"><table className="w-full text-xs"><tbody>{led?.entries.slice().reverse().slice(0, 25).map((e: any) => <tr key={e.seq} className="border-t border-slate-100"><td className="py-1 pr-2">#{e.seq}</td><td className="pr-2">{e.label}</td><td className="pr-2">{e.actor}</td><td className="mono">{e.entry_hash.slice(0, 14)}…</td></tr>)}</tbody></table></div>
    </Card>
  </div>
}

function Benchmark() {
  const [b, setB] = useState<any>()
  const [err, setErr] = useState('')
  useEffect(() => {E.benchmark().then(setB).catch(e => setErr(e.message))}, [])
  if (err) return <Card><p className="m-0 text-sm">{err}</p></Card>
  if (!b) return <Card><p className="m-0 text-sm">Loading benchmark…</p></Card>
  const o = b.held_out.overall
  const f = (x: number | null) => x == null ? '—' : x.toFixed(3)
  return <div className="grid gap-5">
    <div role="note" className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"><strong>{b.notice}</strong> Thresholds tuned on train seed {b.train_seeds.join(', ')}; reported on held-out seeds {b.held_out_seeds[0]}–{b.held_out_seeds[b.held_out_seeds.length - 1]}. The generator and the checks were built by the same team, so treat these as consistency checks, not field accuracy.</div>
    <div className="grid gap-5 md:grid-cols-4">
      {[['Precision', f(o.precision), 'target ≥ 0.80'], ['Recall', f(o.recall), 'target ≥ 0.90'], ['F1', f(o.f1), ''], ['Max false positives on a clean pack', String(b.held_out.clean_fp_max), 'target ≤ 2']].map(([k, v, t]) =>
        <Card key={k}><div className="text-xs font-semibold text-slate-600">{k}</div><div className="text-3xl font-black">{v}</div><div className="text-xs text-slate-500">{t}</div></Card>)}
    </div>
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Per rule (held-out)"><div className="max-h-[480px] overflow-auto"><table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th>Rule</th><th>TP</th><th>FP</th><th>FN</th><th>P</th><th>R</th><th>F1</th></tr></thead>
        <tbody>{Object.entries<any>(b.held_out.per_rule).map(([k, v]) => <tr key={k} className="border-t border-slate-100"><td className="py-1">{k}</td><td>{v.tp}</td><td>{v.fp}</td><td>{v.fn}</td><td>{f(v.precision)}</td><td>{f(v.recall)}</td><td>{f(v.f1)}</td></tr>)}</tbody></table></div></Card>
      <div className="grid gap-5">
        <Card title="Review priority index by profile"><table className="w-full text-sm"><tbody>{Object.entries<any>(b.held_out.ari).map(([k, v]) => <tr key={k}><td className="py-1 font-semibold">{k}</td><td>mean {v.mean}</td><td>range {v.min}–{v.max}</td></tr>)}</tbody></table>
          <p className="m-0 mt-2 text-xs">Ordering clean &lt; moderate &lt; heavy on every seed: <strong>{String(b.held_out.ari_ordering_holds)}</strong></p></Card>
        <Card title="Ablations & robustness"><ul className="m-0 space-y-1 pl-4 text-sm">
          <li>Rate tests combined with OR: P {f(b.ablation_rate_or.overall.precision)} / R {f(b.ablation_rate_or.overall.recall)} (default AND: P {f(o.precision)} / R {f(o.recall)})</li>
          <li>+ LLM extraction (offline faithful mock): F1 {f(b.ablation_llm_extraction.overall.f1)}</li>
          <li>Hallucinating mock LLM: {b.hallucination_test.llm_facts_accepted} invented facts accepted, {b.hallucination_test.rejected_candidates} quarantined</li>
          <li>Mean runtime per pack: {b.held_out.runtime_s.mean} s · grounding acceptance {b.held_out.grounding_acceptance_mean}</li></ul></Card>
      </div>
    </div>
  </div>
}

function HowItWorks({close}: {close: () => void}) {
  useEffect(() => {const k = (e: KeyboardEvent) => e.key === 'Escape' && close(); addEventListener('keydown', k); return () => removeEventListener('keydown', k)}, [])
  const items: [string, string][] = [
    ['1. Read every document', 'Each file is classified by role – Schedule B, DPR report, plan & profile, GAD, cost estimate, TCS schedule – and read page by page. Table rows are rebuilt from word positions; drawings are read from their text labels and title blocks; workbooks row by row. Scanned pages need OCR.'],
    ['2. Extract technical records', 'Structures (type, chainage, span arrangement, vertical clearance, length), horizontal curves (radius, design speed, superelevation), gradients and TCS stretches. Each record keeps the document, page or sheet-row and the exact quoted text.'],
    ['3. Build the structure register', 'Mentions of the same type within ±60 m are the same structure; Schedule B rows are the anchors. A document from which fewer than three structures were read is never checked for omissions, so a parsing failure cannot create observations.'],
    ['4. Check consistency', 'Missing from a document (Critical when missing from Schedule B, the contractual scope); chainage differs (> 5 m Minor, > 20 m Major); span arrangement or clearance differs; summary counts disagree with the lists; TCS stretches leave gaps or overlap.'],
    ['5. Check requirements', "Vertical clearance against Schedule B (else IRC:SP:84); curve radius against R = V²/127(e + f) with e = 7 %, f = 0.15; curve design speed against the project design speed; superelevation ≤ 7 %; gradient against ruling 2.5 % / limiting 3.3 %. Code values are marked VERIFY until confirmed against the current edition."],
    ['6. Core DPR checks', 'Estimate arithmetic (amount = quantity × rate, totals, percentage lines), facts that disagree between documents, duplicate or overlapping items, required DPR chapters, cited code editions, BOQ quantities against the TCS geometry.'],
    ['7. Observations', 'Severity: Critical (affects approval), Major, Minor, Advisory. Each observation states the value found, the requirement, the clause or schedule relied on and a suggested compliance action, and is marked machine-generated for the officer\'s review.'],
    ['8. Officer decides', 'Accept, Not accept or Refer to a domain expert, each with a reason. Decisions are recorded in every export and adjust how strongly a rule counts: c = (2 + confirmed)/(4 + reviewed).'],
    ['Grounding', 'An LLM may optionally help extract facts from synthetic material; a fact is used only if its quote is found on the cited page. Real and uploaded data are never sent to an external service.'],
    ['Tamper evidence', 'Every page and estimate row is hashed into a Merkle tree; any later edit is detected and localised to the row.'],
  ]
  return <div role="dialog" aria-modal="true" aria-labelledby="how-title" className="fixed inset-0 z-50 grid place-items-center bg-slate-900/60 p-4" onClick={close}>
    <div className="max-h-[90vh] w-full max-w-3xl overflow-auto rounded-xl bg-white p-6 shadow-xl" onClick={e => e.stopPropagation()}>
      <div className="mb-3 flex items-center justify-between"><h2 id="how-title" className="m-0 text-xl font-black">How RAKSHAK works</h2><button className={secondary} onClick={close} autoFocus>Close</button></div>
      <p className="mt-0 text-sm text-slate-700">Deterministic and offline: the same pack always gives the same observations. Nothing is asserted that is not printed in the submitted documents.</p>
      <dl className="m-0 space-y-3">{items.map(([k, v]) => <div key={k}><dt className="text-sm font-bold">{k}</dt><dd className="m-0 text-sm text-slate-700">{v}</dd></div>)}</dl>
    </div>
  </div>
}

const CELL_STYLE: Record<string, string> = {ok: 'bg-emerald-50 text-emerald-900', differs: 'bg-orange-100 text-orange-950 font-semibold', missing: 'bg-rose-100 text-rose-900 font-semibold', 'n/a': 'bg-slate-50 text-slate-400'}

function Register({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const reg = run.technical?.register
  const [only, setOnly] = useState(true)
  const [sel, setSel] = useState<{key: string; role: string; cell: RegCell}>()
  const [type, setType] = useState('ALL')
  if (!reg || !reg.rows.length) return <Card><p className="m-0 text-sm text-slate-600">No structure lists were found in this pack. Upload Schedule B, the DPR structure chapter, plan &amp; profile drawings, GADs or the structure estimate.</p></Card>
  const types = ['ALL', ...Array.from(new Set(reg.rows.map(r => r.type)))]
  const rows = reg.rows.filter(r => (!only || r.findings.length) && (type === 'ALL' || r.type === type))
  return <div className="space-y-4">
    <Card title="Structure register – every structure, every document">
      <p className="mt-0 text-sm text-slate-700">Each row is one physical structure, matched by type and chainage (±60 m for culverts, up to ±150 m for large structures) across the documents. Green: the document agrees. Orange: it states a different chainage, span or clearance. Red: the structure is not in that document. Click a cell to see the source; click a row's observation to open it.</p>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={only} onChange={e => setOnly(e.target.checked)} data-testid="only-issues" />Only structures with observations ({reg.summary.with_observations} of {reg.summary.structures})</label>
        <label className="ml-4 flex items-center gap-2">Type <select value={type} onChange={e => setType(e.target.value)} className="rounded border border-slate-300 px-2 py-1">{types.map(t => <option key={t}>{t}</option>)}</select></label>
      </div>
      <div className="overflow-x-auto"><table className="w-full border-collapse text-xs" data-testid="register">
        <thead><tr className="bg-slate-100 text-left">
          <th className="border border-slate-200 p-2">Structure</th><th className="border border-slate-200 p-2">Chainage</th>
          {reg.roles.map(r => <th key={r.key} className="border border-slate-200 p-2">{r.label}</th>)}<th className="border border-slate-200 p-2">Observations</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.key}>
          <td className="border border-slate-200 p-2 font-semibold">{r.type}</td><td className="border border-slate-200 p-2 mono">{r.chainage}</td>
          {reg.roles.map(role => {const c = r.cells[role.key] || {status: 'n/a'}
            return <td key={role.key} className={`cursor-pointer border border-slate-200 p-2 ${CELL_STYLE[c.status]} ${sel?.key === r.key && sel.role === role.key ? 'outline outline-2 outline-sky-600' : ''}`}
              onClick={() => c.source && setSel({key: r.key, role: role.key, cell: c})} title={c.source?.quote || ''}>
              {c.status === 'missing' ? 'not found' : c.status === 'n/a' ? '—' : <><span className="mono">{c.chainage}</span>{c.shift_m ? <span className="ml-1 rounded bg-orange-100 px-1 text-[10px] font-bold text-orange-900" title="On a stretch with a systematic chainage offset; compared at the corrected chainage">{c.shift_m > 0 ? '+' : ''}{c.shift_m} m shift</span> : null}{c.method === 'ai' && <span className="ml-1 rounded bg-violet-100 px-1 text-[10px] font-bold text-violet-800" title="Read by AI assist; every value checked against the row">AI</span>}<br/>{c.span}{c.clearance ? ` · VC ${c.clearance.toFixed(2)}` : ''}</>}</td>})}
          <td className="border border-slate-200 p-2">{r.findings.map(id => {const f = run.findings.find(x => x.finding_id === id)
            return f ? <button key={id} onClick={() => openFinding(id)} className="mb-1 block w-full cursor-pointer rounded border border-slate-200 bg-white px-2 py-1 text-left hover:border-sky-500"><Sev s={f.severity} /> <span className="text-[11px]">{f.title.slice(0, 70)}</span></button> : null})}</td>
        </tr>)}</tbody></table></div>
      {!rows.length && <p className="text-sm text-slate-600">All structures agree across the documents.</p>}
    </Card>
    {sel?.cell.source && <Card title={`Source – ${run.technical.register.roles.find(r => r.key === sel.role)?.label}`} action={<button className={secondary} onClick={() => setSel(undefined)}>Close</button>}>
      <Evidence s={sel.cell.source} run={run} /></Card>}
    <AlignmentStrips run={run} openFinding={openFinding} />
    <Reliability run={run} />
  </div>
}

function Geometry({run, openFinding}: {run: Run; openFinding: (id: string) => void}) {
  const t = run.technical
  const byLoc = (rid: string, loc: string) => run.findings.filter(f => f.rule_id.startsWith(rid) && f.location === loc)
  const curves = (t?.curves || []).filter((c: any) => c.role !== 'plan_profile')
  const drawn: Record<string, any> = Object.fromEntries((t?.curves || []).filter((c: any) => c.role === 'plan_profile').map((c: any) => [c.curve_id, c]))
  const ch = (m?: number | null) => m == null ? '—' : `${Math.floor(m / 1000)}+${String(Math.round(m % 1000)).padStart(3, '0')}`
  const obsBtn = (fs: EFinding[]) => fs.map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} className="mr-1 cursor-pointer border-0 bg-transparent p-0"><Sev s={f.severity} /></button>)
  return <div className="grid gap-5 lg:grid-cols-2">
    <Card title={`Horizontal curves (${curves.length})`} className="lg:col-span-2">
      {curves.length ? <div className="max-h-[480px] overflow-auto"><table className="w-full text-xs"><thead className="sticky top-0 bg-white"><tr className="text-left text-slate-600"><th className="p-1">Curve</th><th>Chainage</th><th>Radius (report)</th><th>Radius (drawing)</th><th>Design speed</th><th>Min. radius for V</th><th>e (%)</th><th>e required</th><th>Transition (m)</th><th>Ls required</th><th>Observations</th></tr></thead>
        <tbody>{curves.map((c: any) => {const v = c.design_speed_kmph; const rmin = v ? Math.ceil(v * v / (127 * 0.22) / 5) * 5 : null; const ev = (run.meta.curve_eval || {})[c.curve_id] || {}
          const fs = run.findings.filter(f => (f.rule_id.startsWith('TS-CURVE') || f.rule_id === 'TS-TRANSITION' || f.rule_id.startsWith('TS-SUPERELEV')) && f.location === c.curve_id)
          return <tr key={c.curve_id + c.source.document} className={`border-t border-slate-100 ${fs.length ? 'bg-orange-50' : ''}`}><td className="p-1 font-semibold">{c.curve_id}</td><td className="mono">{ch(c.chainage_m)}</td><td>{c.radius_m}</td><td>{drawn[c.curve_id]?.radius_m ?? '—'}</td><td>{v ?? '—'}</td><td>{rmin ?? '—'}</td>
            <td>{c.superelevation_pct ?? '—'}</td><td>{ev.e_req != null ? `${ev.e_req} (cap ${ev.e_cap})` : '—'}</td><td>{c.transition_m ?? '—'}</td><td>{c.transition_m ? ev.ls_req ?? '—' : '—'}</td><td>{obsBtn(fs)}</td></tr>})}</tbody></table></div>
        : <p className="text-sm text-slate-600">No curve table found.</p>}
      <p className="m-0 mt-2 text-xs text-slate-600">Minimum radius R = V² / 127(e + f), e = 7 %, f = 0.15. Superelevation required V²/225R, capped at 7 % below the 400 m desirable minimum radius and 5 % above it (IRC:SP:84 cl. 2.9.3). Transition Ls ≥ max(0.0215V³/CR, 2.7V²/R). All values VERIFY in the rule pack.</p>
    </Card>
    <VerticalCurves run={run} openFinding={openFinding} />
    <Card title={`Vertical gradients (${t?.gradients?.length || 0})`}>
      {t?.gradients?.length ? <table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th className="p-1">From</th><th>To</th><th>Gradient</th><th></th></tr></thead>
        <tbody>{t.gradients.map((g: any) => {const fs = byLoc('TS-GRADIENT', `${Math.trunc(g.from_m)}-${Math.trunc(g.to_m)}`)
          return <tr key={g.from_m} className={`border-t border-slate-100 ${fs.length ? 'bg-orange-50' : ''}`}><td className="p-1 mono">{ch(g.from_m)}</td><td className="mono">{ch(g.to_m)}</td><td>{g.gradient_pct > 0 ? '+' : ''}{g.gradient_pct.toFixed(2)} %</td><td>{obsBtn(fs)}</td></tr>})}</tbody></table>
        : <p className="text-sm text-slate-600">No gradient table found.</p>}
      <p className="m-0 mt-2 text-xs text-slate-600">Ruling 2.5 %, limiting 3.3 % (plain / rolling; VERIFY).</p>
    </Card>
    <Card title="Typical cross-section schedule">
      {t?.tcs_segments?.length ? <table className="w-full text-xs"><thead><tr className="text-left text-slate-600"><th className="p-1">Document</th><th>From</th><th>To</th><th>TCS</th></tr></thead>
        <tbody>{t.tcs_segments.map((s: any, i: number) => <tr key={i} className="border-t border-slate-100"><td className="p-1">{s.source.document}</td><td className="mono">{ch(s.from_m)}</td><td className="mono">{ch(s.to_m)}</td><td>{s.tcs_type}</td></tr>)}</tbody></table>
        : <p className="text-sm text-slate-600">No TCS schedule found.</p>}
      <div className="mt-2">{run.findings.filter(f => f.rule_id === 'TS-TCS-COVERAGE').map(f => <button key={f.finding_id} onClick={() => openFinding(f.finding_id)} className="mb-1 block w-full cursor-pointer rounded border border-slate-200 bg-white px-2 py-1 text-left text-xs hover:border-sky-500"><Sev s={f.severity} /> {f.title}</button>)}</div>
    </Card>
  </div>
}
