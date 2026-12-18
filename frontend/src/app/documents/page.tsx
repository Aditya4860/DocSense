"use client";

import { DemoNotice } from "@/components/documents/demo-notice";
import { DocumentsTable } from "@/components/documents/documents-table";
import { UploadZone } from "@/components/documents/upload-zone";
import { plural } from "@/lib/format";
import { useDocuments, useHealth } from "@/lib/queries";

const DEFAULT_MAX_UPLOAD_MB = 20;

export default function DocumentsPage() {
  const { data: health } = useHealth();
  const { data: documents } = useDocuments();
  const ready = documents?.filter((d) => d.status === "ready").length ?? 0;
  const demo = health?.demo_mode ?? false;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-5xl space-y-6 px-4 py-8 lg:px-6">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
          <p className="text-muted-foreground">
            {documents
              ? `${plural(ready, "document")} ready to search.${demo ? "" : " New uploads are parsed, chunked and indexed in the background."}`
              : "PDFs you can ask questions about."}
          </p>
        </div>
        {demo ? <DemoNotice /> : <UploadZone maxMb={health?.max_upload_mb ?? DEFAULT_MAX_UPLOAD_MB} />}
        <DocumentsTable canDelete={!demo} />
      </div>
    </div>
  );
}
