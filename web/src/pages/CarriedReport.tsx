import { useEffect, useRef } from "react";

import type { CarriedReport as Report } from "../model/carried";
import { fmtDayTime } from "../model/format";
import { Section } from "../ui";
import { zh } from "../zh";

/**
 * What a new decision brought from the last one, item by item, shown before it is filled in.
 * Every sentence is the service's: what was carried, and what was not and why. Nothing is
 * carried unless the person asked for it on the form, so this is only shown then.
 */
export function CarriedReport(props: { report: Report; onContinue: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // This stands where a form or a list was: start reading from the top.
    window.scrollTo(0, 0);
    heading.current?.focus();
  }, []);
  const { from, items } = props.report;
  const carried = items.filter((item) => item.carried);
  const waiting = items.filter((item) => !item.carried);
  return (
    <main className="page fade-in">
      <h1 className="large-title" tabIndex={-1} ref={heading}>
        {zh.madeTitle}
      </h1>
      <p className="lead">{zh.madeLead(from.title || zh.untitled, fmtDayTime(from.updated_at))}</p>

      <Section title={zh.carriedTitle(carried.length)}>
        <ul className="group lines">
          {carried.length === 0 && <li className="row row-secondary">{zh.carriedNone}</li>}
          {carried.map((item) => (
            <li className="row" key={item.target} data-target={item.target}>
              <span className="line-text carried-line">{item.text}</span>
            </li>
          ))}
        </ul>
      </Section>

      {waiting.length > 0 && (
        <Section title={zh.notCarriedTitle(waiting.length)} footer={zh.notCarriedFooter}>
          <ul className="group lines">
            {waiting.map((item) => (
              <li className="row" key={item.target} data-target={item.target}>
                <span className="line-text carried-line">{item.text}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <div className="btn-row">
        <button type="button" className="btn btn-large" onClick={props.onContinue}>
          {zh.startFilling}
        </button>
      </div>
    </main>
  );
}
