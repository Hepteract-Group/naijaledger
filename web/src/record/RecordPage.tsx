import type { ReactNode } from "react";
import { Link } from "react-router-dom";

type RecordPageProps = {
  backHref: string;
  backLabel: string;
  kicker: string;
  title: string;
  lede?: string;
  children?: ReactNode;
};

export function RecordPage({
  backHref,
  backLabel,
  kicker,
  title,
  lede,
  children,
}: RecordPageProps) {
  return (
    <div className="page page--record">
      <p className="record-page__back">
        <Link to={backHref}>{backLabel}</Link>
      </p>
      <p className="page__kicker">{kicker}</p>
      <h1 className="page__title">{title}</h1>
      {lede ? <p className="page__lede">{lede}</p> : null}
      {children}
      <p className="record-page__sources">
        <Link to="/sources">Browse sources</Link>
      </p>
    </div>
  );
}

export function MissingRecordPage({
  backHref,
  backLabel,
  kicker,
  sentence,
}: {
  backHref: string;
  backLabel: string;
  kicker: string;
  sentence: string;
}) {
  return <RecordPage backHref={backHref} backLabel={backLabel} kicker={kicker} title={sentence} />;
}
