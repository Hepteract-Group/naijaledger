import { formatMoneyFromKobo } from "../money/format";
import type { ForceGraphNode, GraphNodeKind } from "./types";

export type GraphSelectedFact = {
  label: string;
  value: string;
};

function placeLabel(node: ForceGraphNode): string | null {
  const state = node.state_name?.trim() || node.state_code?.trim() || "";
  const lga = node.lga?.trim() || "";
  if (state && lga) {
    return `${state} · ${lga}`;
  }
  if (state) {
    return state;
  }
  if (lga) {
    return lga;
  }
  return null;
}

function moneyFact(node: ForceGraphNode): GraphSelectedFact | null {
  const currency = node.currency?.trim();
  if (!currency) {
    return null;
  }
  const formatted = formatMoneyFromKobo(node.value_amount, currency);
  if (!formatted) {
    return null;
  }
  return { label: "Value", value: formatted };
}

/**
 * Civic facts for the Graph selected panel. Only stored values — never invent blanks.
 */
export function selectedFactsForNode(node: ForceGraphNode): GraphSelectedFact[] {
  const facts: GraphSelectedFact[] = [];
  const kind: GraphNodeKind = node.kind;

  switch (kind) {
    case "tender": {
      const money = moneyFact(node);
      if (money) {
        facts.push(money);
      }
      const place = placeLabel(node);
      if (place) {
        facts.push({ label: "Place", value: place });
      }
      if (node.fiscal_year != null) {
        facts.push({ label: "Fiscal year", value: String(node.fiscal_year) });
      }
      if (node.ocid?.trim()) {
        facts.push({ label: "OCID", value: node.ocid.trim() });
      }
      break;
    }
    case "award": {
      if (node.awarded_at?.trim()) {
        facts.push({ label: "Awarded", value: node.awarded_at.trim() });
      }
      const money = moneyFact(node);
      if (money) {
        facts.push(money);
      }
      break;
    }
    case "party":
    case "contract":
      break;
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }

  return facts;
}
