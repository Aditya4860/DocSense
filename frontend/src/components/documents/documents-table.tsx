"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileText, MessageSquareText, Trash2 } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { StatusBadge } from "@/components/documents/status-badge";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatBytes, formatDate, formatTime } from "@/lib/format";
import { isBusy, queryKeys, useDocuments } from "@/lib/queries";
import type { DocumentInfo } from "@/lib/types";

function DeleteButton({ document }: { document: DocumentInfo }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteDocument(document.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.documents });
      toast.success(`Deleted ${document.name}`);
    },
    onError: (error) => toast.error(error.message),
  });
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={`Delete ${document.name}`}
          disabled={isBusy(document) || remove.isPending}
          className="text-muted-foreground hover:text-destructive"
        >
          <Trash2 />
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this document?</AlertDialogTitle>
          <AlertDialogDescription>
            {document.name} and its {document.chunk_count} indexed passages will be removed. Past answers
            that cite it keep their text, but its pages can no longer be opened.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={() => remove.mutate()}>
            Delete
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** Opens the chat searching this document only. */
function AskButton({ document }: { document: DocumentInfo }) {
  return (
    <Button variant="ghost" size="icon-sm" asChild className="text-muted-foreground hover:text-primary">
      <Link href={`/?doc=${document.id}`} aria-label={`Ask about ${document.name}`} title="Ask about this document">
        <MessageSquareText />
      </Link>
    </Button>
  );
}

const COLUMNS = 6;

function SkeletonRows() {
  return [0, 1, 2].map((i) => (
    <TableRow key={i}>
      <TableCell colSpan={COLUMNS}>
        <Skeleton className="h-6 w-full" />
      </TableCell>
    </TableRow>
  ));
}

interface DocumentsTableProps {
  /** Which rows get a delete button; leave out for a read-only library. */
  deletable?: (document: DocumentInfo) => boolean;
}

function RowActions({ document, deletable }: { document: DocumentInfo } & DocumentsTableProps) {
  return (
    <div className="flex justify-end gap-0.5">
      {document.status === "ready" ? <AskButton document={document} /> : null}
      {deletable === undefined ? null : deletable(document) ? (
        <DeleteButton document={document} />
      ) : (
        // Keeps the ask buttons in one column when only some rows can be deleted.
        <span aria-hidden className="size-7" />
      )}
    </div>
  );
}

function Details({ document }: { document: DocumentInfo }) {
  const size = formatBytes(document.size_bytes);
  return (
    <p className="pl-6 text-xs text-muted-foreground">
      {document.expires_at ? `${size} · Private to you · deleted at ${formatTime(document.expires_at)}` : size}
    </p>
  );
}

export function DocumentsTable({ deletable }: DocumentsTableProps) {
  const { data: documents, isPending, isError, error } = useDocuments();

  if (isError) {
    return <p className="rounded-xl border p-6 text-center text-destructive">{error.message}</p>;
  }
  if (!isPending && documents.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 rounded-xl border p-10 text-center text-muted-foreground">
        <FileText aria-hidden className="size-8 opacity-50" />
        <p>No documents yet. Upload a PDF above to get started.</p>
      </div>
    );
  }
  return (
    <div className="overflow-hidden rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow className="bg-muted/40">
            <TableHead className="pl-4">Name</TableHead>
            <TableHead className="hidden text-right sm:table-cell">Pages</TableHead>
            <TableHead className="hidden text-right sm:table-cell">Chunks</TableHead>
            <TableHead className="w-px">Status</TableHead>
            <TableHead className="hidden md:table-cell">Uploaded</TableHead>
            <TableHead className="w-px pr-3">
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {isPending ? (
            <SkeletonRows />
          ) : (
            documents.map((document) => (
              <TableRow key={document.id}>
                <TableCell className="max-w-0 pl-4 whitespace-normal sm:max-w-none sm:whitespace-nowrap">
                  <div className="flex min-w-0 items-center gap-2">
                    <FileText aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                    <a
                      href={api.documentFileUrl(document.id)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium break-all hover:underline sm:truncate sm:break-normal"
                      title={document.name}
                    >
                      {document.name}
                    </a>
                    {document.is_sample ? (
                      <Badge variant="secondary" className="hidden shrink-0 lg:inline-flex">
                        Sample
                      </Badge>
                    ) : null}
                  </div>
                  <Details document={document} />
                </TableCell>
                <TableCell className="hidden text-right tabular-nums sm:table-cell">
                  {document.page_count || "–"}
                </TableCell>
                <TableCell className="hidden text-right tabular-nums sm:table-cell">
                  {document.chunk_count || "–"}
                </TableCell>
                <TableCell>
                  <StatusBadge document={document} />
                </TableCell>
                <TableCell className="hidden text-muted-foreground md:table-cell">
                  {formatDate(document.created_at)}
                </TableCell>
                <TableCell className="pr-3">
                  <RowActions document={document} deletable={deletable} />
                </TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>
    </div>
  );
}
