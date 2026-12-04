// The parts every model's page shares for a number the person writes: the input that takes a
// value, a range or a three-point estimate, where the number came from, and where a problem is.
import { emptyValue, type DraftQuantity, type DraftValue, type Issue, type Kind, type Num } from "../model/draft";
import { NumberField } from "../ui";
import { zh } from "../zh";

/** What the input needs of a number: a choice cell has a level besides, a timing input has none. */
export interface EditableQuantity {
  value: DraftValue;
  unit: string;
  source: DraftQuantity["source"];
  confirmed: boolean;
  level?: string | null;
}

export function convertValue(v: DraftValue, kind: Kind): DraftValue {
  if (v.kind === kind) return v;
  const low = v.kind === "exact" ? v.value : v.low;
  const high = v.kind === "exact" ? null : v.high;
  if (kind === "exact") return { kind, value: low };
  if (kind === "range") return { kind, low, high };
  return { ...emptyValue("three_point"), low, high } as DraftValue;
}

export function IssueText(props: { issue?: Issue; reveal: boolean }) {
  const p = props.issue;
  if (!p || (!props.reveal && p.message === zh.required)) return null;
  return <div className="field-error">{p.message}</div>;
}

export function shown(p: Issue | undefined, reveal: boolean): boolean {
  return !!p && (reveal || p.message !== zh.required);
}

/** Bring the nearest thing on the page marked with this place, or one around it, into view. */
export function scrollToPath(path: string): void {
  const parts = path.split(".");
  for (let n = parts.length; n > 0; n--) {
    const el = document.querySelector(`[data-path="${parts.slice(0, n).join(".")}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
  }
}

/** One number: its way of being written, and its input fields. */
export function QuantityField<Q extends EditableQuantity>(props: {
  q: Q;
  unit: string;
  label: string;
  onChange: (q: Q) => void;
  invalid: boolean;
  /** The number is a share, typed and shown as a percent. */
  percent?: boolean;
}) {
  const { q } = props;
  const v = q.value;
  // A choice cell also forgets a level chosen before; a number without a level has none to forget.
  const forgetLevel = "level" in q ? { level: null } : {};
  // Typing your own value replaces whatever an LLM or a file proposed: the number is a plain
  // number from here on.
  const edit = (value: DraftValue) =>
    props.onChange({ ...q, value, source: { type: "user_input" }, confirmed: false, ...forgetLevel });
  const field = (name: string, x: Num, set: (n: Num) => DraftValue) => (
    <NumberField
      label={name ? `${props.label} ${name}` : props.label}
      value={x}
      onChange={(n) => edit(set(n))}
      invalid={props.invalid}
      percent={props.percent}
    />
  );
  return (
    <div className="quantity">
      <select
        className="select"
        aria-label={`${props.label}：写法`}
        value={v.kind}
        onChange={(e) => props.onChange({ ...q, value: convertValue(v, e.target.value as Kind), ...forgetLevel })}
      >
        <option value="exact">{zh.kinds.exact}</option>
        <option value="range">{zh.kinds.range}</option>
        <option value="three_point">{zh.kinds.three_point}</option>
      </select>
      {v.kind === "exact" && field("", v.value, (n) => ({ ...v, value: n }))}
      {v.kind === "range" && (
        <>
          {field(zh.low, v.low, (n) => ({ ...v, low: n }))}
          <span className="quantity-dash">–</span>
          {field(zh.high, v.high, (n) => ({ ...v, high: n }))}
        </>
      )}
      {v.kind === "three_point" && (
        <>
          {field(zh.low, v.low, (n) => ({ ...v, low: n }))}
          {field(zh.mode, v.mode, (n) => ({ ...v, mode: n }))}
          {field(zh.high, v.high, (n) => ({ ...v, high: n }))}
        </>
      )}
      {props.unit && <span className="unit">{props.unit}</span>}
    </div>
  );
}

/** Where a number came from, and the button that confirms it when it still waits for that. */
export function Provenance(props: { q: EditableQuantity; onConfirm: () => void }) {
  const s = props.q.source;
  if (s.type === "user_input") return null;
  const needs = (s.type === "quoted" || s.type === "llm_inferred") && !props.q.confirmed;
  return (
    <div className="provenance">
      <div className="btn-row" style={{ justifyContent: "space-between" }}>
        <span className={`badge ${s.type === "llm_inferred" ? "badge-orange" : "badge-blue"}`}>
          {zh.sources[s.type]}
          {!needs && (s.type === "quoted" || s.type === "llm_inferred") && ` · ${zh.confirmed}`}
        </span>
        {needs && (
          <button type="button" className="btn btn-tinted btn-small" onClick={props.onConfirm}>
            {zh.confirm}
          </button>
        )}
      </div>
      <div style={{ marginTop: 6 }}>
        {s.type === "quoted" && (
          <>
            {zh.quoteLabel}：<q>{s.quote}</q>
          </>
        )}
        {s.type === "llm_inferred" && `${zh.reasonLabel}：${s.reason}`}
        {s.type === "imported" && `${s.file} · ${s.location}`}
      </div>
    </div>
  );
}
