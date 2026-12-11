import {api} from './api'
export type Src = {document: string; page?: number | null; sheet?: string | null; row?: number | null; cell?: string | null; quote?: string | null; provenance: string}
export type EFinding = {finding_id: string; rule_id: string; check: string; title: string; explanation: string; formula: string; severity: 'CRITICAL'|'MAJOR'|'MINOR'|'ADVISORY'
  severity_weight: number; confidence: number; base_confidence: number; exposure_inr?: number | null; line_key?: string | null; evidence: Src[]; cag_failure_mode?: string | null
  provenance: string[]; uses_synthetic: boolean; data: Record<string, any>; priority: number; location: string; review_note: string}
export type Decision = {finding_id: string; rule_id: string; decision: string; reason: string; reviewer: string; at: string}
export type Run = {run_id: string; pack_key: string; project: {id: string; name: string; dpr_id?: string; provenance: string; milestone_date?: string; boq_lines: number; sanctioned_boq_lines: number; change_orders: number; facts: number; citations: number; tenders: number}
  documents: {name: string; kind: string; pages: number; sha256: string; provenance: string; parse_error?: string | null}[]
  mode: string; llm: any; grounding: {candidates: number; accepted: number; rejected: number; acceptance_rate: number | null; by_method: Record<string, number>}
  rejected_extractions: any[]; facts: any[]; ari: number; ari_note: string; exposure_inr: number
  contributors: {finding_id: string; rule_id: string; title: string; s: number; c: number; factor: number}[]
  by_severity: Record<string, number>; by_cag_mode: Record<string, number>; findings: EFinding[]; check_errors: Record<string, string>
  meta: Record<string, any>; merkle: Record<string, {root: string; leaves: number; sha256?: string}>; graph: {nodes: any[]; edges: any[]}
  timings: Record<string, number>; synthetic_notice?: string | null; decisions: Decision[]; modules: string[]
  ai: {status: string; ai_records: number; row_recovery: null | {error?: string; candidates?: number; accepted?: number; rejected?: number; rejected_rows?: {row: string; reason: string; document?: string}[]}}
  memo: {text: string; by: string; note: string | null}
  technical: {structures: number; curves: any[]; gradients: any[]; tcs_segments: any[]; roles: Record<string, string>
    vertical_curves?: any[]; k_table?: any[]; geometry_checked?: any; truth?: any; alignment?: any; risk?: any
    register: {roles: {key: string; label: string}[]; rows: RegRow[]; summary: {structures: number; consistent: number; with_observations: number}}}}
export type RegCell = {status: 'ok' | 'differs' | 'missing' | 'n/a'; method?: string; chainage?: string; span?: string; clearance?: number | null; dev_m?: number; shift_m?: number; source?: Src}
export type RegRow = {key: string; type: string; stype: string; chainage: string; chainage_m: number; cells: Record<string, RegCell>; findings: string[]}
export type Pack = {key: string; provenance: string; name: string; description: string}
export const E = {
  packs: () => api<{packs: Pack[]; llm_mode_available: boolean}>('/engine/packs'),
  run: (pack: string, use_llm = false, modules?: string[]) => api<Run>('/engine/runs', {method: 'POST', body: JSON.stringify({pack, use_llm, modules})}),
  decide: (run: string, fid: string, decision: string, reason: string) =>
    api<{decision: Decision; rule_history: {confirmed: number; reviewed: number}}>(`/engine/runs/${run}/findings/${fid}/decision`, {method: 'POST', body: JSON.stringify({decision, reason})}),
  tamper: (run: string) => api<any>(`/engine/runs/${run}/tamper`, {method: 'POST'}),
  diff: (run: string) => api<any>(`/engine/runs/${run}/diff`),
  ledger: () => api<any>('/engine/ledger'),
  parseRule: (text: string) => api<{rule: any}>('/engine/rules/parse', {method: 'POST', body: JSON.stringify({text})}),
  applyRule: (run: string, text: string) => api<Run>(`/engine/runs/${run}/rules`, {method: 'POST', body: JSON.stringify({text})}),
  benchmark: () => api<any>('/engine/benchmark'),
  rows: (run: string, s: Src) => api<{rows: {row: number; text: string; cited: boolean}[]}>(`/engine/runs/${run}/source?` + new URLSearchParams({document: s.document, sheet: s.sheet || '', row: String(s.row)})),
}
export async function upload(files: File[], financial = false): Promise<Run> {
  const fd = new FormData()
  files.forEach(f => fd.append('files', f))
  const r = await fetch('/api/engine/upload' + (financial ? '?financial=true' : ''), {method: 'POST', body: fd, headers: {'X-Rakshak-User': localStorage.getItem('rakshak-role') || 'reviewer'}})
  if (!r.ok) {const e = await r.json().catch(() => ({})); throw new Error(e.detail?.message || `Upload failed (${r.status})`)}
  return r.json()
}
export const inr = (v?: number | null) => v == null ? '—' : '₹' + new Intl.NumberFormat('en-IN', {maximumFractionDigits: 0}).format(v)
export const crore = (v?: number | null) => v == null ? '—' : Math.abs(v) < 1e7 ? inr(v) : '₹' + new Intl.NumberFormat('en-IN', {maximumFractionDigits: 2}).format(v / 1e7) + ' Cr'
export const SEV: Record<string, {color: string; bg: string; icon: string; label: string}> = {
  CRITICAL: {color: '#a2191f', bg: '#ffd7d9', icon: '■', label: 'Critical'},
  MAJOR: {color: '#8a3800', bg: '#ffd9be', icon: '▲', label: 'Major'},
  MINOR: {color: '#684e00', bg: '#fcf4d6', icon: '◆', label: 'Minor'},
  ADVISORY: {color: '#393939', bg: '#e0e0e0', icon: '○', label: 'Advisory'},
}
export const CAG: Record<string, string> = {
  'CAG-DPR-CREDIBILITY': 'No credible DPR / cost-benefit analysis', 'CAG-DUE-DILIGENCE': 'DPR not appraised with due diligence',
  'CAG-MISSING-BCR': 'Missing Benefit-Cost Ratio', 'CAG-INELIGIBLE-CHARGE': 'Ineligible items charged', 'CAG-COST-ESCALATION': 'Cost escalation vs sanction',
  'CAG-AWARD-INTEGRITY': 'Award / bidder integrity', 'ESTIMATE-QUALITY': 'Estimate quality (tool category)',
}
export function srcLabel(s: Src) {
  return [s.document, s.page ? `p.${s.page}` : '', s.sheet ? `sheet '${s.sheet}'` : '', s.row ? `row ${s.row}` : '', s.cell && !s.row ? s.cell : ''].filter(Boolean).join(' · ')
}
