import { ArrowUpRight, Info, LockKeyhole } from "lucide-react";

import { formatMinutes, plural } from "@/lib/format";

const GITHUB_URL = process.env.NEXT_PUBLIC_GITHUB_URL;

function SetupLink() {
  if (!GITHUB_URL) return null;
  return (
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
  );
}

interface DemoNoticeProps {
  maxDocuments: number;
  ttlMinutes: number;
}

/** How uploads work on the public demo (DEMO_MODE): private to this browser and temporary. */
export function DemoNotice({ maxDocuments, ttlMinutes }: DemoNoticeProps) {
  const uploadsOff = maxDocuments === 0;
  const Icon = uploadsOff ? Info : LockKeyhole;
  return (
    <div className="flex gap-3 rounded-xl border bg-muted/40 px-4 py-3.5">
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="space-y-1">
        <p className="font-medium">
          {uploadsOff
            ? "This public demo searches the sample documents only"
            : "Your uploads are private to this browser, and temporary"}
        </p>
        <p className="text-muted-foreground">
          {uploadsOff
            ? "Uploads are turned off here. Run DocSense on your own machine to ask about your own PDFs."
            : `Only you can see and search them, alongside the samples. Each is deleted ${formatMinutes(ttlMinutes)} after upload, or sooner if the server restarts; you can keep ${plural(maxDocuments, "PDF")} at a time. To keep documents, run DocSense on your own machine.`}
          <SetupLink />
        </p>
      </div>
    </div>
  );
}
