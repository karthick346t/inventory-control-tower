import { useState, type ReactNode } from 'react'
import type { Insights, Performance } from '../types/leadership'
import { dateLabel, money } from '../utils/format'
import { Icon } from './Workspace'
import styles from './LeadershipCharts.module.css'

const compact = new Intl.NumberFormat('en-CA', {
  style: 'currency', currency: 'CAD', notation: 'compact', minimumFractionDigits: 1, maximumFractionDigits: 1,
})
const colors = { Low: '#287d58', Medium: '#987012', High: '#ae2622' }
const series = [
  { key: 'at_risk', label: 'At Risk', color: '#208354' },
  { key: 'lost', label: 'Shrink', color: '#c9584d' },
  { key: 'recovered', label: 'Value Recovered', color: '#365fac' },
] as const

export const months = Array.from({ length: 12 }, (_, index) =>
  new Date(2000, index, 1).toLocaleString('en-US', { month: 'long' }))

export function Heading({ children, tip }: { children: ReactNode; tip: string }) {
  return <h2 className={styles.heading}>{children}
    <span tabIndex={0} aria-label={tip}><Icon name="info" /><span role="tooltip">{tip}</span></span>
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
      <Heading tip={tip + (amount ? ' ' + money(amount) : '')}>{name}</Heading>
      <strong>{amount ? compact.format(Number(amount)) : '—'}</strong>
    </section>)}</div>
}

export function Severity({ severity }: Pick<Insights, 'severity'>) {
  const [active, setActive] = useState<string>()
  const slices = severity.filter(item => Number(item.percentage) > 0)
  const selected = slices.find(item => item.severity === active)
  let offset = 0
  return <section>
    <Heading tip="Each severity’s inventory value divided by total inventory × 100.">Inventory in each alert type</Heading>
    {slices.length ? <div className={styles.pie}>
      <svg viewBox="0 0 100 100" aria-label="Inventory by severity">
        {/* An opaque backing keeps antialiased edges from showing the white panel. */}
        <circle cx="50" cy="50" r="49.9" fill={colors[slices[0].severity]} />
        {slices.map(item => {
          const start = offset
          offset += Number(item.percentage)
          const label = item.severity + ' · ' + money(item.value) + ' · ' + Number(item.percentage).toFixed(1) + '%'
          return <circle key={item.severity} cx="50" cy="50" r="25" pathLength="100" fill="none"
            tabIndex={0} aria-label={label} onFocus={() => setActive(item.severity)}
            onBlur={() => setActive(undefined)} onPointerEnter={() => setActive(item.severity)}
            onPointerLeave={() => setActive(undefined)}
            stroke={colors[item.severity]} strokeWidth="50" transform="rotate(-90 50 50)"
            strokeDasharray={slices.length === 1 ? undefined : item.percentage + ' 100'}
            strokeDashoffset={-start} />
        })}
      </svg>
      {selected && <span role="tooltip" className={styles.detail}>
        {selected.severity} · {money(selected.value)} · {Number(selected.percentage).toFixed(1)}%
      </span>}
    </div> : <p>No inventory for this period.</p>}
    {severity.map(item => <div className={styles.slice} key={item.severity}>
      <span style={{ color: colors[item.severity] }}><i />{item.severity}</span>
      <b title={money(item.value)}>{compact.format(Number(item.value))}</b>
      <span>{item.percentage === null ? '—' : Number(item.percentage).toFixed(1) + '%'}</span>
    </div>)}
  </section>
}

