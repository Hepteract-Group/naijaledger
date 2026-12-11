/** Web graph document (E10.4 / spec 0029) — aligned with E6.4 labels. */

export type GraphNodeKind = "party" | "tender" | "award" | "contract";

/** Additive finance fields from live subgraph (#262). Blanks stay undefined. */
export type GraphNodeFinanceProps = {
  ocid?: string | null;
  value_amount?: number | null;
  currency?: string | null;
  awarded_at?: string | null;
  state_code?: string | null;
  state_name?: string | null;
  lga?: string | null;
  fiscal_year?: number | null;
};

export type GraphNodeDoc = {
  id: string;
  labels: string[];
  name: string;
  kind: GraphNodeKind;
} & GraphNodeFinanceProps;

export type GraphLinkDoc = {
  id: string;
  source: string;
  target: string;
  rel_type: string;
};

export type GraphDocument = {
  id: string;
  title: string;
  demo: boolean;
  nodes: GraphNodeDoc[];
  links: GraphLinkDoc[];
};

export type ForceGraphNode = {
  id: string;
  name: string;
  labels: string[];
  kind: GraphNodeKind;
} & GraphNodeFinanceProps;

export type ForceGraphLink = {
  id: string;
  source: string;
  target: string;
  rel_type: string;
};

export type ForceGraphData = {
  nodes: ForceGraphNode[];
  links: ForceGraphLink[];
};

function pickFinanceProps(node: GraphNodeDoc): GraphNodeFinanceProps {
  return {
    ocid: node.ocid,
    value_amount: node.value_amount,
    currency: node.currency,
    awarded_at: node.awarded_at,
    state_code: node.state_code,
    state_name: node.state_name,
    lga: node.lga,
    fiscal_year: node.fiscal_year,
  };
}

export function toForceGraphData(doc: GraphDocument): ForceGraphData {
  return {
    nodes: doc.nodes.map((node) => ({
      id: node.id,
      name: node.name,
      labels: node.labels,
      kind: node.kind,
      ...pickFinanceProps(node),
    })),
    links: doc.links.map((link) => ({
      id: link.id,
      source: link.source,
      target: link.target,
      rel_type: link.rel_type,
    })),
  };
}
