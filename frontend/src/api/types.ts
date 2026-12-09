export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export interface TcpFlags {
  CWR: boolean
  ECE: boolean
  URG: boolean
  ACK: boolean
  PSH: boolean
  RST: boolean
  SYN: boolean
  FIN: boolean
}

export interface NetworkFlow {
  id: number
  start_timestamp_us: string
  duration_us: string
  source_ip: string
  destination_ip: string
  /** null for protocols without ports (ICMP, ICMPV6, OTHER) */
  source_port: number | null
  destination_port: number | null
  protocol: string
  packet_count: number
  byte_count: number
  tcp_flags: TcpFlags | null
}

export type WindowType = 'GLOBAL' | 'SOURCE' | 'DESTIN' | 'SO1DE1'

export interface TimeWindow {
  id: number
  start_timestamp_us: string
  duration_us: string
  type: WindowType
}

export interface Detection {
  id: number
  method: string
  rule_id: string
  detected_at_us: string
  type: string
  severity: Severity
  confidence: number
  source_ip: string | null
  destination_ip: string | null
  key_feature_values: unknown
  explanation: string
  window: number
  /** provenance (F15) */
  dataset_id?: string | null
  ingestion_id?: string | null
  trigger_flow_id?: string | null
  event_id?: string | null
}

export interface WindowStatistics {
  total_network_flows: number
  packets_per_second: number
  bytes_per_second: number
  active_connections: number
  /** F03 features (absent from older backends) */
  connections_per_window?: number
  unique_destination_ports?: number
  unique_destination_addresses?: number
  new_connections?: number
  new_connection_rate?: number
}

export interface ApiCollection<T> {
  count: number
  results: T[]
}

export interface HealthResponse {
  status: string
  service: string
}

export interface DetectionFilterParams {
  start_timestamp_us?: string
  end_timestamp_us?: string
  type?: string
  severity?: Severity | ''
  source_ip?: string
  destination_ip?: string
}

/** GET /api/statistics/: totals over the whole database. */
export interface Statistics {
  flows: number
  detections: number
  detections_by_type: Record<string, number>
  detections_by_method: Record<string, number>
  detections_by_severity: Partial<Record<Severity, number>>
}
