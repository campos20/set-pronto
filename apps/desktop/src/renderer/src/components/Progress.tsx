import { useTranslation } from 'react-i18next'
import { etaParts } from '../lib/format'

export function ProgressBar({ value, label }: { value: number | null; label: string }) {
  const pct = value == null ? null : Math.round(value * 100)
  return (
    <div
      className={`progress ${pct == null ? 'indeterminate' : ''}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={pct ?? undefined}
    >
      <div className="progress-fill" style={{ width: pct == null ? undefined : `${pct}%` }} />
    </div>
  )
}

export function Eta({ seconds }: { seconds: number | null | undefined }) {
  const { t } = useTranslation()
  const { key, count } = etaParts(seconds)
  return <span className="muted">{t(`eta.${key}`, { count })}</span>
}
