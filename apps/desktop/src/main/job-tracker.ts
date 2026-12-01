// Pure job bookkeeping for the main process (unit-tested): decides when to keep the computer awake
// and when a batch of work has finished.

export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
export type JobSnapshot = { id: string; type: string; status: JobStatus }
export type BatchSummary = { done: number; failed: number }

const ACTIVE: JobStatus[] = ['queued', 'running']

export class JobTracker {
  private jobs = new Map<string, JobSnapshot>()
  private batch: BatchSummary | null = null

  /** Replace everything (initial load or reconnect). Does not report a batch end. */
  reset(jobs: JobSnapshot[]): void {
    this.jobs.clear()
    for (const j of jobs) if (ACTIVE.includes(j.status)) this.jobs.set(j.id, j)
    this.batch = this.jobs.size > 0 ? { done: 0, failed: 0 } : null
  }

  /** Apply one job update. Returns a summary when the last active job finished. */
  update(job: JobSnapshot): BatchSummary | null {
    const wasActive = this.jobs.has(job.id)
    if (ACTIVE.includes(job.status)) {
      this.jobs.set(job.id, job)
      this.batch ??= { done: 0, failed: 0 }
      return null
    }
    this.jobs.delete(job.id)
    if (!wasActive || !this.batch) return null
    if (job.status === 'done') this.batch.done++
    if (job.status === 'failed') this.batch.failed++
    if (this.jobs.size > 0) return null
    const summary = this.batch
    this.batch = null
    return summary.done + summary.failed > 0 ? summary : null
  }

  /** Keep awake while anything is queued or running (downloads included). */
  get keepAwake(): boolean {
    return this.jobs.size > 0
  }
}
