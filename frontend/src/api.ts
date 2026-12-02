const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export type Page<T> = {
  items: T[]
  total: number
  page: number
  page_size: number
  source: string
}

export type Job = {
  job_id: string
  job_name: string
  owner: string
  queue: string
  state: string
  requested_resources: Record<string, unknown>
  allocated_resources: Record<string, unknown>
  submit_time?: string | null
  start_time?: string | null
  end_time?: string | null
  execution_duration?: number | null
  waiting_duration?: number | null
  exit_status?: number | null
  execution_host?: string | null
  source: string
}

export type Node = {
  hostname: string
  state: string
  total_cpus: number
  available_cpus: number
  memory_capacity_mb: number
  available_memory_mb: number
  assigned_resources: Record<string, unknown>
}

export type Queue = {
  queue_name: string
  enabled: boolean
  started: boolean
  job_count: number
  running_jobs: number
  queued_jobs: number
  max_running?: number | null
  configured_resources: Record<string, unknown>
}

export type Diagnostic = {
  category: string
  severity: string
  affected_type: string
  affected_id: string
  observed_condition: string
  evidence: string
  possible_explanation: string
  suggested_investigation: string
}

export type LogEntry = {
  file_name: string
  timestamp?: string | null
  severity: string
  event: string
  job_id?: string | null
}

export async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`)
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail ?? `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export async function post<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { method: 'POST' })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail ?? `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export function apiUrl(path: string) {
  return `${API_BASE}${path}`
}
