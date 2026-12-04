import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";

import type { Num } from "./model/draft";
import { takeNavigation } from "./router";
import { inputText, parseNumber, parsePercent, percentText } from "./model/format";
import { zh } from "./zh";

// ---------- segmented control ----------

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
}

export function Segmented<T extends string>(props: {
  options: SegmentOption<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  small?: boolean;
}) {
  const index = Math.max(
    0,
    props.options.findIndex((o) => o.value === props.value),
  );
  const n = props.options.length;
  return (
    <div className={`segmented${props.small ? " segmented-small" : ""}`} role="group" aria-label={props.label}>
      <span
        className="segmented-thumb"
        aria-hidden
        style={{ width: `calc((100% - 4px) / ${n})`, transform: `translateX(${index * 100}%)` }}
      />
      {props.options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === props.value}
          disabled={o.disabled}
          onClick={() => props.onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---------- number field ----------

/**
 * A number input that keeps what the person is typing while they type, reports every valid
 * number as it changes, and on blur reports the value it had at focus and the value it ends with.
 */
export function NumberField(props: {
  value: Num;
  onChange: (value: Num) => void;
  onCommit?: (before: Num, after: Num) => void;
  label: string;
  placeholder?: string;
  invalid?: boolean;
  className?: string;
  /** The value is a share (0.15) shown and typed as a percent (15). */
  percent?: boolean;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const atFocus = useRef<Num>(null);
  const toText = props.percent ? percentText : inputText;
  const fromText = props.percent ? parsePercent : parseNumber;
  const text = editing ?? toText(props.value);
  const notNumber = editing !== null && editing.trim() !== "" && parseNumber(editing) === null;
  return (
    <input
      className={`field field-boxed field-number ${props.className ?? ""}`}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      spellCheck={false}
      aria-label={props.label}
      aria-invalid={props.invalid || notNumber}
      title={notNumber ? zh.notNumber : undefined}
      placeholder={props.placeholder}
      value={text}
      onFocus={(e) => {
        atFocus.current = props.value;
        setEditing(toText(props.value));
        e.currentTarget.select();
      }}
      onChange={(e) => {
        setEditing(e.target.value);
        props.onChange(fromText(e.target.value));
      }}
      onBlur={() => {
        setEditing(null);
        props.onCommit?.(atFocus.current, props.value);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
      }}
    />
  );
}

// ---------- switch ----------

export function Switch(props: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  /** The id of the text that says more about what is switched. */
  describedBy?: string;
  disabled?: boolean;
}) {
  return (
    <input
      type="checkbox"
      role="switch"
      className="switch"
      aria-label={props.label}
      aria-describedby={props.describedBy}
      disabled={props.disabled}
      checked={props.checked}
      onChange={(e) => props.onChange(e.target.checked)}
    />
  );
}

// ---------- section ----------

export function Section(props: {
  title?: ReactNode;
  aside?: ReactNode;
  lead?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  const headingId = useId();
  return (
    <section className="section" aria-labelledby={props.title ? headingId : undefined} id={props.id}>
      {(props.title || props.aside) && (
        <div className="section-header">
          {props.title && <h2 id={headingId}>{props.title}</h2>}
          {props.aside}
        </div>
      )}
      {props.lead && <p className="section-lead">{props.lead}</p>}
      {props.children}
      {props.footer && <div className="section-footer">{props.footer}</div>}
    </section>
  );
}

// ---------- navigation bar ----------

export function NavBar(props: { back?: { label: string; onClick: () => void }; center?: ReactNode; end?: ReactNode }) {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return (
    <header className="navbar" data-scrolled={scrolled}>
      <div className="navbar-inner">
        <div>
          {props.back && (
            <button type="button" className="navbar-back" onClick={props.back.onClick}>
              {props.back.label}
            </button>
          )}
        </div>
        <div className="navbar-center">{props.center}</div>
        <div className="navbar-end">{props.end}</div>
      </div>
    </header>
  );
}

// ---------- toasts ----------

interface ToastItem {
  id: number;
  message: string;
  shown: boolean;
}

const ToastContext = createContext<(message: string) => void>(() => {});

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider(props: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const show = useCallback((message: string) => {
    const id = next.current++;
    setItems((list) => [...list.filter((t) => t.shown).slice(-1), { id, message, shown: true }]);
    window.setTimeout(() => {
      setItems((list) => list.map((t) => (t.id === id ? { ...t, shown: false } : t)));
      window.setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), 220);
    }, 2800);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {props.children}
      <div className="toast-host" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className="toast" data-state={t.shown ? "shown" : "hidden"}>
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// ---------- spinner ----------

export function Loading(props: { label?: string }) {
  return (
    <div className="center-state" role="status">
      <div className="spinner" aria-hidden />
      <div>{props.label ?? zh.loading}</div>
    </div>
  );
}

// ---------- the title of a page ----------

/**
 * The large title of a page, which also names the browser tab. After a change of address the
 * focus goes to it, so that reading starts at the top of the new page, unless the focus is
 * still on something on the page: a step of the decision that was just chosen, a field that
 * took the focus itself. "Always" is for a page that stands in for a form just sent.
 */
export function PageTitle(props: {
  children: string;
  focus?: "after-navigation" | "always";
  /** What the browser tab says; null leaves it to the page around (a decision names its tab). */
  tab?: string | null;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useTabTitle(props.tab === undefined ? props.children : props.tab);
  useFocusOnArrival(heading, props.focus === "always");
  return (
    <h1 className="large-title" tabIndex={-1} ref={heading}>
      {props.children}
    </h1>
  );
}

/** Name the browser tab: "<name> · 权衡", or the app's name alone. Null changes nothing. */
export function useTabTitle(name: string | null): void {
  useEffect(() => {
    if (name === null) return;
    document.title = name === zh.appName || name === "" ? zh.appName : `${name} · ${zh.appName}`;
  }, [name]);
}

/** Give an element the focus when the page it heads was reached by a change of address and
 * the focus was lost on the way; or always. The element needs `tabIndex={-1}`. */
export function useFocusOnArrival(target: { current: HTMLElement | null }, always = false): void {
  useEffect(() => {
    const navigated = takeNavigation();
    const active = document.activeElement;
    const lost = active === null || active === document.body || !active.isConnected;
    if (always || (navigated && lost)) target.current?.focus();
  }, [always, target]);
}

// ---------- a button that asks once more ----------

/**
 * For actions that take something away: the first press arms it and changes its label, the
 * second one acts. The second press of a double click does not count: the two presses must
 * be two decisions. It stays armed until focus moves on, something else is pressed, or
 * Escape is pressed. There is no timer: someone who reads slowly, or uses a switch or a
 * screen reader, gets as long as they need.
 */
export function ConfirmButton(props: {
  label: string;
  confirmLabel: string;
  onConfirm: () => void;
  /** How it looks before it is armed: a quiet word in a list, or plainly destructive. */
  tone?: "quiet" | "destructive";
}) {
  const [armed, setArmed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const idle = props.tone === "destructive" ? "btn-destructive" : "btn-quiet";
  useEffect(() => {
    if (!armed) return;
    // Not every browser gives a button the focus when it is pressed, so losing the focus
    // cannot be the only way to disarm: a press anywhere else does it, too.
    const elsewhere = (e: PointerEvent) => {
      if (!button.current?.contains(e.target as Node)) setArmed(false);
    };
    document.addEventListener("pointerdown", elsewhere);
    return () => document.removeEventListener("pointerdown", elsewhere);
  }, [armed]);
  return (
    <button
      ref={button}
      type="button"
      className={`btn ${armed ? "btn-danger" : idle}`}
      onClick={(e) => {
        e.stopPropagation();
        if (!armed) setArmed(true);
        // `detail` counts the presses of a multiple click; from the keyboard it is 0.
        else if (e.detail <= 1) props.onConfirm();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") setArmed(false);
      }}
      onBlur={() => setArmed(false)}
    >
      {armed ? props.confirmLabel : props.label}
    </button>
  );
}

// ---------- saving a file ----------

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// ---------- copying text ----------

/**
 * Put text on the clipboard. The clipboard API first; where a browser refuses it, the older
 * way of copying a selection. False when neither worked, so the caller can show the text.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // fall through to the selection
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    area.remove();
  }
}
