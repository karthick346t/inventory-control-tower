import { useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import type { Insights, Performance } from '../types/leadership'
import { dateLabel, money } from '../utils/format'
import { Icon } from './Workspace'
import styles from './LeadershipCharts.module.css'

const compact = new Intl.NumberFormat('en-CA', {
  style: 'currency', currency: 'CAD', notation: 'compact', minimumFractionDigits: 1, maximumFractionDigits: 1,
})
const colors = { Low: '#287A50', Medium: '#D4A259', High: '#C65D60' }
const series = [
  { key: 'at_risk', label: 'At Risk', color: '#208354' },
  { key: 'lost', label: 'Shrink', color: '#c9584d' },
  { key: 'recovered', label: 'Value Recovered', color: '#365fac' },
] as const

export const months = Array.from({ length: 12 }, (_, index) =>
  new Date(2000, index, 1).toLocaleString('en-US', { month: 'long' }))

export function Heading({ children, tip, kpi }: { children: ReactNode; tip: string; kpi?: boolean }) {
  return <h2 className={styles.heading} tabIndex={kpi ? undefined : 0}>
    {children}
    {kpi ? <span tabIndex={0} aria-label={tip}><Icon name="info" /><span role="tooltip">{tip}</span></span>
      : <span role="tooltip" className={styles.chartTip}>{tip}</span>}
  </h2>
}

export function Cards({ totals }: Pick<Insights, 'totals'>) {
  const metrics = [
    ['Total Inventory Value', totals?.total_inventory, 'Low + Medium + High inventory value.'],
    ['Critical Inventory Value', totals?.critical_inventory, 'High severity inventory value.'],
    ['Shrink', totals?.lost, 'Total value lost across the selected snapshots.'],
    ['Value Recovered', totals?.recovered, 'Total value recovered across the selected snapshots.'],
  ] as const
  return <div className={styles.cards}>{metrics.map(([name, amount, tip]) =>
    <section key={name}>
      <Heading kpi tip={tip + (amount ? ' ' + money(amount) : '')}>{name}</Heading>
      <strong>{amount ? compact.format(Number(amount)) : '—'}</strong>
    </section>)}</div>
}

export function Severity({ severity, controls, onSelect }: Pick<Insights, 'severity'> & {
  controls?: ReactNode
  onSelect?: (alert: 'Medium' | 'High') => void
}) {
  function select(value: string) {
    if (value === 'Medium' || value === 'High') onSelect?.(value)
  }
  const hover = useChartTooltip()
  const [active, setActive] = useState<string>()
  const slices = severity.filter(item => Number(item.percentage) > 0)
  const selected = slices.find(item => item.severity === active)
  let offset = 0
  return <section>
    {controls ?? <Heading tip="Each severity’s inventory value divided by total inventory × 100.">Inventory in each alert type</Heading>}
    {slices.length ? <div className={styles.pie}>
      <svg viewBox="0 0 100 100" aria-label="Inventory by severity">
        {/* An opaque backing keeps antialiased edges from showing the white panel. */}
        <circle cx="50" cy="50" r="49.9" fill={colors[slices[0].severity]} />
        {slices.map(item => {
          const start = offset
          offset += Number(item.percentage)
          const label = item.severity + ' · ' + money(item.value)
          return <circle key={item.severity} cx="50" cy="50" r="25" pathLength="100" fill="none"
            role={onSelect && item.severity !== 'Low' ? 'button' : undefined}
            onClick={() => select(item.severity)}
            onKeyDown={event => {
              if (onSelect && item.severity !== 'Low' && ['Enter', ' '].includes(event.key)) {
                event.preventDefault()
                select(item.severity)
              }
            }}
            tabIndex={0} aria-label={label} onFocus={() => setActive(item.severity)}
            onBlur={() => setActive(undefined)} onPointerEnter={() => setActive(item.severity)}
            onPointerLeave={() => setActive(undefined)}
            {...(onSelect ? hover.target(label, colors[item.severity]) : {})}
            stroke={colors[item.severity]} strokeWidth="50" transform="rotate(-90 50 50)"
            strokeDasharray={slices.length === 1 ? undefined : item.percentage + ' 100'}
            strokeDashoffset={-start} />
        })}
      </svg>
      {onSelect ? hover.tooltip : selected && <span role="tooltip" className={styles.detail}>
        <i style={{ background: colors[selected.severity] }} />{selected.severity} · {money(selected.value)}
      </span>}
    </div> : <p>No inventory for this period.</p>}
    {severity.map(item => {
      const label = <>
      <span style={{ color: colors[item.severity] }}><i />{item.severity}</span>
      <b title={money(item.value)}>{onSelect ? money(item.value) : compact.format(Number(item.value))}</b>
      </>
      return onSelect && item.severity !== 'Low'
        ? <button className={styles.slice} key={item.severity} onClick={() => select(item.severity)}>{label}</button>
        : <div className={styles.slice} key={item.severity}>{label}</div>
    })}
  </section>
}

export function useChartTooltip() {
  const [tip, setTip] = useState<{ text: ReactNode; color?: string; x: number; y: number }>()
  const element = useRef<HTMLDivElement>(null)
  const hide = () => setTip(undefined)

  useEffect(() => {
    window.addEventListener('scroll', hide, true)
    window.addEventListener('resize', hide)
    return () => {
      window.removeEventListener('scroll', hide, true)
      window.removeEventListener('resize', hide)
    }
  }, [])

  useLayoutEffect(() => {
    const box = element.current
    if (!tip || !box) return
    function position(cursor: number, size: number, limit: number) {
      const preferred = cursor + 14 + size <= limit - 8 ? cursor + 14 : cursor - size - 14
      return Math.max(8, Math.min(preferred, limit - size - 8))
    }
    box.style.left = position(tip.x, box.offsetWidth, document.documentElement.clientWidth) + 'px'
    box.style.top = position(tip.y, box.offsetHeight, window.innerHeight) + 'px'
  }, [tip])

  function target(label: string, color?: string, text: ReactNode = label) {
    function follow(event: PointerEvent) {
      setTip({ text, color, x: event.clientX, y: event.clientY })
    }
    return {
      tabIndex: 0,
      'aria-label': label,
      onPointerEnter: follow,
      onPointerMove: follow,
      onPointerLeave: hide,
      onPointerCancel: hide,
      onBlur: hide,
      onFocus(event: FocusEvent) {
        if (!event.currentTarget.matches(':focus-visible')) return
        const bounds = event.currentTarget.getBoundingClientRect()
        setTip({ text, color, x: bounds.left + bounds.width / 2, y: bounds.top + bounds.height / 2 })
      },
    }
  }

  const tooltip = tip && createPortal(
    <div ref={element} role="tooltip" className={styles.cursorTip}>
      {tip.color && <i style={{ background: tip.color }} />}{tip.text}
    </div>, document.body,
  )
  return { target, tooltip }
}

export function Trend({ trend, year }: Insights) {
  const { target, tooltip } = useChartTooltip()
  const peak = Math.max(1, ...trend.flatMap(point => series.map(line => Number(point[line.key]))))
  const step = 10 ** (Math.floor(Math.log10(peak)) - 1)
  const scale = Math.ceil(peak / (step * 2)) * step * 2
  const x = (number: number) => 90 + (number - 1) * 56
  const y = (value: number) => 204 - value / scale * 184
  return <section>
    <Heading tip={'Monthly snapshots for ' + year + '. At risk = Medium + High. Shrink = value lost.'}>
      Risk and Recovery Trend
    </Heading>
    <div className={styles.legend}>{series.map(line =>
      <span key={line.key}><i style={{ background: line.color }} />{line.label}</span>)}</div>
    {!trend.length ? <p>No monthly snapshots available.</p> :
      <div className={styles.scroll}>
        <svg className={styles.trend} viewBox="0 0 740 235" aria-label={'Monthly trend for ' + year}>
          {[0, scale / 2, scale].map(value => <g key={value}>
            <line x1="65" x2="734" y1={y(value)} y2={y(value)} stroke="var(--border)" />
            <text x="0" y={y(value) + 4}>{value ? compact.format(value) : '$0'}</text>
          </g>)}
          {months.map((name, i) => <text key={name} x={x(i + 1)} y="225" textAnchor="middle">{name.slice(0, 3)}</text>)}
          {series.map(({ key, color }) => <g key={key}>
            {trend.map((point, i) => {
              const previous = trend[i - 1]
              return <g key={point.month}>
                {previous?.month === point.month - 1 &&
                  <line x1={x(previous.month)} y1={y(Number(previous[key]))}
                    x2={x(point.month)} y2={y(Number(point[key]))} stroke={color} strokeWidth="2" />}
                <circle cx={x(point.month)} cy={y(Number(point[key]))} r="3.5" fill={color} stroke="white" />
              </g>
            })}
          </g>)}
          {trend.map(point => {
            const text = [
              months[point.month - 1] + ' ' + year,
              'At Risk: ' + money(point.at_risk),
              'Value Recovered: ' + money(point.recovered),
              'Shrink: ' + money(point.lost),
            ].join('\n')
            return <g key={point.month} className={styles.month} {...target(text)}>
              <rect x={x(point.month) - 28} y="8" width="56" height="224" fill="transparent" />
            </g>
          })}
        </svg>
        {tooltip}
      </div>}
  </section>
}

export function Actions({ actions }: Pick<Insights, 'actions'>) {
  const peak = Math.max(1, ...actions.map(item => Number(item.recovered) + Number(item.lost)))
  const height = (amount: string) => Number(amount) / peak * 100
  return <section>
    <Heading tip="Recovered value and shrink by action. Vendor Return loss is not reported.">Value Recovery by Action</Heading>
    {!actions.length ? <p>No action data available.</p> : <>
      <div className={styles.bars}>
        {actions.map(item => <div key={item.action} tabIndex={0}>
          <span className={styles.detail}>Recovered {money(item.recovered)}<br />Shrink {money(item.lost)}</span>
          {item.lost !== null && <div className={styles.loss} style={{ height: height(item.lost) + '%' }}>
            {height(item.lost) > 11 && compact.format(Number(item.lost))}
          </div>}
          <div style={{ height: height(item.recovered) + '%' }}>
            {height(item.recovered) > 11 && compact.format(Number(item.recovered))}
          </div>
          <small>{item.action}</small>
        </div>)}
      </div>
      <div className={styles.legend}><span><i style={{ background: '#287d58' }} />Value recovered</span>
        <span><i style={{ background: '#c9584d' }} />Shrink</span></div>
    </>}
  </section>
}

const recoveryColors = { high: 'var(--green)', medium: '#29835a', low: '#83c7a0' }

function recoveryAxis(rates: number[]) {
  const min = Math.min(...rates)
  const max = Math.max(...rates)
  // Four intervals align with the grid. Keep at least two points of range for close or equal rates.
  const intervals = 4
  // Reserve half a tick for labels. At 100% the chart's top margin provides that space.
  const paddedMax = (step: number) => Math.min(100, max + step / 2)
  const step = [0.5, 1, 2, 2.5, 5, 10, 20, 25].find(size =>
    Math.ceil(paddedMax(size) / size) - Math.floor(min / size) <= intervals
  ) ?? 25
  const span = step * intervals
  const centered = Math.floor(((min + max - span) / 2) / step) * step
  const required = Math.ceil(paddedMax(step) / step) * step - span
  const baseline = Math.max(0, required, Math.min(100 - span, centered))
  return {
    baseline,
    ticks: Array.from({ length: intervals + 1 }, (_, index) => baseline + index * step),
    height: (rate: number) => (rate - baseline) / span * 100 + '%',
  }
}

const shrinkColors = { low: '#E7BCB9', medium: '#D88A87', high: '#B64F53' }

function RSCTooltip({ row }: { row: Performance['records'][number] }) {
  const { allocation } = row
  return <div className={styles.rscTip}>
    <span className={styles.recovered}>Value Recovered</span>
    <strong className={styles.recovered}>{money(row.recovered)}</strong>
    <span className={styles.shrink}>Shrink Value</span>
    <strong className={styles.shrink}>{money(row.lost)}</strong>
    {allocation && <>
      <strong className={styles.allocation}>Current Allocation</strong>
      <span><Icon name="profile" size={14} />Buyer</span>
      <span>{allocation.buyer || 'Not assigned'}</span>
      <span><Icon name="tasks" size={14} />{allocation.officer_role || 'Officer'}</span>
      <span>{allocation.officer || 'Not assigned'}</span>
    </>}
  </div>
}

export function RSCBars({ report, shrink, count }: { report: Performance; shrink: boolean; count: number }) {
  const { target, tooltip } = useChartTooltip()
  const records = report.records.slice(0, count)
  const metric = shrink ? 'Shrink' : 'Recovery'
  if (!records.length) return <p>No RSCs with a {metric.toLowerCase()} percentage for these filters.</p>
  const rates = records.map(row => Number(shrink ? row.shrink_pct : row.recovery_pct))
  const axis = recoveryAxis(rates)
  const { recovery_medium_pct: medium, recovery_high_pct: high,
    shrink_low_max_pct: lowMax, shrink_medium_max_pct: mediumMax } = report
  return <>
    <div className={styles.legend}>
      {shrink ? <>
        <span><i style={{ background: shrinkColors.low }} />0–{lowMax}%</span>
        <span><i style={{ background: shrinkColors.medium }} />&gt;{lowMax}% to {mediumMax}%</span>
        <span><i style={{ background: shrinkColors.high }} />Above {mediumMax}%</span>
      </> : <>
        <span><i style={{ background: recoveryColors.high }} />{high}–100%</span>
        <span><i style={{ background: recoveryColors.medium }} />{medium}% to &lt;{high}%</span>
        <span><i style={{ background: recoveryColors.low }} />Below {medium}%</span>
      </>}
    </div>
    <div className={styles.scroll}>
      <div className={styles.ranking} style={{ minWidth: records.length * 82 }}>
        {axis.ticks.map(value =>
          <span key={value} style={{ bottom: axis.height(value) }}>{value}%</span>)}
        <div className={styles.bars}>
          {records.map((row, index) => {
            const rate = rates[index]
            const backgroundColor = shrink ? shrinkColors[row.shrink_band] : recoveryColors[row.recovery_band]
            const height = axis.height(rate)
            const lines = [
              row.rsc_number + ' · ' + dateLabel(row.as_of),
              metric + ' ' + rate.toFixed(1) + '%',
              'Recovered ' + money(row.recovered),
              'Shrink ' + money(row.lost),
            ]
            if (row.allocation) {
              const { buyer, officer_role: role, officer } = row.allocation
              lines.push('', 'Current Allocation', 'Buyer: ' + (buyer || 'Not assigned'),
                (role || 'Officer') + ': ' + (officer || 'Not assigned'))
            }
            return <div key={row.rsc_number} {...target(lines.join('\n'), undefined, <RSCTooltip row={row} />)}>
              <b style={{ bottom: height }}>{rate.toFixed(1)}%</b>
              <div style={{ height, backgroundColor }} />
              <small>{row.rsc_number}</small>
            </div>
          })}
        </div>
      </div>
    </div>
    {tooltip}
  </>
}
