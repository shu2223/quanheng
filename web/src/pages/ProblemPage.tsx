import { useEffect, useState } from "react";

import { api, ApiFailure, failureText, type ProblemFile, type S } from "../api/client";
import type { Basis } from "../model/draft";
import { fmtExact, fmtWhen } from "../model/format";
import { sourcesAreOld } from "../model/problem";
import { go } from "../router";
import { ConfirmButton, Loading, NavBar, Section, useToast } from "../ui";
import { zh } from "../zh";
import { BasisView, Captioned, downloadKit, Findings, Prose, SourceTitle } from "./problemParts";

type Sources = Map<string, S["ProblemSource"]>;

/** A basis as the file writes it, with each quote's source looked up in the list of sources. */
export function resolveBasis(basis: S["ProblemBasis"], sources: Sources): Basis {
  return {
    reason: basis.reason,
    quotes: (basis.quotes ?? []).map((quote) => {
      const source = sources.get(quote.source);
      return {
        text: quote.text,
        source: {
          title: source?.title ?? quote.source,
          url: source?.url ?? null,
          publisher: source?.publisher ?? "",
          accessed: source?.accessed ?? "",
        },
      };
    }),
  };
}

function withUnit(value: number, unit: string): string {
  return unit ? `${fmtExact(value)} ${unit}` : fmtExact(value);
}

