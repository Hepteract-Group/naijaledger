import {
  currentPage,
  offsetForPage,
  totalPages,
  visiblePageNumbers,
} from "../pagination/pageNumbers";

type NumberedPagerProps = {
  total: number;
  pageSize: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
  copy?: string;
  label?: string;
};

export function NumberedPager({
  total,
  pageSize,
  offset,
  onOffsetChange,
  copy,
  label = "Pages",
}: NumberedPagerProps) {
  const pages = totalPages(total, pageSize);
  const page = currentPage(offset, pageSize);
  if (pages <= 0) {
    return null;
  }

  const canGoPrev = page > 1;
  const canGoNext = page < pages;
  const numbers = visiblePageNumbers(page, pages);

  return (
    <nav className="numbered-pager" aria-label={label}>
      <div className="numbered-pager__controls">
        <button
          type="button"
          className="btn btn--ghost"
          disabled={!canGoPrev}
          onClick={() => onOffsetChange(offsetForPage(page - 1, pageSize))}
        >
          Previous
        </button>
        <ol className="numbered-pager__pages">
          {numbers.map((value, index) =>
            value == null ? (
              <li key={`gap-${index}`} className="numbered-pager__gap" aria-hidden="true">
                …
              </li>
            ) : (
              <li key={value}>
                <button
                  type="button"
                  className={
                    value === page
                      ? "numbered-pager__page numbered-pager__page--current"
                      : "numbered-pager__page"
                  }
                  aria-current={value === page ? "page" : undefined}
                  aria-label={`Page ${value}`}
                  disabled={value === page}
                  onClick={() => onOffsetChange(offsetForPage(value, pageSize))}
                >
                  {value}
                </button>
              </li>
            ),
          )}
        </ol>
        <button
          type="button"
          className="btn btn--ghost"
          disabled={!canGoNext}
          onClick={() => onOffsetChange(offsetForPage(page + 1, pageSize))}
        >
          Next
        </button>
      </div>
      <p className="numbered-pager__status">
        Page {page} of {pages}
        {copy ? ` · ${copy}` : ""}
      </p>
    </nav>
  );
}
