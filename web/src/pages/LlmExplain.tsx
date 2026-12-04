import { useEffect, useRef, useState } from "react";

import { api, ApiFailure, failureText, type ChoiceModel, type S } from "../api/client";
import { hostOf, providerMessage } from "../model/llm";
import { Section } from "../ui";
import { zh } from "../zh";

type ExplainData = {
  paragraphs: S["Segment"][][];
  model: string;
};

const explainCache = new Map<string, ExplainData>();
const EXPLAIN_CACHE_SIZE = 8;

export function forgetExplanations(): void {
  explainCache.clear();
}

function rememberExplain(key: string, data: ExplainData): ExplainData {
  explainCache.delete(key);
  explainCache.set(key, data);
  while (explainCache.size > EXPLAIN_CACHE_SIZE) {
    explainCache.delete(explainCache.keys().next().value!);
  }
  return data;
}

export function LlmExplain(props: {
  solveKey: string;
  model: ChoiceModel;
  samples: number;
  seed: number;
  baseUrl: string;
  autoRun: boolean;
}) {
  const { solveKey, model, samples, seed, baseUrl, autoRun } = props;
  const [data, setData] = useState<ExplainData | null>(() => explainCache.get(solveKey) ?? null);
  const [busy, setBusy] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [error, setError] = useState<{
    rejected: boolean;
    message: string;
    category?: string;
    provider?: string | null;
  } | null>(null);
  const alive = useRef(true);
  const autoFired = useRef(false);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function generate() {
    setBusy(true);
    setError(null);
    setCollapsed(false);
    try {
      const res = await api.llmExplain(model, samples, seed);
      const saved = rememberExplain(solveKey, { paragraphs: res.paragraphs, model: res.model });
      if (alive.current) setData(saved);
    } catch (e) {
      if (!alive.current) return;
      if (e instanceof ApiFailure && e.error.code === "llm_output_rejected") {
        setError({
          rejected: true,
          message: zh.llmExplainRejected,
          category: e.error.issues?.[0]?.message,
        });
      } else {
        setError({
          rejected: false,
          message: failureText(e),
          provider: e instanceof ApiFailure ? providerMessage(e.error.issues) : null,
        });
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  useEffect(() => {
    if (autoRun && !explainCache.has(solveKey) && !autoFired.current) {
      autoFired.current = true;
      void generate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRun, solveKey]);

  return (
    <Section>
      <div className="llm-card">
        <div className="llm-card-head">
          <div className="llm-card-title">
            <span>{zh.llmExplainTitle}</span>
            <span className="badge">{zh.llmExplainBadge}</span>
          </div>
          <div className="btn-row">
            {data && (
              <button type="button" className="btn btn-plain btn-small" onClick={() => setCollapsed((c) => !c)}>
                {collapsed ? zh.llmExplainExpand : zh.llmExplainCollapse}
              </button>
            )}
            <button type="button" className="btn btn-tinted btn-small" disabled={busy} onClick={() => void generate()}>
              {busy && <span className="spinner spinner-small" aria-hidden />}
              {busy ? zh.llmExplainRunning : data ? zh.llmExplainRegenerate : zh.llmExplainGenerate}
            </button>
          </div>
        </div>
        <div className="llm-inline-note">{zh.llmExplainSending(hostOf(baseUrl))}</div>

        {error && (
          <div className="banner banner-red row-gap" role="alert">
            <div>
              <div>
                {error.message}
                {error.category ? `（${error.category}）` : ""}
              </div>
              {error.provider && (
                <details className="disclosure row-gap">
                  <summary>{zh.providerSaidTitle}</summary>
                  <pre className="provider-said">{error.provider}</pre>
                </details>
              )}
              <div className="btn-row row-gap">
                <button type="button" className="btn btn-tinted btn-small" disabled={busy} onClick={() => void generate()}>
                  {zh.llmExplainRetry}
                </button>
              </div>
            </div>
          </div>
        )}

        {data && !collapsed && (
          <>
            <div className="llm-paragraphs fade-in">
              {data.paragraphs.map((segs, i) => (
                <p key={i}>
                  {segs.map((seg, j) =>
                    seg.kind === "fact" ? (
                      <mark className="llm-fact" data-fact-key={seg.key ?? undefined} key={j}>
                        {seg.text}
                      </mark>
                    ) : (
                      <span className="llm-prose" key={j}>
                        {seg.text}
                      </span>
                    ),
                  )}
                </p>
              ))}
            </div>
            <p className="llm-attribution">{zh.llmExplainAttribution(data.model)}</p>
          </>
        )}
      </div>
    </Section>
  );
}
