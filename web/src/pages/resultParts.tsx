// The parts of a result page that every kind of model draws alike: the verdict card, the bars
// that reach to either side of zero, the histogram, and the lists of the engine's sentences.
// They take what to show; the sentences come from the engine and are never written here.
import { useRef } from "react";

import type { S } from "../api/client";
import { fmtPercent } from "../model/format";
import { Section, useFocusOnArrival } from "../ui";
import { zh } from "../zh";

/** A what-if value just past a tipping point, so that trying it actually flips the leader. */
export function pastTippingPoint(
  flipsAt: number,
  current: number,
  bounds?: readonly [number, number],
): number {
  const clamp = (x: number) => (bounds ? Math.min(bounds[1], Math.max(bounds[0], x)) : x);
  const step = Math.abs(flipsAt - current) * 0.02 || Math.abs(flipsAt) * 0.01 || 0.01;
  const raw = clamp(flipsAt < current ? flipsAt - step : flipsAt + step);
  const rounded = bounds && (raw === bounds[0] || raw === bounds[1]) ? raw : clamp(Number(raw.toPrecision(4)));
  const crossed = flipsAt < current ? rounded < flipsAt : rounded > flipsAt;
  return crossed ? rounded : raw;
}

// ---------- verdict ----------

/** One share of the bar under the verdict, and its place in the legend. */
export interface VerdictSegment {
  key: string;
  label: string;
  /** Its share, from 0 to 1. A share of 0 has no part of the bar, but is still in the legend. */
  value: number;
  color?: string;
  /** Hatched, not coloured: the share that is none of the ways. */
  hatch?: boolean;
  /** Said after the percent in the legend. */
  suffix?: string;
}

