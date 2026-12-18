import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NumberedPager } from "./NumberedPager";

const here = dirname(fileURLToPath(import.meta.url));

afterEach(() => {
  cleanup();
});

describe("NumberedPager", () => {
  it("keeps the current page number visible when there is only one page", () => {
    render(
      <NumberedPager
        total={29}
        pageSize={50}
        offset={0}
        onOffsetChange={vi.fn()}
        label="Sources pages"
      />,
    );

    expect(screen.getByRole("button", { name: "Page 1" }).textContent).toBe("1");
    expect(screen.getByText("Page 1 of 1")).toBeTruthy();
  });

  it("paints the current page with defined theme tokens that contrast in light and dark", () => {
    const pagerCss = readFileSync(join(here, "../styles/pager.css"), "utf8");
    const tokensCss = readFileSync(join(here, "../styles/tokens.css"), "utf8");

    expect(pagerCss).not.toContain("var(--paper)");
    expect(pagerCss).toMatch(
      /\.numbered-pager__page--current[\s\S]*?background:\s*var\(--ink\);[\s\S]*?color:\s*var\(--bg\);/,
    );
    expect(tokensCss).toMatch(/\[data-theme="light"\][\s\S]*--bg:\s*#eef2ef;/);
    expect(tokensCss).toMatch(/\[data-theme="light"\][\s\S]*--ink:\s*#0b1611;/);
    expect(tokensCss).toMatch(/\[data-theme="dark"\][\s\S]*--bg:\s*#070d0a;/);
    expect(tokensCss).toMatch(/\[data-theme="dark"\][\s\S]*--ink:\s*#e8f2ec;/);
  });
});
