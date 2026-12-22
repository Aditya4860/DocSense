"use client";

import { DemoNotice } from "@/components/documents/demo-notice";
import { DocumentsTable } from "@/components/documents/documents-table";
import { UploadZone } from "@/components/documents/upload-zone";
import { plural } from "@/lib/format";
import { canUpload, useDocuments, useHealth } from "@/lib/queries";
import type { DocumentInfo } from "@/lib/types";

const DEFAULT_MAX_UPLOAD_MB = 20;

export default function DocumentsPage() {
  const { data: health } = useHealth();
  const { data: documents } = useDocuments();
  const ready = documents?.filter((d) => d.status === "ready").length ?? 0;
  const demo = health?.demo_mode ?? false;
  const uploads = canUpload(health);
  // On the demo a visitor deletes only their own uploads, the ones with an expiry.
  const deletable = (document: DocumentInfo) => !demo || document.expires_at !== null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-5xl space-y-6 px-4 py-8 lg:px-6">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
          <p className="text-muted-foreground">
            {documents
              ? `${plural(ready, "document")} ready to search.${uploads ? " New uploads are parsed, chunked and indexed in the background." : ""}`
              : "PDFs you can ask questions about."}
          </p>
        </div>
        {health?.demo_mode ? (
          <DemoNotice maxDocuments={health.visitor_max_documents} ttlMinutes={health.visitor_ttl_minutes} />
        ) : null}
        {uploads ? (
          <UploadZone
            maxMb={health?.max_upload_mb ?? DEFAULT_MAX_UPLOAD_MB}
            maxPages={health?.max_upload_pages ?? 0}
          />
        ) : null}
        <DocumentsTable deletable={uploads ? deletable : undefined} />
      </div>
    </div>
  );
}