export function Trend({ trend, month, year }: Insights) {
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
          {month && <rect x={x(month) - 26} y="8" width="52" height="224" fill="#f3f8f5" />}
          {[0, scale / 2, scale].map(value => <g key={value}>
            <line x1="65" x2="734" y1={y(value)} y2={y(value)} stroke="var(--border)" />
            <text x="0" y={y(value) + 4}>{value ? compact.format(value) : '$0'}</text>
          </g>)}
          {months.map((name, i) => <text key={name} x={x(i + 1)} y="225" textAnchor="middle"
            fontWeight={i + 1 === month ? 700 : 400}>{name.slice(0, 3)}</text>)}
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
            const center = x(point.month)
            const left = center > 490 ? center - 240 : center + 10
            return <g key={point.month} className={styles.month} tabIndex={0}>
              <rect x={center - 28} y="8" width="56" height="224" fill="transparent" />
              <g role="tooltip">
                <line x1={center} x2={center} y1="10" y2="204" stroke="var(--secondary)" strokeDasharray="4 3" />
                <rect x={left} y="35" width="230" height="110" rx="6" fill="white" stroke="var(--border)" />
                <text x={left + 12} y="56" fontWeight="bold" fill="var(--text)">{months[point.month - 1]} {year}</text>
                {series.map(({ key, color, label }, index) => <g key={key}>
                  <circle cx={center} cy={y(Number(point[key]))} r="5" fill={color} stroke="white" />
                  <rect x={left + 12} y={70 + index * 24} width="9" height="9" fill={color} />
                  <text x={left + 26} y={79 + index * 24}>{label}</text>
                  <text x={left + 219} y={79 + index * 24} textAnchor="end" fill="var(--text)">
                    {money(point[key])}
                  </text>
                </g>)}
              </g>
            </g>
          })}
        </svg>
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
      <div className={styles.legend}><span><i style={{ background: colors.Low }} />Value recovered</span>
        <span><i style={{ background: '#c9584d' }} />Shrink</span></div>
    </>}
  </section>
}

const recoveryBands = [
  { minimum: 90, color: '#287d58', label: '90–100%' },
  { minimum: 85, color: 'var(--blue)', label: '85% to <90%' },
  { minimum: 0, color: '#bc810e', label: 'Below 85%' },
]

function recoveryAxis(rates: number[]) {
  const min = Math.min(...rates)
  const max = Math.max(...rates)
  // Four intervals align with the grid. Keep at least two points of range for close or equal rates.
  const step = [0.5, 1, 2, 2.5, 5, 10, 20, 25].find(size => size * 3 >= max - min) ?? 25
  const span = step * 4
  const centered = Math.floor(((min + max) / 2 - span / 2) / step) * step
  const baseline = Math.max(0, Math.min(100 - span, centered))
  return {
    baseline,
    ticks: Array.from({ length: 5 }, (_, index) => baseline + index * step),
    height: (rate: number) => (rate - baseline) / span * 100 + '%',
  }
}

export function RSCBars({ records }: Pick<Performance, 'records'>) {
  if (!records.length) return <p>No RSCs with a recovery percentage for these filters.</p>
  const axis = recoveryAxis(records.map(row => Number(row.recovery_pct)))
  return <>
    <div className={styles.legend}>
      {recoveryBands.map(band => <span key={band.minimum}><i style={{ background: band.color }} />{band.label}</span>)}
    </div>
    <div className={styles.scroll}>
      <div className={styles.ranking} style={{ minWidth: records.length * 82 }}>
        {axis.ticks.map(value =>
          <span key={value} style={{ bottom: axis.height(value) }}>{value}%</span>)}
        <div className={styles.bars}>
          {records.map(row => {
            const rate = Number(row.recovery_pct)
            const height = axis.height(rate)
            const band = recoveryBands.find(item => rate >= item.minimum)
            return <div key={row.rsc_number} tabIndex={0}>
              <span className={styles.detail}>{row.rsc_number} · {dateLabel(row.as_of)}<br />
                Recovered {money(row.recovered)}<br />Shrink {money(row.lost)}</span>
              <b style={{ bottom: height }}>{rate.toFixed(1)}%</b>
              <div style={{ height, backgroundColor: band?.color }} />
              <small>{row.rsc_number}</small>
            </div>
          })}
        </div>
      </div>
    </div>
  </>
}
