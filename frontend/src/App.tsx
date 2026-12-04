import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowDownToLine, ArrowUpRight, Bell, Boxes,
  Check, ChevronDown, ChevronLeft, ChevronRight, CircleHelp, Clock3, Cpu,
  ExternalLink, FileSearch, Gauge, HardDrive, LayoutDashboard, ListFilter,
  LoaderCircle, Menu, Network, Play, RefreshCw, Search, Server, Settings2,
  ShieldAlert, SlidersHorizontal, X,
} from 'lucide-react'
import {
  Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'
import { apiUrl, get, Job, LogEntry, Node, Page, post, Queue, Diagnostic } from './api'

type PageId = 'overview' | 'jobs' | 'nodes' | 'queues' | 'reservations' | 'diagnostics' | 'analytics' | 'logs' | 'settings'
type DashboardData = {
  health: any
  cluster: any
  overview: any
  jobs: Page<Job>
  nodes: Page<Node>
  queues: Page<Queue>
  reservations: Page<any>
  diagnostics: { items: Diagnostic[]; total: number; sources: string[] }
  resources: any
  waits: any
  alerts: Page<any>
  logs: Page<LogEntry>
}

const navigation: { id: PageId; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Cluster overview', icon: LayoutDashboard },
  { id: 'jobs', label: 'Jobs', icon: Activity },
  { id: 'nodes', label: 'Nodes', icon: Server },
  { id: 'queues', label: 'Queues', icon: ListFilter },
  { id: 'reservations', label: 'Reservations', icon: Clock3 },
  { id: 'diagnostics', label: 'Diagnostics', icon: ShieldAlert },
  { id: 'analytics', label: 'Resource analytics', icon: Gauge },
  { id: 'logs', label: 'PBS log explorer', icon: FileSearch },
]

const initialData: DashboardData = {
  health: null, cluster: null, overview: null,
  jobs: { items: [], total: 0, page: 1, page_size: 20, sources: [] },
  nodes: { items: [], total: 0, page: 1, page_size: 100, sources: [] },
  queues: { items: [], total: 0, page: 1, page_size: 100, sources: [] },
  reservations: { items: [], total: 0, page: 1, page_size: 100, sources: [] },
  diagnostics: { items: [], total: 0, sources: [] },
  resources: null, waits: null,
  alerts: { items: [], total: 0, page: 1, page_size: 100, sources: [] },
  logs: { items: [], total: 0, page: 1, page_size: 50, sources: [] },
}

const percent = (value?: number) => `${Math.round((value ?? 0) * 100)}%`
const formatDuration = (seconds?: number | null) => {
  if (seconds == null || !Number.isFinite(seconds)) return '—'
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`
  return `${(seconds / 3600).toFixed(1)}h`
}
const formatTime = (value?: string | null) => value ? new Date(value).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—'
const resourceValue = (resources: Record<string, unknown>, key: string) => String(resources?.[key] ?? '—')

export default function App() {
  const [page, setPage] = useState<PageId>('overview')
  const [data, setData] = useState<DashboardData>(initialData)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [jobState, setJobState] = useState('')
  const [jobQueue, setJobQueue] = useState('')
  const [jobPage, setJobPage] = useState(1)
  const [logPage, setLogPage] = useState(1)
  const [logSeverity, setLogSeverity] = useState('')
  const [selectedJob, setSelectedJob] = useState<Job | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)

  const loadData = useCallback(async (pageNumber = jobPage, term = search, state = jobState, severity = logSeverity, pageOfLogs = logPage, queueFilter = jobQueue) => {
    setError('')
    try {
      const query = new URLSearchParams({ page: String(pageNumber), page_size: '12' })
      if (term.trim()) query.set('search', term.trim())
      if (state) query.set('state', state)
      if (queueFilter) query.set('queue', queueFilter)
      const logQuery = new URLSearchParams({ page: String(pageOfLogs), page_size: '50' })
      if (severity) logQuery.set('severity', severity)
      if (term.trim() && page === 'logs') logQuery.set('search', term.trim())
      const values = await Promise.all([
        get<DashboardData['health']>('/api/health'),
        get<DashboardData['cluster']>('/api/cluster/status'),
        get<DashboardData['overview']>('/api/analytics/overview'),
        get<Page<Job>>(`/api/jobs?${query}`),
        get<Page<Node>>('/api/nodes?page_size=100'),
        get<Page<Queue>>('/api/queues'),
        get<Page<any>>('/api/reservations'),
        get<DashboardData['diagnostics']>('/api/diagnostics'),
        get<DashboardData['resources']>('/api/analytics/resources'),
        get<DashboardData['waits']>('/api/analytics/wait-times'),
        get<Page<any>>('/api/alerts'),
        get<Page<LogEntry>>(`/api/logs?${logQuery}`),
      ])
      setData({
        health: values[0], cluster: values[1], overview: values[2], jobs: values[3],
        nodes: values[4], queues: values[5], reservations: values[6], diagnostics: values[7],
        resources: values[8], waits: values[9], alerts: values[10], logs: values[11],
      })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load QueueLens data.')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [jobPage, jobQueue, jobState, logPage, logSeverity, page, search])

  useEffect(() => { void loadData() }, [loadData])

  const refresh = async () => {
    setRefreshing(true)
    setError('')
    try {
      await post('/api/collector/refresh')
      await loadData()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Collection failed.')
      setRefreshing(false)
    }
  }

  const currentLabel = navigation.find(item => item.id === page)?.label ?? 'Settings'
  const sources: string[] = data.health?.sources ?? []
  const isLive = sources.includes('LIVE_OPENPBS')
  const cpuTrend = data.resources?.trends?.map((row: any) => ({
    ...row,
    label: new Date(row.collected_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
  })) ?? []
  const stateCounts = useMemo(() => [
    { name: 'Running', value: data.overview?.running_jobs ?? 0, color: '#55e6bd' },
    { name: 'Queued', value: data.overview?.queued_jobs ?? 0, color: '#63a8ff' },
    { name: 'Held', value: data.overview?.held_jobs ?? 0, color: '#f5b75e' },
    { name: 'Failed', value: data.overview?.failed_jobs ?? 0, color: '#f27676' },
  ], [data.overview])

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><Activity size={19} /></div>
          <div><strong>QueueLens</strong><span>HPC intelligence</span></div>
          <button className="icon-btn sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="Close navigation"><X size={17} /></button>
        </div>
        <div className="cluster-select">
          <div className="cluster-avatar"><Boxes size={17} /></div>
          <div className="cluster-copy"><span>ACTIVE SOURCE</span><strong>{!data.health ? 'Connecting…' : isLive ? (data.cluster?.cluster_id ?? 'OpenPBS') : 'Synthetic PBS fixture'}</strong></div>
          <ChevronDown size={15} className="muted" />
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="nav-list" aria-label="Main navigation">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button key={id} onClick={() => { setPage(id); setSidebarOpen(false) }} className={`nav-item ${page === id ? 'active' : ''}`}>
              <Icon size={17} strokeWidth={1.8} /><span>{label}</span>
              {id === 'diagnostics' && data.diagnostics.total > 0 && <span className="nav-count">{data.diagnostics.total}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="source-card">
            <span className={`status-dot ${data.health?.status === 'connected' || data.health?.status === 'demo' ? 'good' : 'bad'}`} />
            <div><b>{data.health?.status === 'connected' ? 'PBS connected' : data.health?.status === 'demo' ? 'Demo mode active' : data.health?.status === 'unavailable' ? 'PBS unavailable' : data.health ? 'Connection unverified' : 'API unavailable'}</b><small>{isLive ? 'Live source' : sources.length ? 'Synthetic records' : 'No source loaded'}</small></div>
            <button className="icon-btn" onClick={() => setPage('settings')} aria-label="Connection settings"><Settings2 size={16} /></button>
          </div>
          <div className="user-chip"><div className="user-avatar">QL</div><div><b>QueueLens</b><small>Workload observer</small></div><CircleHelp size={17} className="muted" /></div>
        </div>
      </aside>
      {sidebarOpen && <button className="backdrop" onClick={() => setSidebarOpen(false)} aria-label="Close menu" />}
      <main className="main-content">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-btn mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="Open navigation"><Menu size={19} /></button>
            <div className="breadcrumbs"><span>Workspace</span><span className="slash">/</span><b>{currentLabel}</b></div>
          </div>
          <div className="topbar-actions">
            <div className={`connection-pill ${data.health?.status === 'connected' || data.health?.status === 'demo' ? 'connected' : 'disconnected'}`}>
              <span className="status-dot" />{data.health?.status === 'connected' ? 'PBS LIVE' : data.health?.status === 'demo' ? 'DEMO DATA' : data.health?.status === 'unavailable' ? 'PBS UNAVAILABLE' : data.health ? 'NOT VERIFIED' : 'API UNAVAILABLE'}
            </div>
            <button className="icon-btn" aria-label="Alerts" onClick={() => setPage('diagnostics')}><Bell size={17} /><span className="notification-dot" /></button>
            <button className="button button-outline refresh-button" onClick={refresh} disabled={refreshing}>
              {refreshing ? <LoaderCircle className="spin" size={15} /> : <RefreshCw size={15} />}
              <span>{refreshing ? 'Collecting' : 'Refresh data'}</span>
            </button>
          </div>
        </header>

        <div className="page-wrap">
          {error && <div className="error-banner"><AlertTriangle size={17} /><span>{error}</span><button className="icon-btn" onClick={() => setError('')} aria-label="Dismiss error"><X size={16} /></button></div>}
          {loading && !data.overview ? <div className="loading-state"><LoaderCircle className="spin" size={26} /><span>Connecting to QueueLens API…</span></div> : error && !data.health ? (
            <div className="panel api-error-state"><AlertTriangle size={20} /><b>QueueLens API is unavailable</b><span>Cluster information is not being shown until the backend responds.</span><button className="button button-outline" onClick={() => void loadData()}><RefreshCw size={14} />Retry connection</button></div>
          ) : (
            <>
              {page === 'overview' && <OverviewPage data={data} trend={cpuTrend} states={stateCounts} onPage={setPage} onJob={setSelectedJob} />}
              {page === 'jobs' && <JobsPage data={data} search={search} setSearch={(value) => { setSearch(value); setJobPage(1) }} state={jobState} setState={(value) => { setJobState(value); setJobPage(1) }} queue={jobQueue} setQueue={(value) => { setJobQueue(value); setJobPage(1) }} page={jobPage} setPage={setJobPage} onJob={setSelectedJob} />}
              {page === 'nodes' && <NodesPage data={data} />}
              {page === 'queues' && <QueuesPage data={data} />}
              {page === 'reservations' && <ReservationsPage data={data} />}
              {page === 'diagnostics' && <DiagnosticsPage data={data} />}
              {page === 'analytics' && <AnalyticsPage data={data} trend={cpuTrend} />}
              {page === 'logs' && <LogsPage data={data} severity={logSeverity} setSeverity={(value) => { setLogSeverity(value); setLogPage(1) }} search={search} setSearch={(value) => { setSearch(value); setLogPage(1) }} page={logPage} setPage={setLogPage} />}
              {page === 'settings' && <SettingsPage health={data.health} cluster={data.cluster} onRefresh={refresh} refreshing={refreshing} />}
            </>
          )}
        </div>
        <footer className="footer"><span>QueueLens <i>v1.0</i></span><span>Read-only observability · {data.health?.last_collection ? `Last collection ${formatTime(data.health.last_collection)}` : 'Awaiting collection'}</span></footer>
      </main>
      {selectedJob && <JobModal job={selectedJob} onClose={() => setSelectedJob(null)} />}
    </div>
  )
}

function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</div>
}

function SourceTag({ source }: { source?: string | string[] }) {
  const sources = Array.isArray(source) ? source : source ? [source] : []
  if (!sources.length) return <span className="source-tag unknown"><span />N/A</span>
  return <span className="source-tags">{sources.map(value => {
    const label = value === 'LIVE_OPENPBS' ? 'LIVE' : value === 'DEMO_FIXTURE' ? 'DEMO FIXTURE' : value === 'DEMO_SIMULATED' ? 'DEMO SIMULATED' : 'N/A'
    const tone = value === 'LIVE_OPENPBS' ? 'live' : value === 'DEMO_FIXTURE' ? 'fixture' : value === 'DEMO_SIMULATED' ? 'simulated' : 'unknown'
    return <span key={value} className={`source-tag ${tone}`} title={value}><span />{label}</span>
  })}</span>
}

function OverviewPage({ data, trend, states, onPage, onJob }: { data: DashboardData; trend: any[]; states: any[]; onPage: (page: PageId) => void; onJob: (job: Job) => void }) {
  const overview = data.overview ?? {}
  const health = data.health?.connection?.state
  return <>
    <PageHeader eyebrow="CLUSTER TELEMETRY" title="Cluster overview" description="A real-time operational view of workload, capacity, and scheduling signals." action={<SourceTag source={data.health?.sources} />} />
    {health === 'unavailable' && <div className="notice warning"><AlertTriangle size={17} /><div><b>OpenPBS client is unavailable.</b><span>{data.health?.connection?.message} Demo data is not substituted in live mode.</span></div><button className="text-button" onClick={() => onPage('settings')}>Connection settings <ArrowUpRight size={14} /></button></div>}
    <div className="metric-grid">
      <MetricCard label="Jobs in system" value={overview.job_count ?? 0} detail={`${overview.running_jobs ?? 0} running · ${overview.queued_jobs ?? 0} queued`} icon={Activity} tone="mint" />
      <MetricCard label="CPU utilization" value={percent(overview.cpu_utilization)} detail={`${overview.cpu_allocated ?? 0} / ${overview.cpu_total ?? 0} cores allocated`} icon={Cpu} tone="blue" progress={overview.cpu_utilization} />
      <MetricCard label="Memory allocated" value={`${percent(overview.memory_utilization)}`} detail={`${Math.round((overview.memory_allocated_mb ?? 0) / 1024)} / ${Math.round((overview.memory_total_mb ?? 0) / 1024)} GiB`} icon={HardDrive} tone="purple" progress={overview.memory_utilization} />
      <MetricCard label="Healthy nodes" value={`${overview.healthy_nodes ?? 0} / ${overview.node_count ?? 0}`} detail={`${Math.max((overview.node_count ?? 0) - (overview.healthy_nodes ?? 0), 0)} require attention`} icon={Server} tone="orange" />
    </div>
    <div className="content-grid overview-grid">
      <section className="panel chart-panel">
        <div className="panel-heading"><div><h2>Cluster utilization</h2><p>Collected snapshot history</p></div><span className="chart-legend"><i className="legend-mint" />CPU <i className="legend-blue" />Memory</span></div>
        <div className="chart-area">
          {trend.length ? <ResponsiveContainer width="100%" height="100%"><AreaChart data={trend} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
            <defs><linearGradient id="cpuFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#55e6bd" stopOpacity={0.25} /><stop offset="100%" stopColor="#55e6bd" stopOpacity={0} /></linearGradient><linearGradient id="memFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#63a8ff" stopOpacity={0.18} /><stop offset="100%" stopColor="#63a8ff" stopOpacity={0} /></linearGradient></defs>
            <CartesianGrid stroke="#202c3d" strokeDasharray="3 5" vertical={false} />
            <XAxis dataKey="label" tick={{ fill: '#78869a', fontSize: 10 }} axisLine={false} tickLine={false} />
            <YAxis domain={[0, 100]} tick={{ fill: '#78869a', fontSize: 10 }} axisLine={false} tickLine={false} tickFormatter={(value) => `${value}%`} />
            <Tooltip contentStyle={{ background: '#101827', border: '1px solid #29374a', borderRadius: 8, color: '#eaf0f8' }} formatter={(value: number) => [`${Math.round(value)}%`]} />
            <Area type="monotone" dataKey="cpu_utilization" name="CPU" stroke="#55e6bd" strokeWidth={2} fill="url(#cpuFill)" />
            <Area type="monotone" dataKey="memory_utilization" name="Memory" stroke="#63a8ff" strokeWidth={2} fill="url(#memFill)" />
          </AreaChart></ResponsiveContainer> : <EmptyState text="No collected snapshots yet. Refresh to collect data." />}
        </div>
      </section>
      <section className="panel state-panel">
        <div className="panel-heading"><div><h2>Workload states</h2><p>Current jobs by state</p></div><button className="link-button" onClick={() => onPage('jobs')}>View jobs <ArrowUpRight size={14} /></button></div>
        <div className="state-chart">
          <ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={states} dataKey="value" innerRadius={56} outerRadius={76} paddingAngle={4} stroke="none">{states.map((item, index) => <Cell key={index} fill={item.color} />)}</Pie><Tooltip contentStyle={{ background: '#101827', border: '1px solid #29374a', borderRadius: 8, color: '#eaf0f8' }} /></PieChart></ResponsiveContainer>
          <div className="donut-center"><b>{overview.job_count ?? 0}</b><span>total jobs</span></div>
        </div>
        <div className="state-legend">{states.map(item => <div key={item.name}><span style={{ background: item.color }} />{item.name}<b>{item.value}</b></div>)}</div>
      </section>
    </div>
    <div className="content-grid lower-grid">
      <section className="panel">
        <div className="panel-heading"><div><h2>Recent jobs</h2><p>Latest observed workload</p></div><button className="link-button" onClick={() => onPage('jobs')}>All jobs <ArrowUpRight size={14} /></button></div>
        <JobTable jobs={data.jobs.items.slice(0, 5)} onJob={onJob} compact />
      </section>
      <section className="panel diagnostic-preview">
        <div className="panel-heading"><div><h2>Scheduling signals</h2><p>Rule-based, evidence-backed diagnostics</p></div><button className="link-button" onClick={() => onPage('diagnostics')}>View all <ArrowUpRight size={14} /></button></div>
        {data.diagnostics.items.slice(0, 3).map((item, index) => <div className="signal-row" key={`${item.category}-${item.affected_id}-${index}`}><div className={`signal-icon ${item.severity}`}><AlertTriangle size={15} /></div><div><b>{item.observed_condition}</b><span>{item.affected_type} · {item.affected_id}</span></div><span className={`severity ${item.severity}`}>{item.severity}</span></div>)}
        {!data.diagnostics.items.length && <EmptyState text="No diagnostic signals for the current source." />}
      </section>
    </div>
    <div className="bottom-summary"><span><Clock3 size={15} />Avg. queue wait <b>{formatDuration(overview.average_wait_seconds)}</b></span><span><Check size={15} />Completion rate <b>{percent(overview.completion_rate)}</b></span><span><Activity size={15} />Throughput <b>{overview.throughput_per_day ?? 0} jobs / day</b></span><span><Network size={15} />Queues monitored <b>{overview.queue_count ?? 0}</b></span></div>
  </>
}

function MetricCard({ label, value, detail, icon: Icon, tone, progress }: { label: string; value: string | number; detail: string; icon: typeof Activity; tone: string; progress?: number }) {
  return <div className="metric-card"><div className="metric-top"><span>{label}</span><div className={`metric-icon ${tone}`}><Icon size={17} /></div></div><div className="metric-value">{value}</div><div className="metric-detail">{detail}</div>{progress !== undefined && <div className="progress-track"><span style={{ width: `${Math.min(Math.max(progress * 100, 0), 100)}%` }} /></div>}</div>
}

function JobsPage({ data, search, setSearch, state, setState, queue, setQueue, page, setPage, onJob }: { data: DashboardData; search: string; setSearch: (value: string) => void; state: string; setState: (value: string) => void; queue: string; setQueue: (value: string) => void; page: number; setPage: (value: number) => void; onJob: (job: Job) => void }) {
  return <>
    <PageHeader eyebrow="WORKLOAD EXPLORER" title="Jobs" description="Inspect collected PBS workload and resource requests." action={<a className="button button-outline" href={apiUrl('/api/export/jobs')}><ArrowDownToLine size={15} />Export CSV</a>} />
    <div className="panel table-panel"><div className="table-toolbar"><div className="search-box"><Search size={16} /><input placeholder="Search job, name, or owner…" value={search} onChange={event => setSearch(event.target.value)} /></div><div className="toolbar-right"><SlidersHorizontal size={15} /><select value={state} onChange={event => setState(event.target.value)}><option value="">All states</option><option value="running">Running</option><option value="queued">Queued</option><option value="held">Held</option><option value="completed">Completed</option><option value="failed">Failed</option></select><select value={queue} onChange={event => setQueue(event.target.value)}><option value="">All queues</option>{data.queues.items.map(item => <option key={item.queue_name} value={item.queue_name}>{item.queue_name}</option>)}</select><SourceTag source={data.health?.sources} /></div></div>
      <JobTable jobs={data.jobs.items} onJob={onJob} />
      <Pagination page={page} pageSize={12} total={data.jobs.total} onChange={setPage} />
    </div>
  </>
}

function JobTable({ jobs, onJob, compact = false }: { jobs: Job[]; onJob: (job: Job) => void; compact?: boolean }) {
  if (!jobs.length) return <EmptyState text="No jobs match the selected filters." />
  return <div className="table-scroll"><table><thead><tr><th>Job ID / name</th><th>Owner</th><th>Queue</th><th>State</th><th>Requested</th>{!compact && <><th>Wait</th><th>Submitted</th></>}<th>Provenance</th><th /></tr></thead><tbody>
    {jobs.map(job => <tr key={job.job_id} onClick={() => onJob(job)} className="clickable-row"><td><div className="job-id">{job.job_id}</div><div className="cell-sub">{job.job_name}</div></td><td>{job.owner || '—'}</td><td><span className="queue-chip">{job.queue || '—'}</span></td><td><StateBadge state={job.state} /></td><td><span className="resource-cell">{resourceValue(job.requested_resources, 'ncpus')} CPU · {resourceValue(job.requested_resources, 'mem')}</span></td>{!compact && <><td>{formatDuration(job.waiting_duration)}</td><td>{formatTime(job.submit_time)}</td></>}<td><SourceTag source={job.source} /></td><td><ArrowUpRight size={14} className="muted" /></td></tr>)}
  </tbody></table></div>
}

function StateBadge({ state }: { state: string }) {
  const normalized = state.toLowerCase()
  return <span className={`state-badge ${normalized}`}><i />{normalized}</span>
}

function Pagination({ page, pageSize, total, onChange }: { page: number; pageSize: number; total: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return <div className="pagination"><span>Showing {total ? (page - 1) * pageSize + 1 : 0}–{Math.min(page * pageSize, total)} of {total}</span><div><button className="icon-btn" disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page"><ChevronLeft size={16} /></button><span>Page {page} of {pages}</span><button className="icon-btn" disabled={page >= pages} onClick={() => onChange(page + 1)} aria-label="Next page"><ChevronRight size={16} /></button></div></div>
}

function NodesPage({ data }: { data: DashboardData }) {
  return <>
    <PageHeader eyebrow="COMPUTE FLEET" title="Node monitor" description="PBS-reported node state and allocatable resources." action={<SourceTag source={data.health?.sources} />} />
    <div className="node-grid">{data.nodes.items.map(node => {
      const unavailable = /offline|down|unknown|maintenance/i.test(node.state)
      const cpuReported = node.total_cpus != null && node.available_cpus != null
      const assignedCpus = Number(node.assigned_resources?.ncpus)
      const used = Number.isFinite(assignedCpus) ? assignedCpus : cpuReported ? Math.max(node.total_cpus! - node.available_cpus!, 0) : null
      const memoryReported = node.memory_capacity_mb != null && node.available_memory_mb != null
      const usedMemory = memoryReported ? Math.max(node.memory_capacity_mb! - node.available_memory_mb!, 0) : null
      return <article className={`node-card ${unavailable ? 'node-unavailable' : ''}`} key={node.hostname}>
        <div className="node-card-head"><div className="node-icon"><Server size={18} /></div><StateBadge state={node.state} /></div>
        <h3>{node.hostname}</h3><div className="node-meta"><SourceTag source={node.source} /></div>
        <div className="node-resource"><div><span>CPU cores</span><b>{cpuReported ? <>{used} <small>/ {node.total_cpus}</small></> : 'Not reported'}</b></div><div className="progress-track"><span style={{ width: `${cpuReported && node.total_cpus ? used! / node.total_cpus * 100 : 0}%` }} /></div></div>
        <div className="node-resource"><div><span>Memory</span><b>{memoryReported ? <>{Math.round(usedMemory! / 1024)} <small>/ {Math.round(node.memory_capacity_mb! / 1024)} GiB</small></> : 'Not reported'}</b></div><div className="progress-track blue-track"><span style={{ width: `${memoryReported && node.memory_capacity_mb ? usedMemory! / node.memory_capacity_mb * 100 : 0}%` }} /></div></div>
        {node.total_gpus != null && <div className="node-card-foot"><span>GPU resources</span><b>{unavailable ? 'Unavailable' : node.available_gpus ?? 'Not reported'} / {node.total_gpus} available</b></div>}
        <div className="node-card-foot"><span>Available CPUs</span><b>{unavailable ? 'Unavailable' : node.available_cpus ?? 'Not reported'} cores</b></div>
      </article>
    })}</div>
    {!data.nodes.items.length && <div className="panel"><EmptyState text="No node data collected for this source." /></div>}
  </>
}

function QueuesPage({ data }: { data: DashboardData }) {
  return <>
    <PageHeader eyebrow="QUEUE POLICY" title="Queue monitor" description="Queue availability, observed workload, and collected running limits." action={<SourceTag source={data.health?.sources} />} />
    <div className="queue-grid">{data.queues.items.map(queue => <article className="panel queue-card" key={queue.queue_name}>
      <div className="queue-card-head"><div className="queue-icon"><ListFilter size={17} /></div><div><h3>{queue.queue_name}</h3><span>{queue.enabled ? 'Enabled' : 'Disabled'} · {queue.started ? 'Started' : 'Stopped'}</span><div className="node-meta"><SourceTag source={queue.source} /></div></div><span className={`queue-status ${queue.enabled && queue.started ? 'on' : 'off'}`} /></div>
      <div className="queue-stat-grid"><div><b>{queue.job_count}</b><span>Total jobs</span></div><div><b>{queue.running_jobs}</b><span>Running</span></div><div><b>{queue.queued_jobs}</b><span>Queued</span></div></div>
      <div className="queue-limit"><span>Running limit</span><b>{queue.max_running ?? 'Not reported'}</b></div>
      <div className="resource-tags">{Object.entries(queue.configured_resources ?? {}).map(([key, value]) => <span key={key}>{key.replace('resources_', '')}: {String(value)}</span>)}</div>
    </article>)}</div>
    {!data.queues.items.length && <div className="panel"><EmptyState text="No queue data collected for this source." /></div>}
  </>
}

function ReservationsPage({ data }: { data: DashboardData }) {
  return <>
    <PageHeader eyebrow="SCHEDULED CAPACITY" title="Reservations" description="Reservation windows and resource allocations reported by PBS." action={<SourceTag source={data.health?.sources} />} />
    <div className="panel table-panel"><div className="panel-heading section-heading"><div><h2>Reservation inventory</h2><p>Reservation data is optional and may not be supported by this PBS deployment.</p></div></div>
      {data.reservations.items.length ? <div className="table-scroll"><table><thead><tr><th>Reservation ID</th><th>State</th><th>Starts</th><th>Ends</th><th>Allocation</th><th>Provenance</th></tr></thead><tbody>{data.reservations.items.map(row => <tr key={row.reservation_id}><td className="job-id">{row.reservation_id}</td><td><StateBadge state={row.state} /></td><td>{formatTime(row.start_time)}</td><td>{formatTime(row.end_time)}</td><td><code>{JSON.stringify(row.resource_allocation)}</code></td><td><SourceTag source={row.source} /></td></tr>)}</tbody></table></div> : <EmptyState text="No reservations were reported by this data source." />}
    </div>
  </>
}

function DiagnosticsPage({ data }: { data: DashboardData }) {
  const items = data.diagnostics.items
  return <>
    <PageHeader eyebrow="SCHEDULING INTELLIGENCE" title="Diagnostics" description="Explainable rules surface workload conditions without claiming to know scheduler decisions." action={<SourceTag source={data.health?.sources} />} />
    <div className="diagnostic-summary"><div><b>{items.length}</b><span>Signals detected</span></div><div><b>{items.filter(item => item.severity === 'critical').length}</b><span>Critical</span></div><div><b>{items.filter(item => item.severity === 'warning').length}</b><span>Warnings</span></div><div className="disclaimer"><CircleHelp size={16} /><span>Evidence is descriptive. Suggested investigations are not definitive root-cause findings.</span></div></div>
    <div className="diagnostic-list">{items.map((item, index) => <article className="panel diagnostic-card" key={`${item.category}-${item.affected_id}-${index}`}>
      <div className={`diag-severity-bar ${item.severity}`} /><div className="diag-main">      <div className="diag-topline"><span className={`severity ${item.severity}`}>{item.severity}</span><span className="diag-category">{item.category.replace(/-/g, ' ')}</span><span className="diag-target">{item.affected_type} · <b>{item.affected_id}</b></span><SourceTag source={item.source} /></div>
        <h3>{item.observed_condition}</h3><p className="evidence">{item.evidence}</p><div className="diag-explain"><div><span>Possible explanation</span><p>{item.possible_explanation}</p></div><div><span>Suggested investigation</span><p>{item.suggested_investigation}</p></div></div>
      </div>
    </article>)}</div>
    {!items.length && <div className="panel"><EmptyState text="No diagnostic conditions detected in the active source." /></div>}
  </>
}

function AnalyticsPage({ data, trend }: { data: DashboardData; trend: any[] }) {
  const overview = data.overview ?? {}
  return <>
    <PageHeader eyebrow="CAPACITY & THROUGHPUT" title="Resource analytics" description="Metrics are calculated from collected job records and timestamped cluster snapshots." action={<SourceTag source={data.health?.sources} />} />
    <div className="metric-grid analytics-metrics"><MetricCard label="Average wait" value={formatDuration(overview.average_wait_seconds)} detail="Observed jobs with start timestamps" icon={Clock3} tone="blue" /><MetricCard label="Execution time" value={formatDuration(overview.average_execution_seconds)} detail="Completed jobs with duration" icon={Activity} tone="mint" /><MetricCard label="Job failures" value={percent(overview.failure_rate)} detail={`${overview.failed_jobs ?? 0} failed of terminal jobs`} icon={AlertTriangle} tone="orange" /><MetricCard label="Daily throughput" value={overview.throughput_per_day ?? 0} detail="Completed in the last 24 hours" icon={ArrowUpRight} tone="purple" /></div>
    <div className="content-grid analytics-grid"><section className="panel chart-panel"><div className="panel-heading"><div><h2>Resource utilization trend</h2><p>Historical snapshots, oldest to newest</p></div></div><div className="chart-area tall-chart">{trend.length ? <ResponsiveContainer width="100%" height="100%"><AreaChart data={trend}><CartesianGrid stroke="#202c3d" strokeDasharray="3 5" vertical={false} /><XAxis dataKey="label" tick={{ fill: '#78869a', fontSize: 10 }} axisLine={false} tickLine={false} /><YAxis domain={[0, 100]} tickFormatter={value => `${value}%`} tick={{ fill: '#78869a', fontSize: 10 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: '#101827', border: '1px solid #29374a', borderRadius: 8 }} formatter={(value: number) => [`${Math.round(value)}%`]} /><Area type="monotone" dataKey="cpu_utilization" name="CPU" stroke="#55e6bd" fill="#55e6bd" fillOpacity={0.1} /><Area type="monotone" dataKey="memory_utilization" name="Memory" stroke="#63a8ff" fill="#63a8ff" fillOpacity={0.1} /></AreaChart></ResponsiveContainer> : <EmptyState text="No snapshot history available." />}</div></section>
      <section className="panel waits-panel"><div className="panel-heading"><div><h2>Queue wait-time baseline</h2><p>Historical mean by queue</p></div></div><div className="wait-method">{data.waits?.method}</div>{data.waits?.queue_averages?.map((row: any) => <div className="wait-row" key={row.queue}><span>{row.queue}</span><div className="wait-bar"><i style={{ width: `${Math.min(100, (row.average_wait_seconds / Math.max(data.waits.overall_average_seconds, 1)) * 55)}%` }} /></div><b>{formatDuration(row.average_wait_seconds)}</b><small>n={row.sample_count}</small></div>)}<p className="heuristic-note"><b>Transparent heuristic:</b> {data.waits?.estimate_heuristic}</p></section>
    </div>
    <div className="panel resource-summary"><div><Cpu size={17} /><span>CPU allocation</span><b>{data.resources?.cpu?.allocated ?? 0} / {data.resources?.cpu?.total ?? 0} cores</b></div><div><HardDrive size={17} /><span>Memory allocation</span><b>{Math.round((data.resources?.memory_mb?.allocated ?? 0) / 1024)} / {Math.round((data.resources?.memory_mb?.total ?? 0) / 1024)} GiB</b></div><div><Server size={17} /><span>Node health distribution</span><b>{Object.entries(data.resources?.node_health ?? {}).map(([key, value]) => `${key}: ${value}`).join(' · ') || 'No nodes'}</b></div></div>
  </>
}

function LogsPage({ data, severity, setSeverity, search, setSearch, page, setPage }: { data: DashboardData; severity: string; setSeverity: (value: string) => void; search: string; setSearch: (value: string) => void; page: number; setPage: (value: number) => void }) {
  return <>
    <PageHeader eyebrow="AUTHORIZED LOG COPIES" title="PBS log explorer" description="Parsed server, scheduler, and MoM events. Original log files are read only." action={<SourceTag source={data.health?.sources} />} />
    <div className="notice info"><FileSearch size={17} /><div><b>Log ingestion is opt-in.</b><span>Configure QUEUELENS_LOG_FILES with paths to authorized log copies, then refresh collection. Live mode never modifies source files.</span></div></div>
    <div className="panel table-panel"><div className="table-toolbar"><div className="search-box"><Search size={16} /><input placeholder="Search log events…" value={search} onChange={event => setSearch(event.target.value)} /></div><div className="toolbar-right"><select value={severity} onChange={event => setSeverity(event.target.value)}><option value="">All severities</option><option value="error">Error</option><option value="warning">Warning</option><option value="info">Info</option><option value="unknown">Unknown</option></select></div></div>
      {data.logs.items.length ? <div className="table-scroll"><table><thead><tr><th>Timestamp</th><th>Severity</th><th>Source file</th><th>Matched event</th><th>Job ID</th><th>Provenance</th></tr></thead><tbody>{data.logs.items.map((row, index) => <tr key={`${row.file_name}-${index}`}><td className="nowrap">{formatTime(row.timestamp)}</td><td><span className={`severity ${row.severity}`}>{row.severity}</span></td><td className="file-name">{row.file_name}</td><td className="log-event">{row.event}</td><td className="job-id">{row.job_id ?? '—'}</td><td><SourceTag source={row.source} /></td></tr>)}</tbody></table></div> : <EmptyState text="No parsed log entries match this filter." />}
      <Pagination page={page} pageSize={data.logs.page_size || 50} total={data.logs.total} onChange={setPage} />
      <div className="pagination"><span>Streaming parser · source files remain read only</span></div>
    </div>
  </>
}

function SettingsPage({ health, cluster, onRefresh, refreshing }: { health: any; cluster: any; onRefresh: () => void; refreshing: boolean }) {
  const connection = health?.connection ?? {}
  return <>
    <PageHeader eyebrow="APPLICATION CONFIGURATION" title="Settings & connection" description="Connection state reflects verified collection, not merely configured client tools." />
    <div className="settings-grid"><section className="panel settings-panel"><div className="settings-heading"><div className={`connection-large ${connection.state === 'connected' || connection.state === 'demo' ? 'good' : 'bad'}`}><Network size={20} /></div><div><h2>{health?.mode === 'DEMO' ? 'Demonstration mode' : connection.state === 'connected' ? 'OpenPBS connection verified' : connection.state === 'unavailable' ? 'PBS client unavailable' : 'OpenPBS connection not verified'}</h2><p>{connection.message}</p></div></div>
      <div className="settings-rows"><SettingRow label="Active data source"><SourceTag source={health?.sources} /></SettingRow><SettingRow label="Cluster identifier"><b>{cluster?.cluster_id ?? (health?.mode === 'DEMO' ? 'demo-cluster' : 'Not yet discovered')}</b></SettingRow><SettingRow label="Last successful collection"><b>{formatTime(health?.last_collection)}</b></SettingRow><SettingRow label="PBS client commands"><b>{connection.missing_clients?.length ? connection.missing_clients.join(', ') : health?.mode === 'DEMO' ? 'Not required in demo mode' : 'Available'}</b></SettingRow></div>
      {connection.last_error && <div className="last-error"><AlertTriangle size={15} />{connection.last_error}</div>}
      <button className="button button-primary settings-refresh" onClick={onRefresh} disabled={refreshing}>{refreshing ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />}{health?.mode === 'DEMO' ? 'Advance demo collection' : 'Verify connection & collect'}</button>
    </section>
    <section className="panel security-panel"><div className="panel-heading"><div><h2>Read-only by design</h2><p>Operational safeguards</p></div><div className="security-shield"><Check size={17} /></div></div><ul><li><Check size={15} />Fixed allowlist of PBS query operations</li><li><Check size={15} />Subprocess argument arrays; no shell execution</li><li><Check size={15} />Command timeout and explicit error reporting</li><li><Check size={15} />No credential collection or cluster modification</li><li><Check size={15} />Live and synthetic records remain source-isolated</li></ul><div className="settings-doc-link">Configure using environment variables documented in <a href="https://github.com/ShaistaAfreen09/QueueLens/blob/main/PBS_INTEGRATION.md" target="_blank" rel="noreferrer">PBS_INTEGRATION.md <ExternalLink size={12} /></a>.</div></section></div>
  </>
}

function SettingRow({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="setting-row"><span>{label}</span>{children}</div>
}

function JobModal({ job, onClose }: { job: Job; onClose: () => void }) {
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}><section className="job-modal" role="dialog" aria-modal="true" aria-labelledby="job-modal-title"><div className="modal-head"><div><div className="eyebrow">JOB DETAIL</div><h2 id="job-modal-title">{job.job_id}</h2></div><button className="icon-btn" onClick={onClose} aria-label="Close job details"><X size={18} /></button></div><div className="modal-job-name">{job.job_name}</div><div className="modal-grid"><div><span>State</span><StateBadge state={job.state} /></div><div><span>Owner</span><b>{job.owner || '—'}</b></div><div><span>Queue</span><b>{job.queue || '—'}</b></div><div><span>Priority</span><b>{job.priority ?? 'Not reported'}</b></div><div><span>Execution host</span><b>{job.execution_host ?? '—'}</b></div><div><span>Submitted</span><b>{formatTime(job.submit_time)}</b></div><div><span>Started</span><b>{formatTime(job.start_time)}</b></div><div><span>Waiting duration</span><b>{formatDuration(job.waiting_duration)}</b></div><div><span>Execution duration</span><b>{formatDuration(job.execution_duration)}</b></div><div><span>Exit status</span><b>{job.exit_status ?? '—'}</b></div></div><div className="modal-resource"><h3>Requested resources</h3><pre>{JSON.stringify(job.requested_resources, null, 2)}</pre></div><div className="modal-resource"><h3>Allocated resources</h3><pre>{JSON.stringify(job.allocated_resources, null, 2)}</pre></div><div className="modal-resource"><h3>Actual resources used</h3><pre>{JSON.stringify(job.actual_resources, null, 2)}</pre></div><div className="modal-foot"><SourceTag source={job.source} /><span>Provenance of this job record</span></div></section></div>
}

function EmptyState({ text }: { text: string }) {
  return <div className="empty-state"><div><CircleHelp size={18} /></div><span>{text}</span></div>
}
