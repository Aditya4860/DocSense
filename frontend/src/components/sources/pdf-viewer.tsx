"use client";

import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs, type PageProps } from "react-pdf";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { findSnippetRanges, highlightItem, type ItemRanges } from "@/lib/highlight";

import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

type CustomTextRenderer = NonNullable<PageProps["customTextRenderer"]>;
type OnGetTextSuccess = NonNullable<PageProps["onGetTextSuccess"]>;

const ZOOM_STEPS = [0.75, 1, 1.25, 1.5, 2];

function useElementWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

const PageSkeleton = () => <Skeleton className="aspect-[1/1.3] w-full rounded-md" />;

interface PdfViewerProps {
  fileUrl: string;
  page: number;
  snippet: string;
}

/** One PDF page at a time, opened at `page` with `snippet` highlighted on that page. */
export function PdfViewer({ fileUrl, page, snippet }: PdfViewerProps) {
  const [containerRef, width] = useElementWidth<HTMLDivElement>();
  const [pageCount, setPageCount] = useState(0);
  const [pageNumber, setPageNumber] = useState(page);
  const [zoomIndex, setZoomIndex] = useState(1);
  const [ranges, setRanges] = useState<ItemRanges>(new Map());

  const onGetText: OnGetTextSuccess = ({ items }) => {
    const texts = items.map((item) => ("str" in item ? item.str : ""));
    setRanges(pageNumber === page ? findSnippetRanges(texts, snippet) : new Map());
  };

  const renderText: CustomTextRenderer = useCallback(
    ({ str, itemIndex }) => highlightItem(str, ranges.get(itemIndex)),
    [ranges],
  );

  const scrollToHighlight = () => {
    requestAnimationFrame(() =>
      containerRef.current
        ?.querySelector(".pdf-highlight")
        ?.scrollIntoView({ block: "center", behavior: "smooth" }),
    );
  };

  const zoom = ZOOM_STEPS[zoomIndex];
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-1 border-b px-2 py-1.5">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Previous page"
          disabled={pageNumber <= 1}
          onClick={() => setPageNumber((n) => n - 1)}
        >
          <ChevronLeft />
        </Button>
        <span className="min-w-20 text-center text-xs text-muted-foreground tabular-nums">
          Page {pageNumber} of {pageCount || "…"}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Next page"
          disabled={pageCount === 0 || pageNumber >= pageCount}
          onClick={() => setPageNumber((n) => n + 1)}
        >
          <ChevronRight />
        </Button>
        <div className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom out"
            disabled={zoomIndex === 0}
            onClick={() => setZoomIndex((i) => i - 1)}
          >
            <ZoomOut />
          </Button>
          <span className="w-10 text-center text-xs text-muted-foreground tabular-nums">
            {Math.round(zoom * 100)}%
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom in"
            disabled={zoomIndex === ZOOM_STEPS.length - 1}
            onClick={() => setZoomIndex((i) => i + 1)}
          >
            <ZoomIn />
          </Button>
        </div>
      </div>
      <div ref={containerRef} className="min-h-0 flex-1 overflow-auto bg-muted/40 p-3">
        <Document
          file={fileUrl}
          onLoadSuccess={({ numPages }) => setPageCount(numPages)}
          loading={<PageSkeleton />}
          error={<p className="p-4 text-center text-destructive">Could not load this PDF.</p>}
        >
          {width > 0 ? (
            <Page
              pageNumber={pageNumber}
              width={Math.max(width - 24, 200) * zoom}
              className="mx-auto w-fit overflow-hidden rounded-md shadow-sm"
              loading={<PageSkeleton />}
              onGetTextSuccess={onGetText}
              customTextRenderer={renderText}
              onRenderTextLayerSuccess={scrollToHighlight}
            />
          ) : null}
        </Document>
      </div>
    </div>
  );
}
