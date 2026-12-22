import { apiGet } from "./client";
import type { GraphDocument, GraphNodeKind } from "../graph/types";

export type PublicGraphMatch = {
  id: string;
  kind: GraphNodeKind;
  name: string;
};

export type PublicGraphDocument = GraphDocument & {
  available: boolean;
  matches?: PublicGraphMatch[];
  search_unavailable?: boolean;
  filters_applied?: {
    kind?: string[] | null;
    state?: string | null;
    q?: string | null;
    seed_id?: string | null;
  };
};

export type GraphSubgraphParams = {
  seed_id?: string;
  limit?: number;
  kind?: GraphNodeKind[];
  state?: string;
  q?: string;
};

export function graphSubgraphQuery(params: GraphSubgraphParams = {}): string {
  const search = new URLSearchParams();
  if (params.limit != null) {
    search.set("limit", String(params.limit));
  }
  if (params.seed_id) {
    search.set("seed_id", params.seed_id);
  }
  if (params.state) {
    search.set("state", params.state);
  }
  if (params.q) {
    search.set("q", params.q);
  }
  for (const kind of params.kind ?? []) {
    search.append("kind", kind);
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export function fetchGraphSubgraph(params: GraphSubgraphParams = {}): Promise<PublicGraphDocument> {
  return apiGet<PublicGraphDocument>(`/v1/graph/subgraph${graphSubgraphQuery(params)}`);
}

export function toGraphDocument(doc: PublicGraphDocument): GraphDocument {
  return {
    id: doc.id,
    title: doc.title,
    demo: doc.demo,
    nodes: doc.nodes,
    links: doc.links,
  };
}
