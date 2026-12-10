import { useId, useRef, useState } from "react";

import { api, ApiFailure, type ChoiceModel } from "../api/client";
import { hostOf, providerMessage, failureWithReason } from "../model/llm";
import { zh } from "../zh";
import type { OpDraft } from "./ResultStep";

const MAX_QUESTION_CHARS = 300;

export function AskWhatIf(props: {
  model: ChoiceModel;
  baseUrl: string;
  onApply: (ops: OpDraft[]) => void;
}) {
  const { model, baseUrl, onApply } = props;
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; provider?: string | null } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const inputId = useId();

  function insertName(name: string) {
    setNotice(null);
    setError(null);
    const el = inputRef.current;
    if (!el) {
      setQuestion((q) => (q + name).slice(0, MAX_QUESTION_CHARS));
      return;
    }
    const start = el.selectionStart ?? question.length;
    const end = el.selectionEnd ?? question.length;
    const next = (question.slice(0, start) + name + question.slice(end)).slice(0, MAX_QUESTION_CHARS);
    setQuestion(next);
    el.focus();
  }

  async function translate() {
    if (!question.trim()) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await api.llmWhatIf(model, question);
      if (res.ops.length === 0) {
        setNotice(zh.askWhatIfEmpty);
        return;
      }
      onApply(
        res.ops.map((item) => ({
          target: item.op.target,
          op: item.op.op,
          value: item.op.value ?? null,
          level: item.op.level ?? null,
          fromLlm: { quote: item.quote, text: item.text },
        })),
      );
    } catch (e) {
      const said = e instanceof ApiFailure ? providerMessage(e.error.issues) : null;
      setError({ message: failureWithReason(e), provider: said });
    } finally {
      setBusy(false);
    }
  }

  const chips = [
    ...model.options.map((o) => ({ key: `o-${o.id}`, name: o.name })),
    ...model.criteria.map((c) => ({ key: `c-${c.id}`, name: c.name })),
  ];

  return (
    <div className="row-block">
      <label className="caption" htmlFor={inputId}>
        {zh.askWhatIfLabel}
      </label>
      <div className="ask-row row-gap">
        <input
          id={inputId}
          ref={inputRef}
          type="text"
          maxLength={MAX_QUESTION_CHARS}
          className="field field-boxed row-grow"
          placeholder={zh.askWhatIfPlaceholder}
          value={question}
          onChange={(e) => {
            setQuestion(e.target.value);
            setNotice(null);
            setError(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (question.trim() && !busy) void translate();
            }
          }}
        />
        <button
          type="button"
          className="btn btn-tinted"
          disabled={!question.trim() || busy}
          onClick={() => void translate()}
        >
          {busy && <span className="spinner spinner-small" aria-hidden />}
          {busy ? zh.askWhatIfRunning : zh.askWhatIfBtn}
        </button>
      </div>
      <div className="llm-inline-note">{zh.askWhatIfSending(hostOf(baseUrl))}</div>
      {chips.length > 0 && (
        <div className="row-gap">
          <div className="row-secondary">{zh.askWhatIfInsertHint}</div>
          <div className="chip-row">
            {chips.map((c) => (
              <button key={c.key} type="button" className="chip" onClick={() => insertName(c.name)}>
                {c.name}
              </button>
            ))}
          </div>
        </div>
      )}
      {notice && (
        <div className="banner banner-neutral row-gap" role="status">
          {notice}
        </div>
      )}
      {error && (
        <div className="banner banner-red row-gap" role="alert">
          <div>
            <div>{error.message}</div>
            {error.provider && (
              <details className="inline-details">
                <summary>{zh.providerSaidTitle}</summary>
                <pre className="provider-said">{error.provider}</pre>
              </details>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
