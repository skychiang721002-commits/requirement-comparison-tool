import type { JobState, JobStatusResponse } from '../types/api'

interface JobProgressCardProps {
  job: JobStatusResponse
  onCancel?: () => void
  cancelling?: boolean
  onDismiss?: () => void
}

const STATUS_META: Record<JobState, { label: string; badgeClass: string }> = {
  queued: { label: '排隊中', badgeClass: 'badge' },
  running: { label: '處理中', badgeClass: 'badge badge-primary' },
  completed: { label: '已完成', badgeClass: 'badge badge-success' },
  cancelled: { label: '已中止', badgeClass: 'badge badge-warning' },
  failed: { label: '失敗', badgeClass: 'badge badge-danger' },
}

function formatDuration(seconds: number): string {
  const totalSec = Math.max(0, Math.round(seconds))
  const hours = Math.floor(totalSec / 3600)
  const mins = Math.floor((totalSec % 3600) / 60)
  const secs = totalSec % 60
  if (hours > 0) {
    return `${hours}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
  }
  return `${mins}:${String(secs).padStart(2, '0')}`
}

export function JobProgressCard({
  job,
  onCancel,
  cancelling = false,
  onDismiss,
}: JobProgressCardProps) {
  const meta = STATUS_META[job.status]
  const isActive = job.status === 'queued' || job.status === 'running'
  const isIndeterminate = isActive && job.processed === 0
  const fillClass = [
    'job-progress-fill',
    isIndeterminate ? 'indeterminate' : '',
    job.status === 'completed' ? 'completed' : '',
    job.status === 'cancelled' ? 'cancelled' : '',
    job.status === 'failed' ? 'failed' : '',
  ]
    .filter(Boolean)
    .join(' ')

  return (
    <div className="job-card" role="status" aria-live="polite">
      <div className="row-between">
        <div className="row" style={{ gap: 8 }}>
          <span className={meta.badgeClass}>{meta.label}</span>
          <strong style={{ fontSize: 13.5 }}>{job.title}</strong>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            #{job.job_id}
          </span>
          {isActive && onCancel && (
            <button
              type="button"
              className="btn btn-sm btn-danger"
              disabled={cancelling}
              onClick={onCancel}
            >
              {cancelling ? '中止中...' : '中止任務'}
            </button>
          )}
          {!isActive && onDismiss && (
            <button type="button" className="btn btn-sm" onClick={onDismiss}>
              關閉
            </button>
          )}
        </div>
      </div>

      <div className="job-progress-track">
        <div
          className={fillClass}
          style={{ width: isIndeterminate ? '100%' : `${Math.min(100, Math.max(0, job.percent))}%` }}
        />
      </div>

      <div className="job-meta">
        <span>
          已完成 <strong className="mono">{job.processed}</strong> /{' '}
          <strong className="mono">{job.total}</strong> 筆（
          <strong className="mono">{job.percent.toFixed(1)}%</strong>）
        </span>
        <span>
          已耗時 <strong className="mono">{formatDuration(job.elapsed_sec)}</strong>
        </span>
        {isActive && (
          <span>
            預估剩餘{' '}
            <strong className="mono">
              {job.eta_sec != null ? formatDuration(job.eta_sec) : '計算中...'}
            </strong>
          </span>
        )}
      </div>

      <div className="job-message">{job.message}</div>
    </div>
  )
}
