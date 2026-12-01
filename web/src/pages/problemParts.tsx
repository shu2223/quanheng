// Pieces shared by the pages that show what a problem file says.
import type { ReactNode } from "react";

import { api, failureText, type Finding, type ProblemFile, type S } from "../api/client";
import type { Basis } from "../model/draft";
import { webAddress } from "../model/problem";
import { saveBlob } from "../ui";
import { zh } from "../zh";

const KIT_FILE = "quanheng-problem-kit.zip";

/** Fetch the authoring kit and hand it to the browser as a download. */
export async function downloadKit(toast: (message: string) => void): Promise<void> {
  try {
    saveBlob(await api.kit(), KIT_FILE);
  } catch (e) {
    toast(failureText(e));
  }
}

export type Sources = Map<string, S["ProblemSource"]>;

export function sourcesOf(problem: ProblemFile | null): Sources {
  return new Map((problem?.sources ?? []).map((source) => [source.id, source]));
}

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

/** Text an author wrote, shown as it is: plain text, line breaks kept, never markup. */
export function Prose(props: { children: string; className?: string }) {
  return <div className={`prose ${props.className ?? ""}`}>{props.children}</div>;
}

/** A small caption with what it captions underneath. */
export function Captioned(props: { caption: string; children: ReactNode }) {
  return (
    <div className="captioned">
      <div className="caption">{props.caption}</div>
      {props.children}
    </div>
  );
}

/** The title of a source: a link when it has a web address. It opens in a new window and
 * says nothing about where the visitor came from. */
export function SourceTitle(props: { title: string; url?: string | null }) {
  const url = webAddress(props.url);
  if (url === null) return <>{props.title}</>;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
      {props.title}
    </a>
  );
}

/** Why the author suggests a value: the reason, then the quotes, each marked as unverified. */
export function BasisView(props: { basis: Basis }) {
  const { basis } = props;
  return (
    <div className="basis">
      <Captioned caption={zh.reason}>
        <Prose>{basis.reason}</Prose>
      </Captioned>
      {basis.quotes.map((quote, i) => (
        <Captioned caption={zh.quoteUnverified} key={i}>
          <blockquote className="quote">
            <Prose>{quote.text}</Prose>
            <footer>
              <SourceTitle title={quote.source.title} url={quote.source.url} />
              {quote.source.publisher && ` · ${quote.source.publisher}`}
              {` · ${zh.accessedOn(quote.source.accessed)}`}
            </footer>
          </blockquote>
        </Captioned>
      ))}
    </div>
  );
}

/** What the checker found: rule, place, what is wrong, how to put it right. */
export function Findings(props: { findings: Finding[] }) {
  return (
    <ul className="group lines">
      {props.findings.map((found, i) => (
        <li className="row-block finding" key={i}>
          <div className="finding-head">
            <span className={`badge ${found.level === "error" ? "badge-red" : "badge-orange"}`}>
              {found.rule} {zh.findingLevels[found.level]}
            </span>
            <code className="finding-loc">{found.loc || zh.wholeFile}</code>
          </div>
          <Prose>{found.message}</Prose>
          <Prose className="row-secondary">{`${zh.fixLabel}：${found.fix}`}</Prose>
        </li>
      ))}
    </ul>
  );
}
