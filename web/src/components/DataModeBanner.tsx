type DataMode = "demo" | "live" | "empty" | "waiting";

type DataModeBannerProps = {
  mode: DataMode;
  message: string;
  /** Override the default pill text (e.g. Guided sample, Waiting on ingest). */
  pill?: string;
};

const DEFAULT_PILL: Record<DataMode, string> = {
  demo: "Guided sample",
  live: "Live",
  empty: "Ledger empty",
  waiting: "Waiting on ingest",
};

export function DataModeBanner({ mode, message, pill }: DataModeBannerProps) {
  return (
    <p className={`data-banner data-banner--${mode}`} role="status">
      <span className="data-banner__pill">{pill ?? DEFAULT_PILL[mode]}</span>
      <span>{message}</span>
    </p>
  );
}
