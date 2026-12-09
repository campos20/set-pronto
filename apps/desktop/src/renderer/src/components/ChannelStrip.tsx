import { useEffect, useRef, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { MAX_VOLUME as FADER_MAX } from '../features/player/mixer'

const UNITY = 1 // 100 %: as recorded
const METER_FLOOR_DB = -48

type Props = {
  label: string
  value: number // 0 … MAX_VOLUME (150 %), 1 = as recorded
  /** Where a double-click puts the fader back (100 % on the song screen, the saved volume live). */
  defaultValue: number
  resetHint: string
  onChange: (value: number) => void
  /** Double-click; defaults to onChange(defaultValue). */
  onReset?: () => void
  muted: boolean
  onMute: () => void
  soloed?: boolean
  onSolo?: () => void
  soloHint?: string
  disabled?: boolean
  /** Current peak level of the part (0 … 1), polled while the strip is on screen. */
  meter?: () => number
}

/**
 * One channel of a mixing console, laid out like in a DAW: level readout, meter beside a vertical
 * fader (with a mark at 100 %), M(ute) and S(olo) buttons, name at the bottom.
 * Double-click the fader to put it back to its default.
 */
export function ChannelStrip(props: Props) {
  const { t } = useTranslation()
  const { label, value, muted, disabled } = props
  const pct = Math.round(value * 100)
  return (
    <div className={`strip${muted ? ' strip-muted' : ''}${props.soloed ? ' strip-soloed' : ''}`}>
      <output className="strip-value" aria-hidden>
        {pct}%
      </output>
      <div className="strip-fader" title={props.resetHint}>
        <span className="strip-unity" style={{ bottom: `${(UNITY / FADER_MAX) * 100}%` }} aria-hidden />
        <input
          type="range"
          className="fader"
          min={0}
          max={FADER_MAX * 100}
          step={1}
          value={pct}
          disabled={disabled}
          aria-label={t('mixer.volume_of', { stem: label })}
          aria-valuetext={`${pct}%`}
          aria-description={props.resetHint}
          onChange={(e) => props.onChange(Number(e.target.value) / 100)}
          onDoubleClick={() => (props.onReset ? props.onReset() : props.onChange(props.defaultValue))}
        />
        {props.meter && <Meter read={props.meter} />}
      </div>
      <div className="strip-buttons">
        <StripButton pressed={muted} kind="mute" disabled={disabled} label={muted ? t('mixer.unmute') : t('mixer.mute')} onClick={props.onMute}>
          M
        </StripButton>
        {props.onSolo && (
          <StripButton pressed={!!props.soloed} kind="solo" disabled={disabled} label={props.soloHint ?? t('mixer.solo')} onClick={props.onSolo}>
            S
          </StripButton>
        )}
      </div>
      <span className="strip-name" title={label}>
        {label}
      </span>
    </div>
  )
}

function StripButton(p: { pressed: boolean; kind: string; disabled?: boolean; label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      className={`strip-btn strip-${p.kind}${p.pressed ? ' on' : ''}`}
      aria-pressed={p.pressed}
      aria-label={p.label}
      title={p.label}
      disabled={p.disabled}
      onClick={p.onClick}
    >
      {p.children}
    </button>
  )
}

/** Peak meter in dB (like a DAW's), drawn straight on the element every frame (no React render),
 * falling smoothly. */
function Meter({ read }: { read: () => number }) {
  const bar = useRef<HTMLDivElement>(null)
  const readRef = useRef(read)
  readRef.current = read
  useEffect(() => {
    let raf = 0
    let shown = 0
    const tick = () => {
      shown = Math.max(readRef.current(), shown * 0.9)
      const db = shown > 0 ? 20 * Math.log10(shown) : METER_FLOOR_DB
      const height = Math.min(1, Math.max(0, 1 - db / METER_FLOOR_DB))
      if (bar.current) bar.current.style.height = `${height * 100}%`
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [])
  return (
    <div className="meter" aria-hidden>
      <div ref={bar} className="meter-fill" />
    </div>
  )
}
