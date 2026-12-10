import { useMemo, useRef, useState, type RefObject } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Bar, BarChart, CartesianGrid, Cell, ErrorBar, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import './results.css';

type Page = 'overview' | 'targeting' | 'groups' | 'sensitivities';
type Stat = { scenario_id: string; mean: number | null; min: number | null; max: number | null; std: number | null; n_runs: number; basis: string };
type Overview = { run_label: string | null; basis_requested: string; basis_used: string | null; n_runs: number; metrics: Record<string, Stat[]>; table: Record<string, number | null>[]; headlines: string[]; source_file: string; population_sha256: string | null; s3_mechanics:{gap_multiple:number|null;consumed_share:number|null;remaining_shortfall_share:number|null;gap_reduction_per_mad:number|null} };
type TablePayload = { table: Record<string, number | string | null>[]; source_file: string | null; ranges?: Record<string, Stat[]>; best_scenario?: Record<string, string> };
type GroupPayload = { dimension: string; metric: string; basis_used: string | null; rows: { subgroup_value: string; scenario_id: string; mean: number | null; low_sample: boolean; basis: string }[]; source_file: string };
type Provenance = { metric: string; run_label: string | null; weighting_basis: string | null; replication_count: number; population_sha256: string | null; config_status: string; source_file: string };

const colors: Record<string, string> = { S0: '#72808a', S1: '#007c78', S2: '#d38431', S3: '#7456a8' };
const metrics = ['poverty_headcount', 'poverty_gap', 'gini', 'mean_equiv_consumption'];
const dimensions = ['urban_rural', 'region', 'household_size_group', 'has_children', 'eligible_baseline'];

async function api<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(body?.detail ?? `Erreur API (${response.status})`);
  }
  return response.json() as Promise<T>;
}

function fr(value: number | null | undefined, digits = 2, percent = false): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const output = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(percent ? value * 100 : value);
  return percent ? `${output} %` : output;
}

function quoteCSV(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value);
  return `"${text.replaceAll('"', '""')}"`;
}

function downloadCSV(rows: Record<string, unknown>[], filename: string) {
  if (!rows.length) return;
  const firstRow = rows[0];
  if (!firstRow) return;
  const columns = Object.keys(firstRow);
  const csv = [columns.map(quoteCSV).join(';'), ...rows.map((row) => columns.map((key) => quoteCSV(row[key])).join(';'))].join('\r\n');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\ufeff', csv], { type: 'text/csv;charset=utf-8' }));
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function exportChart(container: HTMLElement | null, format: 'svg' | 'png') {
  const svg = container?.querySelector('svg');
  if (!svg) return;
  const source = new XMLSerializer().serializeToString(svg.cloneNode(true) as SVGElement);
  if (format === 'svg') {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml;charset=utf-8' }));
    link.download = 'graphique.svg';
    link.click();
    URL.revokeObjectURL(link.href);
    return;
  }
  const image = new Image();
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml;charset=utf-8' }));
  image.src = url;
  await new Promise<void>((resolve, reject) => { image.onload = () => resolve(); image.onerror = () => reject(new Error('Export du graphique impossible.')); });
  const canvas = document.createElement('canvas');
  canvas.width = svg.viewBox.baseVal.width || svg.clientWidth;
  canvas.height = svg.viewBox.baseVal.height || svg.clientHeight;
  canvas.getContext('2d')?.drawImage(image, 0, 0);
  URL.revokeObjectURL(url);
  const png = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'));
  if (png) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(png);
    link.download = 'graphique.png';
    link.click();
    URL.revokeObjectURL(link.href);
  }
}

function ChartTools({ chartRef, rows, filename }: { chartRef: RefObject<HTMLDivElement | null>; rows: Record<string, unknown>[]; filename: string }) {
  const { t } = useTranslation();
  return <div className="chart-tools">
    <button onClick={() => downloadCSV(rows, filename)}>{t('exportCsv')}</button>
    <button onClick={() => void exportChart(chartRef.current, 'svg')}>SVG</button>
    <button onClick={() => void exportChart(chartRef.current, 'png')}>PNG</button>
    <button onClick={() => void chartRef.current?.requestFullscreen()} aria-label={t('fullscreen')}>⛶</button>
  </div>;
}

