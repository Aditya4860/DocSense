"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, FileUp, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { api } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { queryKeys } from "@/lib/queries";
import { cn } from "@/lib/utils";

interface Upload {
  id: number;
  name: string;
  size: number;
  progress: number;
  error: string | null;
  done: boolean;
}

let uploadIds = 0;

function rejection(file: File, maxMb: number): string | null {
  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!isPdf) return `${file.name} is not a PDF.`;
  if (file.size > maxMb * 1024 * 1024) return `${file.name} is larger than ${maxMb} MB.`;
  return null;
}

interface UploadZoneProps {
  maxMb: number;
  /** 0: no page limit. */
  maxPages: number;
}

export function UploadZone({ maxMb, maxPages }: UploadZoneProps) {
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploads, setUploads] = useState<Upload[]>([]);

  const update = (id: number, patch: Partial<Upload>) =>
    setUploads((list) => list.map((u) => (u.id === id ? { ...u, ...patch } : u)));

  const upload = async (file: File) => {
    const id = ++uploadIds;
    setUploads((list) => [
      { id, name: file.name, size: file.size, progress: 0, error: null, done: false },
      ...list,
    ]);
    try {
      await api.uploadDocument(file, (fraction) => update(id, { progress: fraction }));
      update(id, { done: true });
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Upload failed";
      update(id, { error: message });
      toast.error(message);
    }
  };

  const accept = (files: FileList | null) => {
    for (const file of Array.from(files ?? [])) {
      const problem = rejection(file, maxMb);
      if (problem) toast.error(problem);
      else void upload(file);
    }
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    accept(event.dataTransfer.files);
  };

  return (
    <div className="space-y-3">
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload PDFs: drop files here or press Enter to choose"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-6 py-10 text-center transition-colors outline-none hover:border-primary/50 hover:bg-accent/40 focus-visible:ring-3 focus-visible:ring-ring/50",
          dragging && "border-primary bg-primary/5",
        )}
      >
        <div className="flex size-10 items-center justify-center rounded-full bg-primary/10 text-primary">
          <FileUp aria-hidden className="size-5" />
        </div>
        <p className="font-medium">Drop PDFs here, or click to browse</p>
        <p className="text-xs text-muted-foreground">
          Multiple files allowed · up to {maxMb} MB{maxPages > 0 ? ` and ${maxPages} pages` : ""} each
        </p>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(event) => {
            accept(event.target.files);
            event.target.value = "";
          }}
        />
      </div>
      {uploads.length > 0 ? (
        <ul className="space-y-2" aria-label="Uploads">
          {uploads.map((item) => (
            <li key={item.id} className="flex items-center gap-3 rounded-lg border px-3 py-2">
              {item.error ? (
                <CircleAlert aria-hidden className="size-4 shrink-0 text-destructive" />
              ) : item.done ? (
                <CircleCheck aria-hidden className="size-4 shrink-0 text-emerald-600" />
              ) : (
                <FileUp aria-hidden className="size-4 shrink-0 text-muted-foreground" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate font-medium">{item.name}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {item.error ? "Failed" : item.done ? "Uploaded · indexing" : `${Math.round(item.progress * 100)}%`}
                  </span>
                </div>
                {item.error ? (
                  <p className="text-xs text-destructive">{item.error}</p>
                ) : (
                  <Progress value={item.progress * 100} className="mt-1.5 h-1" aria-label={`Uploading ${item.name}`} />
                )}
              </div>
              <span className="hidden text-xs text-muted-foreground sm:inline">{formatBytes(item.size)}</span>
              {item.done || item.error ? (
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label={`Dismiss ${item.name}`}
                  onClick={() => setUploads((list) => list.filter((u) => u.id !== item.id))}
                >
                  <X />
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