function TextList(props: { caption: string; items: string[] }) {
  if (props.items.length === 0) return null;
  return (
    <div className="row-block">
      <Captioned caption={props.caption}>
        <ul className="plain-list">
          {props.items.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      </Captioned>
    </div>
  );
}

function CriterionCard(props: { criterion: S["ProblemCriterion"]; sources: Sources }) {
  const c = props.criterion;
  const input = c.input;
  return (
    <div className="group card-gap">
      <div className="row">
        <strong className="row-grow card-title">{c.name}</strong>
        <span className="badge">
          {input.type === "number" ? zh.numberInput : zh.levelsInput}
          {input.type === "number" && input.unit && ` · ${input.unit}`}
        </span>
      </div>
      <div className="row-block">
        <Captioned caption={zh.definition}>
          <Prose>{c.definition}</Prose>
        </Captioned>
        <Captioned caption={zh.why}>
          <Prose>{c.why}</Prose>
        </Captioned>
        <Captioned caption={zh.howToGet}>
          <Prose>{c.how_to_get}</Prose>
        </Captioned>
      </div>
      {input.type === "number" ? (
        <>
          <div className="subhead">{zh.suggestedAnchors}</div>
          {(["bad", "good"] as const).map((side) => (
            <div className="row-block" key={side}>
              <div className="anchor-line">
                <span className="anchor-label">{side === "bad" ? zh.badLabel : zh.goodLabel}</span>
                <strong className="num">{withUnit(input[side].value, input.unit)}</strong>
              </div>
              <BasisView basis={resolveBasis(input[side].basis, props.sources)} />
            </div>
          ))}
          {input.typical && (
            <>
              <div className="subhead">{zh.typical}</div>
              <div className="row-block">
                <div className="anchor-line">
                  <strong className="num">
                    {fmtExact(input.typical.low)}–{withUnit(input.typical.high, input.unit)}
                  </strong>
                </div>
                <BasisView basis={resolveBasis(input.typical.basis, props.sources)} />
              </div>
            </>
          )}
          {input.usually_uncertain && <div className="row row-secondary">{zh.usuallyUncertain}</div>}
        </>
      ) : (
        <>
          <div className="subhead">{zh.levelsWorstFirst}</div>
          <ol className="lines">
            {input.levels.map((level) => (
              <li className="row" key={level.id}>
                <span className="line-text">
                  <span className="row-title">{level.label}</span>
                  {level.description && <Prose className="row-secondary">{level.description}</Prose>}
                </span>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}

function Detail(props: { detail: S["ProblemDetail"]; onDeleted: () => void }) {
  const toast = useToast();
  const { summary, warnings, decisions } = props.detail;
  const problem: ProblemFile = props.detail.problem;
  const now = new Date();
  const sources: Sources = new Map((problem.sources ?? []).map((s) => [s.id, s]));
  const nameOf = (id: string) => problem.criteria.find((c) => c.id === id)?.name ?? id;
  const constraints = problem.constraints ?? [];
  const dependencies = problem.dependencies ?? [];
  const excluded = problem.excluded ?? [];

  async function remove() {
    try {
      await api.removeProblem(summary.hash);
      toast(zh.deleted);
      props.onDeleted();
    } catch (e) {
      toast(failureText(e));
    }
  }

  return (
    <div className="fade-in">
      <h1 className="large-title">{problem.title}</h1>
      <p className="lead">
        {zh.problemByline(problem.authoring.author, problem.authoring.created, problem.version)}
        <code className="id-code">{problem.id}</code>
      </p>

      {summary.same_version_other && <div className="banner">{zh.sameVersionNotice}</div>}
      {sourcesAreOld(summary.earliest_accessed, now) && summary.earliest_accessed !== null && (
        <div className="banner banner-neutral">{zh.oldSourcesNotice(summary.earliest_accessed)}</div>
      )}

      <div className="btn-row section">
        <button type="button" className="btn btn-plain" onClick={() => void downloadKit(toast)}>
          {zh.downloadKit}
        </button>
      </div>

      <div className="banner banner-neutral">{zh.authorNotice}</div>

      <Section title={zh.summaryTitle}>
        <div className="group">
          <div className="row-block">
            <Prose>{problem.summary}</Prose>
          </div>
        </div>
      </Section>

      <Section title={zh.scopeTitle}>
        <div className="group">
          <TextList caption={zh.appliesTo} items={problem.scope.applies_to} />
          <TextList caption={zh.notFor} items={problem.scope.not_for ?? []} />
          <TextList caption={zh.assumptions} items={problem.scope.assumptions ?? []} />
        </div>
      </Section>

      <Section title={zh.options}>
        <div className="group">
          <div className="row-block">
            <Captioned caption={zh.optionNoun}>
              <div>{problem.options.noun}</div>
            </Captioned>
            <Captioned caption={zh.optionGuidance}>
              <Prose>{problem.options.guidance}</Prose>
            </Captioned>
          </div>
        </div>
      </Section>

      <Section title={zh.criteriaCount(problem.criteria.length)}>
        {problem.criteria.map((c) => (
          <CriterionCard key={c.id} criterion={c} sources={sources} />
        ))}
      </Section>

      {constraints.length > 0 && (
        <Section title={zh.suggestedConstraintsTitle} footer={zh.suggestedConstraintsFooter}>
          <ul className="group lines">
            {constraints.map((k, i) => (
              <li className="row-block" key={i}>
                <div className="row-title">
                  {nameOf(k.criterion)} {zh.constraintOps[k.op]}：{k.prompt}
                </div>
                <Prose className="row-secondary">{k.reason}</Prose>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {dependencies.length > 0 && (
        <Section title={zh.dependenciesTitle} footer={zh.dependenciesFooter}>
          <ul className="group lines">
            {dependencies.map((d, i) => (
              <li className="row-block" key={i}>
                <div className="row-title">{zh.pairOf(nameOf(d.criteria[0]!), nameOf(d.criteria[1]!))}</div>
                <Prose className="row-secondary">{d.note}</Prose>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title={zh.excludedTitle} footer={zh.excludedFooter}>
        <ul className="group lines">
          {excluded.length === 0 && <li className="row row-secondary">{zh.excludedEmpty}</li>}
          {excluded.map((x, i) => (
            <li className="row-block" key={i}>
              <div className="row-title">{x.name}</div>
              <Prose className="row-secondary">{x.reason}</Prose>
            </li>
          ))}
        </ul>
      </Section>

      <Section title={zh.sourcesTitle} footer={zh.sourcesFooter}>
        <ul className="group lines">
          {sources.size === 0 && <li className="row row-secondary">{zh.sourcesEmpty}</li>}
          {[...sources.values()].map((source) => (
            <li className="row-block" key={source.id}>
              <div className="row-title">
                <SourceTitle title={source.title} url={source.url} />
              </div>
              <div className="row-secondary">
                {source.publisher && `${source.publisher} · `}
                {zh.accessedOn(source.accessed)}
              </div>
            </li>
          ))}
        </ul>
      </Section>

      {warnings.length > 0 && (
        <Section title={zh.warningsTitle} footer={zh.warningsFooter}>
          <Findings findings={warnings} />
        </Section>
      )}

      <Section title={zh.madeFromTitle}>
        <ul className="group lines">
          {decisions.length === 0 && <li className="row row-secondary">{zh.madeFromEmpty}</li>}
          {decisions.map((d) => (
            <li className="row row-flush" key={d.id}>
              <button
                type="button"
                className="row row-link row-grow"
                onClick={() => go({ page: "decision", id: d.id, step: d.valid ? "result" : "model" })}
              >
                <span className="row-grow">
                  <span className="row-title">{d.title || zh.untitled}</span>
                  <span className="row-secondary">
                    {fmtWhen(d.updated_at, now, zh.justNow)}
                    {!d.valid && ` · ${zh.unfinished}`}
                  </span>
                </span>
                <span className="chevron" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      </Section>

      <Section footer={zh.deleteProblemNote(summary.decisions)}>
        <div className="btn-row">
          <ConfirmButton label={zh.deleteProblem} confirmLabel={zh.confirmDelete} onConfirm={() => void remove()} />
        </div>
      </Section>
    </div>
  );
}

/** Everything a problem file says, as its author wrote it, and what was made from it. */
export function ProblemPage(props: { hash: string }) {
  const [detail, setDetail] = useState<S["ProblemDetail"] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const home = () => go({ page: "home" });

  useEffect(() => {
    let live = true;
    api.problem(props.hash).then(
      (d) => live && setDetail(d),
      (e: unknown) => live && setError(e instanceof ApiFailure ? e.message : zh.networkError),
    );
    return () => {
      live = false;
    };
  }, [props.hash]);

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: home }} />
      <main className="page">
        {error && <div className="center-state">{error}</div>}
        {!detail && !error && <Loading label="" />}
        {detail && <Detail detail={detail} onDeleted={home} />}
      </main>
    </>
  );
}
