import { useEffect } from "react";

import type { S } from "../api/client";
import type { CarriedReport as Report, ReasonOf } from "../model/carried";
import { fmtDayTime } from "../model/format";
import { PageTitle, Section } from "../ui";
import { zh } from "../zh";

/**
 * What a new decision brought from the last one, item by item, shown before it is filled in.
 * Every sentence is the service's: what was carried, and what was not and why. Nothing is
 * carried unless the person asked for it on the form, so this is only shown then.
 */
/** Items carried or not, one per line, a carried reference value with the reason behind it. */
export function CarriedLines(props: { items: S["Carried"][]; reasonOf: ReasonOf; empty?: string }) {
  return (
    <ul className="group lines">
      {props.items.length === 0 && props.empty && <li className="row row-secondary">{props.empty}</li>}
      {props.items.map((item) => {
        const reason = item.carried ? props.reasonOf(item.target) : null;
        return (
          <li className="row-block" key={item.target} data-target={item.target}>
            <div className="line-text carried-line">{item.text}</div>
            {reason && <div className="row-secondary row-gap">{zh.carriedReason(reason)}</div>}
          </li>
        );
      })}
    </ul>
  );
}

export function CarriedReport(props: { report: Report; reasonOf: ReasonOf; onContinue: () => void }) {
  useEffect(() => {
    // This stands where a form or a list was: start reading from the top.
    window.scrollTo(0, 0);
  }, []);
  const { from, items } = props.report;
  const carried = items.filter((item) => item.carried);
  const waiting = items.filter((item) => !item.carried);
  return (
    <main className="page fade-in">
      <PageTitle focus="always">{zh.madeTitle}</PageTitle>
      <p className="lead">{zh.madeLead(from.title || zh.untitled, fmtDayTime(from.updated_at))}</p>

      <Section title={zh.carriedTitle(carried.length)}>
        <CarriedLines items={carried} reasonOf={props.reasonOf} empty={zh.carriedNone} />
      </Section>

      {waiting.length > 0 && (
        <Section title={zh.notCarriedTitle(waiting.length)} footer={zh.notCarriedFooter}>
          <CarriedLines items={waiting} reasonOf={props.reasonOf} />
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