function ProvenancePopover({ metric, basis }: { metric: string; basis: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ['provenance', metric, basis], queryFn: () => api<Provenance>(`/api/provenance?metric=${encodeURIComponent(metric)}&basis=${encodeURIComponent(basis)}`), enabled: open });
  const p = query.data;
  return <details className="provenance" onToggle={(event) => setOpen((event.currentTarget as HTMLDetailsElement).open)}>
    <summary>{t('origin')}</summary>
    {query.isLoading && <p>{t('loading')}</p>}
    {query.error && <p role="alert">{query.error.message}</p>}
    {p && <dl><dt>{t('metric')}</dt><dd>{p.metric}</dd><dt>{t('run')}</dt><dd>{p.run_label ?? '—'}</dd><dt>{t('basis')}</dt><dd>{p.weighting_basis ?? '—'}</dd><dt>{t('replications')}</dt><dd>{p.replication_count}</dd><dt>SHA-256</dt><dd>{p.population_sha256?.slice(0, 12) ?? '—'}</dd><dt>{t('configStatus')}</dt><dd>{p.config_status}</dd><dt>{t('source')}</dt><dd>{p.source_file}</dd></dl>}
  </details>;
}

function ScenarioChart({ title, metric, values, basis }: { title: string; metric: string; values: Stat[]; basis: string }) {
  const { t } = useTranslation();
  const [showPoints,setShowPoints]=useState(false);
  const replications=useQuery({queryKey:['replications',metric,basis],queryFn:()=>api<{rows:{run_id:string;scenario_id:string;value:number}[]}>(`/api/results/metrics/${encodeURIComponent(metric)}/replications?basis=${encodeURIComponent(basis)}`),enabled:showPoints});
  const chartRef = useMemo(() => ({ current: null as HTMLDivElement | null }), []);
  const data = values.map((row) => ({ ...row, range:[Math.max(0,(row.mean??0)-(row.min??0)),Math.max(0,(row.max??0)-(row.mean??0))] as [number,number], label: `${row.scenario_id} · ${t(row.scenario_id)}`, fill: colors[row.scenario_id] ?? colors.S0 }));
  const percent = metric === 'poverty_headcount';
  const exportRows = data.map((row) => ({ scenario_id: row.scenario_id, mean: row.mean, min: row.min, max: row.max, n_runs: row.n_runs, basis: row.basis }));
  return <section className="result-card">
    <div className="result-card-heading"><div><h2>{title}</h2><p>{basis} · moyenne et étendue min–max sur les réplications</p></div><ProvenancePopover metric={metric} basis={basis} /></div>
    <ChartTools chartRef={chartRef} rows={exportRows} filename={`${metric}.csv`} /><button className="points-toggle" aria-pressed={showPoints} onClick={()=>setShowPoints(value=>!value)}>{showPoints?t('hidePoints'):t('showPoints')}</button>
    {showPoints&&replications.data?<div className="chart-frame" ref={chartRef} role="img" aria-label={t('replicationPoints')}><ResponsiveContainer width="100%" height={250}><ScatterChart><CartesianGrid stroke="var(--border)" strokeDasharray="3 4"/><XAxis type="category" dataKey="scenario_id" name={t('scenario')} tick={{fill:'var(--muted)',fontSize:11}}/><YAxis type="number" dataKey="value" name={title} tick={{fill:'var(--muted)',fontSize:10}} tickFormatter={(value:number)=>fr(value,2,percent)}/><Tooltip formatter={(value)=>fr(Number(value),4,percent)} labelFormatter={(label)=>`${String(label)} · ${t(String(label))}`}/>{['S0','S1','S2','S3'].map(scenario=><Scatter key={scenario} data={replications.data?.rows.filter(row=>row.scenario_id===scenario)} fill={colors[scenario]} name={scenario}/>)}</ScatterChart></ResponsiveContainer></div>:<div className="chart-frame" ref={chartRef} role="img" aria-label={`${title}, ${data.map((row) => `${row.scenario_id} : ${fr(row.mean, 2, percent)}`).join('; ')}`}>
      <ResponsiveContainer width="100%" height={280}><BarChart data={data} margin={{ top: 10, right: 10, left: 0, bottom: 10 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4" />
        <XAxis dataKey="scenario_id" tick={{ fill: 'var(--muted)', fontSize: 11 }} axisLine={false} tickLine={false} />
        <YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }} axisLine={false} tickLine={false} tickFormatter={(value: number) => fr(value, 2, percent)} width={72} />
        <Tooltip formatter={(value) => fr(Number(value), 4, percent)} labelFormatter={(label) => `${String(label)} · ${t(String(label))}`} />
        <Bar dataKey="mean" name={t('mean')} radius={[5, 5, 0, 0]}>{data.map((row) => <Cell key={row.scenario_id} fill={row.fill} />)}<ErrorBar dataKey="range" direction="y" width={4} strokeWidth={1.5}/></Bar>
      </BarChart></ResponsiveContainer>
    </div>}
    <div className="range-list">{data.map((row) => <div key={row.scenario_id}><span className="scenario-swatch" style={{ backgroundColor: row.fill }} /><strong>{row.scenario_id}</strong><span>{fr(row.min, 4, percent)} – {fr(row.max, 4, percent)}</span><small>n={row.n_runs}</small></div>)}</div>
  </section>;
}

