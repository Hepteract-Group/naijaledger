import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

vi.mock("react-force-graph-2d", () => ({
  default: (props: {
    graphData?: { nodes?: { id: string; name?: string; kind?: string; labels?: string[] }[] };
    onNodeClick?: (node: { id: string; name?: string; kind?: string; labels?: string[] }) => void;
  }) => (
    <div data-testid="graph-canvas-mock">
      {(props.graphData?.nodes ?? []).map((node) => (
        <button key={node.id} type="button" onClick={() => props.onNodeClick?.(node)}>
          canvas:{node.name ?? node.id}
        </button>
      ))}
    </div>
  ),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

function renderGraph(): void {
  window.history.pushState({}, "", "/graph");
  render(<App />);
}

function stubMatchMedia(): void {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
}

function stubObservers(): void {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
}

const liveNode = {
  id: "t-live",
  labels: ["Tender"],
  name: "Live road",
  kind: "tender" as const,
};

function stubGraphFetch(
  handler: (url: string) => Record<string, unknown>,
): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo) => {
    const url = String(input);
    if (url.includes("/v1/graph/subgraph")) {
      return { ok: true, json: async () => handler(url) };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function subgraphUrls(fetchMock: ReturnType<typeof vi.fn>): string[] {
  return fetchMock.mock.calls
    .map((call) => String(call[0]))
    .filter((url) => url.includes("/v1/graph/subgraph"));
}

describe("Graph archive filters", () => {
  it("refetches when kind chips change", async () => {
    stubMatchMedia();
    stubObservers();
    const fetchMock = stubGraphFetch(() => ({
      id: "live",
      title: "Live finance graph",
      demo: false,
      available: true,
      nodes: [liveNode],
      links: [],
    }));
    renderGraph();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Awards" }));
    await waitFor(() => {
      expect(subgraphUrls(fetchMock).some((url) => url.includes("kind=party"))).toBe(true);
    });
    const latest = subgraphUrls(fetchMock).at(-1) ?? "";
    expect(latest).toContain("kind=party");
    expect(latest).toContain("kind=tender");
    expect(latest).toContain("kind=contract");
    expect(latest).not.toContain("kind=award");
  });

  it("sends state on refetch and does not copy the state name into search", async () => {
    stubMatchMedia();
    stubObservers();
    const fetchMock = stubGraphFetch((url) => ({
      id: "live",
      title: "Live finance graph",
      demo: false,
      available: true,
      nodes: url.includes("state=EK") ? [{ ...liveNode, name: "Ekiti road" }] : [liveNode],
      links: [],
    }));
    renderGraph();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("State"), { target: { value: "EK" } });
    await waitFor(() => {
      expect(subgraphUrls(fetchMock).some((url) => url.includes("state=EK"))).toBe(true);
    });
    expect(screen.queryByText(/state filter seeds search/i)).toBeNull();
    expect(
      (screen.getByPlaceholderText(/search people, orgs, contracts/i) as HTMLInputElement).value,
    ).toBe("");
    expect(await screen.findByRole("button", { name: /canvas:Ekiti road/i })).toBeTruthy();
  });

  it("searches the archive and seeds from a chosen hit", async () => {
    stubMatchMedia();
    stubObservers();
    const fetchMock = stubGraphFetch((url) => {
      if (url.includes("seed_id=t2")) {
        return {
          id: "live-t2",
          title: "Neighborhood of t2",
          demo: false,
          available: true,
          nodes: [{ ...liveNode, id: "t2", name: "Market road" }],
          links: [],
        };
      }
      if (url.includes("q=Market")) {
        return {
          id: "live-search",
          title: "Live finance graph",
          demo: false,
          available: true,
          nodes: [],
          links: [],
          matches: [
            { id: "t1", kind: "tender", name: "Market stall" },
            { id: "t2", kind: "tender", name: "Market road" },
          ],
        };
      }
      return {
        id: "live",
        title: "Live finance graph",
        demo: false,
        available: true,
        nodes: [liveNode],
        links: [],
      };
    });
    renderGraph();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/search people, orgs, contracts/i), {
      target: { value: "Market" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByRole("button", { name: /Market road/i })).toBeTruthy();
    expect(screen.queryByText(/no stored connections match these filters/i)).toBeNull();
    expect(await screen.findByText(/several archive records match\. choose one/i)).toBeTruthy();
    expect(subgraphUrls(fetchMock).some((url) => url.includes("q=Market"))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Market road/i }));
    await waitFor(() => {
      expect(subgraphUrls(fetchMock).some((url) => url.includes("seed_id=t2"))).toBe(true);
    });
  });

  it("selects a canvas node without sending seed_id", async () => {
    stubMatchMedia();
    stubObservers();
    const fetchMock = stubGraphFetch(() => ({
      id: "live",
      title: "Live finance graph",
      demo: false,
      available: true,
      nodes: [liveNode],
      links: [],
    }));
    renderGraph();
    fireEvent.click(await screen.findByRole("button", { name: /canvas:Live road/i }));
    expect(await screen.findByText("Published contracting process")).toBeTruthy();
    expect(subgraphUrls(fetchMock).every((url) => !url.includes("seed_id="))).toBe(true);
  });

  it("shows search-unavailable without swapping in the sample", async () => {
    stubMatchMedia();
    stubObservers();
    stubGraphFetch((url) => {
      if (url.includes("q=Works")) {
        return {
          id: "search-unavailable",
          title: "Archive search unavailable",
          demo: false,
          available: true,
          search_unavailable: true,
          nodes: [],
          links: [],
          matches: [],
        };
      }
      return {
        id: "live",
        title: "Live finance graph",
        demo: false,
        available: true,
        nodes: [liveNode],
        links: [],
      };
    });
    renderGraph();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/search people, orgs, contracts/i), {
      target: { value: "Works" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search archive" }));
    expect(
      await screen.findByText(/search could not look through the archive just now/i),
    ).toBeTruthy();
    expect(screen.queryByText("Guided sample")).toBeNull();
  });
});
