"use client";

import { ChevronDown, FileText } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { plural } from "@/lib/format";
import type { DocumentInfo } from "@/lib/types";

/** `null` means every ready document. */
export type Scope = string[] | null;

/** The scope's ready documents, or `null` for all: an id that isn't ready never narrows a search. */
export function readyScope(scope: Scope, documents: DocumentInfo[]): Scope {
  if (scope === null) return null;
  const ids = scope.filter((id) => documents.some((d) => d.id === id));
  return ids.length > 0 && ids.length < documents.length ? ids : null;
}

export function scopeLabel(scope: Scope, documents: DocumentInfo[]): string {
  if (scope === null) return "All documents";
  if (scope.length === 1) {
    return documents.find((d) => d.id === scope[0])?.name ?? "1 document";
  }
  return plural(scope.length, "document");
}

function toggled(scope: Scope, id: string, documents: DocumentInfo[]): Scope {
  const current = scope ?? documents.map((d) => d.id);
  const next = current.includes(id) ? current.filter((x) => x !== id) : [...current, id];
  return next.length === 0 || next.length === documents.length ? null : next;
}

interface ScopeListProps {
  documents: DocumentInfo[];
  scope: Scope;
  onChange: (scope: Scope) => void;
}

export function ScopeList({ documents, scope, onChange }: ScopeListProps) {
  if (documents.length === 0) {
    return <p className="px-2 py-1.5 text-xs text-muted-foreground">No ready documents yet.</p>;
  }
  return (
    <ul className="space-y-0.5">
      <li>
        <label className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 hover:bg-accent">
          <Checkbox checked={scope === null} onCheckedChange={() => onChange(null)} />
          <span className="font-medium">All documents</span>
        </label>
      </li>
      {documents.map((document) => (
        <li key={document.id}>
          <label
            className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 hover:bg-accent"
            title={document.name}
          >
            <Checkbox
              checked={scope === null || scope.includes(document.id)}
              onCheckedChange={() => onChange(toggled(scope, document.id, documents))}
            />
            <span className="truncate">{document.name}</span>
          </label>
        </li>
      ))}
    </ul>
  );
}

export function ScopePicker(props: ScopeListProps) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" className="max-w-56 text-muted-foreground">
          <FileText aria-hidden />
          <span className="truncate">{scopeLabel(props.scope, props.documents)}</span>
          <ChevronDown aria-hidden className="opacity-60" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 p-1.5">
        <p className="px-2 pt-1 pb-1.5 text-xs font-medium text-muted-foreground">Search in</p>
        <ScopeList {...props} />
      </PopoverContent>
    </Popover>
  );
}
