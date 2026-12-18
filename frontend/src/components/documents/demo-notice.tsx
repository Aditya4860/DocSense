import { ArrowUpRight, Info } from "lucide-react";

const GITHUB_URL = process.env.NEXT_PUBLIC_GITHUB_URL;

/** Shown in place of the upload zone when the backend runs with DEMO_MODE. */
export function DemoNotice() {
  return (
    <div className="flex gap-3 rounded-xl border bg-muted/40 px-4 py-3.5">
      <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="space-y-1">
        <p className="font-medium">This public demo searches the sample documents only</p>
        <p className="text-muted-foreground">
          Uploads are turned off here. Run DocSense on your own machine to ask about your own PDFs.
          {GITHUB_URL ? (
            <>
              {" "}
              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-0.5 font-medium text-foreground underline-offset-4 hover:underline"
              >
                Setup instructions
                <ArrowUpRight aria-hidden className="size-3.5" />
              </a>
            </>
          ) : null}
        </p>
      </div>
    </div>
  );
}