function ErrorState({ error }: { error: Error | null }) {
  const { t } = useTranslation();
  if (!error) return null;
  return <div className="result-error" role="alert"><strong>{t('dataUnavailable')}</strong><span>{error.message}</span><p>{t('errorHelp')}</p></div>;
}

export default function ResultsPage({ page, basis }: { page: Page; basis: string }) {
  const { t } = useTranslation();
  const [dimension, setDimension] = useState('region');
  const [metric, setMetric] = useState('poverty_headcount');
  const [hideSmall, setHideSmall] = useState(false);
  const groupChartRef = useRef<HTMLDivElement>(null);
  const variantChartRef = useRef<HTMLDivElement>(null);
  const overview = useQuery({ queryKey: ['overview', basis], queryFn: () => api<Overview>(`/api/results/overview?basis=${encodeURIComponent(basis)}`) });
  const targeting = useQuery({ queryKey: ['targeting', basis], queryFn: () => api<TablePayload>(`/api/results/targeting?basis=${encodeURIComponent(basis)}`), enabled: page === 'targeting' });
  const groups = useQuery({ queryKey: ['groups', dimension, metric, basis], queryFn: () => api<GroupPayload>(`/api/results/groups?dimension=${dimension}&metric=${metric}&basis=${encodeURIComponent(basis)}`), enabled: page === 'groups' });
  const variants = useQuery({ queryKey: ['variants', metric], queryFn: () => api<TablePayload>(`/api/results/variants?metric=${metric}`), enabled: page === 'sensitivities' });
  const title = page === 'overview' ? t('overview') : t(page);
  const headlineStats = overview.data?.metrics.poverty_headcount ?? [];
  const s0 = headlineStats.find((row) => row.scenario_id === 'S0')?.mean ?? null;
  const s3 = headlineStats.find((row) => row.scenario_id === 'S3')?.mean ?? null;
  const shownGroups = (groups.data?.rows ?? []).filter((row) => !hideSmall || !row.low_sample);
  const groupChartRows = useMemo(() => {
    const byGroup = new Map<string, Record<string, string | number | null>>();
    for (const row of shownGroups) {
      const item = byGroup.get(row.subgroup_value) ?? { subgroup_value: row.subgroup_value };
      item[row.scenario_id] = row.mean;
      byGroup.set(row.subgroup_value, item);
    }
    return [...byGroup.values()];
  }, [shownGroups]);

  return <div className="results-page">
    <div className="page-heading"><div><div className="eyebrow">{t('resultsEyebrow')} · {overview.data?.run_label ?? t('publishedResults')}</div><h1>{title}</h1><p>{t('resultsDescription')}</p></div>
      <div className="results-meta"><span>{t('basis')}: <strong>{overview.data?.basis_used ?? basis}</strong></span><span>{overview.data?.n_runs ?? '—'} {t('replications')}</span></div>
    </div>
    <ErrorState error={overview.error as Error | null} />

    {page === 'overview' && <>
      {overview.data && <>
        <section className="kpi-grid" aria-label={t('headlineIndicators')}>
          {headlineStats.map((row) => <article key={row.scenario_id} className={`kpi-card ${row.scenario_id === 'S3' && s3 === s0 ? 'kpi-neutral' : ''}`}>
            <span>{row.scenario_id} · {t(row.scenario_id)}</span><strong>{fr(row.mean, 2, true)}</strong><small>{t('povertyRate')} · {t('replications')}: {row.n_runs}</small><div>{fr(row.min, 2, true)} – {fr(row.max, 2, true)}</div>
            <ProvenancePopover metric="poverty_headcount" basis={basis} />
          </article>)}
        </section>
        {overview.data.headlines.some((line) => line.includes('S3')) && <aside className="s3-callout"><span aria-hidden="true">↗</span><div><strong>{t('s3Finding')}</strong>{overview.data.headlines.filter((line) => line.includes('S3')).map((line) => <p key={line}>{line.replaceAll('**', '')}</p>)}<small>{t('s3Arithmetic', {gap:fr(overview.data.s3_mechanics.gap_multiple,2),share:fr(overview.data.s3_mechanics.consumed_share,2),remaining:fr(overview.data.s3_mechanics.remaining_shortfall_share,0,true),efficiency:fr(overview.data.s3_mechanics.gap_reduction_per_mad,4)})}</small></div></aside>}
        <div className="results-chart-grid">{metrics.map((key) => <ScenarioChart key={key} title={t(key)} metric={key} values={overview.data?.metrics[key] ?? []} basis={basis} />)}</div>
      </>}
    </>}

    {page === 'targeting' && <>
      <ErrorState error={targeting.error as Error | null} />
      {targeting.data && <div className="result-card"><div className="result-card-heading"><div><h2>{t('targetingTable')}</h2><p>{t('targetingDescription')}</p></div><ProvenancePopover metric="budget_utilization" basis={basis} /></div>
        <div className="table-scroll"><table><thead><tr><th>{t('scenario')}</th>{Object.keys(targeting.data.table[0] ?? {}).filter((key) => key !== 'scenario_id').map((key) => <th key={key}>{t(key)}</th>)}</tr></thead><tbody>{targeting.data.table.map((row) => <tr key={String(row.scenario_id)}><th>{row.scenario_id} · {t(String(row.scenario_id))}</th>{Object.entries(row).filter(([key]) => key !== 'scenario_id').map(([key, value]) => <td key={key}>{fr(typeof value === 'number' ? value : null, key.includes('count') ? 0 : 4, key.includes('coverage') || key.includes('error') || key.includes('utilization'))}</td>)}</tr>)}</tbody></table></div>
        <div className="results-chart-grid compact">{['budget_utilization', 'poverty_gap_reduction_per_mad'].map((key) => <ScenarioChart key={key} title={t(key)} metric={key} values={targeting.data?.ranges?.[key] ?? []} basis={basis} />)}</div>
        <p className="table-note">{t('s3BudgetNote')}</p>
      </div>}
    </>}

    {page === 'groups' && <>
      <ErrorState error={groups.error as Error | null} />
      <div className="result-card"><div className="selector-row"><label>{t('dimension')}<select value={dimension} onChange={(event) => setDimension(event.target.value)}>{dimensions.map((value) => <option key={value} value={value}>{t(value)}</option>)}</select></label><label>{t('metric')}<select value={metric} onChange={(event) => setMetric(event.target.value)}>{metrics.map((value) => <option key={value} value={value}>{t(value)}</option>)}</select></label><label className="toggle-label"><input type="checkbox" checked={hideSmall} onChange={(event) => setHideSmall(event.target.checked)} />{t('hideSmallGroups')}</label></div>
        {groups.data && <><div className="group-warning">⚠ {t('smallGroupRule')}</div><div className="result-card-heading"><div><h2>{t('groupResults')}</h2><p>{basis} · {t('meanReplications')}</p></div><ProvenancePopover metric={metric} basis={basis} /></div><ChartTools chartRef={groupChartRef} rows={shownGroups} filename="sous-groupes.csv"/><div className="chart-frame" ref={groupChartRef} role="img" aria-label={t('groupResults')}><ResponsiveContainer width="100%" height={340}><BarChart data={groupChartRows}><CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4"/><XAxis dataKey="subgroup_value" tick={{ fill: 'var(--muted)', fontSize: 10 }} interval={0} angle={-12} textAnchor="end" height={60}/><YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }}/><Tooltip/><Legend/>{['S0','S1','S2','S3'].map((sc) => <Bar key={sc} dataKey={sc} name={`${sc} · ${t(sc)}`} fill={colors[sc]} />)}</BarChart></ResponsiveContainer></div><div className="table-scroll"><table><thead><tr><th>{t('subgroup')}</th>{['S0','S1','S2','S3'].map((sc) => <th key={sc}>{sc}</th>)}</tr></thead><tbody>{groupChartRows.map((row) => { const low = shownGroups.some((item) => item.subgroup_value === row.subgroup_value && item.low_sample); return <tr key={String(row.subgroup_value)}><th>{row.subgroup_value}{low && <span className="low-sample" title={t('smallGroupRule')} aria-label={t('smallGroupRule')}> ⚠</span>}</th>{['S0','S1','S2','S3'].map((sc) => <td key={sc}>{fr(typeof row[sc] === 'number' ? row[sc] as number : null, 4)}</td>)}</tr>; })}</tbody></table></div></>}
      </div>
    </>}

    {page === 'sensitivities' && <>
      <ErrorState error={variants.error as Error | null} />
      <div className="result-card"><div className="selector-row"><label>{t('metric')}<select value={metric} onChange={(event) => setMetric(event.target.value)}>{['poverty_gap','poverty_headcount','gini'].map((value) => <option key={value} value={value}>{t(value)}</option>)}</select></label><span className="posthoc-badge">{t('postHocSensitivity')}</span></div>
        {variants.data && <><div className="result-card-heading"><div><h2>{t('variantComparison')}</h2><p>{t('variantDescription')}</p></div><ProvenancePopover metric={metric} basis={basis} /></div><ChartTools chartRef={variantChartRef} rows={variants.data.table} filename="sensibilites.csv"/><div className="chart-frame" ref={variantChartRef} role="img" aria-label={t('variantComparison')}><ResponsiveContainer width="100%" height={300}><BarChart data={variants.data.table}><CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4"/><XAxis dataKey="scenario_id" tick={{ fill:'var(--muted)', fontSize:10 }}/><YAxis tick={{ fill:'var(--muted)', fontSize:10 }}/><Tooltip/><Legend/>{Object.keys(variants.data.table[0] ?? {}).filter((key) => key !== 'scenario_id').map((key, index) => <Bar key={key} dataKey={key} fill={['#007c78','#d38431','#7456a8','#3974a8'][index % 4]} />)}</BarChart></ResponsiveContainer></div><div className="table-scroll"><table><thead><tr><th>{t('scenario')}</th>{Object.keys(variants.data.table[0] ?? {}).filter((key) => key !== 'scenario_id').map((key) => <th key={key}>{t(key)}</th>)}</tr></thead><tbody>{variants.data.table.map((row) => <tr key={String(row.scenario_id)}><th>{row.scenario_id} · {t(String(row.scenario_id))}</th>{Object.entries(row).filter(([key]) => key !== 'scenario_id').map(([key, value]) => <td key={key}>{fr(typeof value === 'number' ? value : null, 5)}</td>)}</tr>)}</tbody></table></div><p className="best-scenario">{t('bestScenario')}: {Object.entries(variants.data.best_scenario ?? {}).map(([variant, scenario]) => `${variant} : ${scenario}`).join(' · ')}</p></>}
      </div>
    </>}
  </div>;
}