export function VerdictCardView(props: {
  title: string;
  headline: string;
  detail?: string;
  level: string;
  reminder: string;
  segments?: VerdictSegment[];
  barAriaLabel?: string;
  /** False where the verdict has no share to draw (every draw gave the same answer). */
  showBar?: boolean;
  notes?: string[];
}) {
  const { headline, detail } = props;
  const segments = props.segments ?? [];
  const heading = useRef<HTMLHeadingElement>(null);
  useFocusOnArrival(heading); // the result is where reading starts after "next step"
  return (
    <div className="verdict-card fade-in">
      <p className="verdict-question">{props.title}</p>
      <h1 className={`verdict-headline level-${props.level}`} tabIndex={-1} ref={heading}>
        {headline}
      </h1>
      {detail && <p className="verdict-detail">{detail}</p>}
      {props.showBar !== false && segments.length > 0 && (
        <>
          <div className="stack" role="img" aria-label={props.barAriaLabel}>
            {segments.map((s) =>
              s.value > 0 ? (
                <span
                  key={s.key}
                  className={s.hatch ? "hatch" : undefined}
                  style={s.hatch ? { flexGrow: s.value } : { flexGrow: s.value, background: s.color }}
                />
              ) : null,
            )}
          </div>
          <ul className="legend">
            {segments.map((s) => (
              <li key={s.key}>
                <span className={s.hatch ? "swatch hatch" : "swatch"} style={s.hatch ? undefined : { background: s.color }} />
                {s.label} <span className="num">{fmtPercent(s.value)}</span>
                {s.suffix}
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="verdict-reminder">{props.reminder}</p>
      {props.notes && props.notes.length > 0 && (
        <ul className="verdict-notes">
          {props.notes.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------- bars to either side of zero ----------

export interface DivergingItem {
  key: string;
  name: string;
  value: number;
  text: string;
}

/** What each thing contributes: a bar from the middle, to the right for what speaks for the
 * way on the right. */
export function DivergingBars(props: {
  title: string;
  lead?: string;
  footer?: string;
  leftLabel: string;
  rightLabel: string;
  items: DivergingItem[];
}) {
  const max = Math.max(...props.items.map((l) => Math.abs(l.value)), 1e-9);
  return (
    <Section title={props.title} lead={props.lead} footer={props.footer}>
      <div className="group">
        <div className="row-block">
          <div className="diverging">
            <span />
            <div className="diverging-axis" aria-hidden>
              <span>← {props.leftLabel}</span>
              <span>{props.rightLabel} →</span>
            </div>
            <span />
            {props.items.map((line) => {
              const width = (Math.abs(line.value) / max) * 50;
              const positive = line.value >= 0;
              return (
                <div key={line.key} style={{ display: "contents" }}>
                  <span>{line.name}</span>
                  <div className="diverging-track" aria-hidden>
                    <span
                      className="diverging-bar"
                      style={{
                        left: positive ? "50%" : `${50 - width}%`,
                        width: `${width}%`,
                        background: positive ? "var(--accent-fill)" : "var(--rival)",
                      }}
                    />
                  </div>
                  <span className="diverging-value">{line.text}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </Section>
  );
}

// ---------- histogram ----------

export interface HistogramMark {
  label: string;
  value: number;
  /** The number as written under the mark. */
  text: string;
}

export function DistributionHistogram(props: {
  title: string;
  footer?: string;
  ariaLabel: string;
  binEdges: number[];
  counts: number[];
  marks: HistogramMark[];
  /** The colour of the bars at or above zero, and below it. */
  positiveColor?: string;
  negativeColor?: string;
}) {
  const positive = props.positiveColor ?? "var(--accent-fill)";
  const negative = props.negativeColor ?? "var(--rival)";
  const W = 600;
  const H = 120;
  const top = 8;
  const base = 112;
  const lo = props.binEdges[0]!;
  const hi = props.binEdges[props.binEdges.length - 1]!;
  const span = hi - lo || 1;
  const x = (v: number) => ((v - lo) / span) * W;
  const peak = Math.max(...props.counts, 1);
  return (
    <Section title={props.title} footer={props.footer}>
      <div className="group">
        <div className="row-block">
          <svg className="histogram" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={props.ariaLabel}>
            {props.counts.map((c, i) => {
              const x0 = x(props.binEdges[i]!);
              const x1 = x(props.binEdges[i + 1]!);
              const h = (c / peak) * (base - top);
              const mid = (props.binEdges[i]! + props.binEdges[i + 1]!) / 2;
              return (
                <rect
                  key={i}
                  x={x0 + 1}
                  y={base - h}
                  width={Math.max(x1 - x0 - 2, 1)}
                  height={h}
                  rx={2}
                  fill={mid >= 0 ? positive : negative}
                  opacity={0.85}
                />
              );
            })}
            {lo < 0 && hi > 0 && (
              <line x1={x(0)} x2={x(0)} y1={top - 4} y2={base + 4} stroke="var(--label-3)" strokeDasharray="3 3" />
            )}
            <line x1={0} x2={W} y1={base} y2={base} stroke="var(--separator)" vectorEffect="non-scaling-stroke" />
            {props.marks.map((m) => (
              <line key={m.label} x1={x(m.value)} x2={x(m.value)} y1={base} y2={H} stroke="var(--label-2)" vectorEffect="non-scaling-stroke" />
            ))}
          </svg>
          <div className="histogram-marks" aria-hidden>
            {props.marks.map((m) => (
              <span key={m.label} style={{ left: `${(x(m.value) / W) * 100}%` }}>
                <span className="num">{m.text}</span>
                <span>{m.label}</span>
              </span>
            ))}
          </div>
        </div>
      </div>
    </Section>
  );
}

// ---------- sentence lists ----------

export function SentenceLines(props: {
  section: S["Section"];
  numbered?: boolean;
  onTry?: (line: S["Line"]) => void;
  canTry?: (line: S["Line"]) => boolean;
}) {
  const { section } = props;
  const List = props.numbered ? "ol" : "ul";
  return (
    <Section title={section.title}>
      <div className="group">
        {section.items.length > 0 && (
          <List className="lines">
            {section.items.map((line) => (
              <li className="row" key={line.text}>
                <span className="line-text">{line.text}</span>
                {props.onTry && props.canTry?.(line) && (
                  <button type="button" className="btn btn-tinted btn-small" onClick={() => props.onTry!(line)}>
                    {zh.tryThis}
                  </button>
                )}
              </li>
            ))}
          </List>
        )}
        {section.notes.length > 0 && (
          <ul className="lines">
            {section.notes.map((note) => (
              <li className="row row-secondary" key={note}>
                {note}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Section>
  );
}

/** The places a refusal names, in the service's words. */
export function IssueList(props: { issues: S["Issue"][] }) {
  if (props.issues.length === 0) return null;
  return (
    <ul className="plain-list issue-list">
      {props.issues.map((issue, i) => (
        <li key={i}>
          {issue.loc && <code className="finding-loc">{issue.loc}</code>} {issue.message}
        </li>
      ))}
    </ul>
  );
}
