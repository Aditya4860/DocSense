"use client";

import { CircleAlert, LoaderCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useHealth } from "@/lib/queries";

/** A first answer slower than this means the server is starting, not just busy. */
const SLOW_START_MS = 3_000;
const RETRY_MS = 10_000;

/** Explains the wait while a sleeping host (such as a free Render service) wakes up. */
export function ServerStatusNotice() {
  const { isPending, isError, isSuccess, refetch } = useHealth();
  const queryClient = useQueryClient();
  const [slow, setSlow] = useState(false);
  const wasDown = useRef(false);

  useEffect(() => {
    if (!isPending) return;
    const timer = window.setTimeout(() => setSlow(true), SLOW_START_MS);
    return () => window.clearTimeout(timer);
  }, [isPending]);

  useEffect(() => {
    if (isError) wasDown.current = true;
    if (!isSuccess || !wasDown.current) return;
    // Everything else failed while the server was away: load it again now that it is back.
    wasDown.current = false;
    void queryClient.invalidateQueries();
  }, [isError, isSuccess, queryClient]);

  useEffect(() => {
    if (!isError) return;
    const timer = window.setInterval(() => void refetch(), RETRY_MS);
    return () => window.clearInterval(timer);
  }, [isError, refetch]);

  if (isError) {
    return (
      <div
        role="alert"
        className="flex items-center justify-center gap-2 border-b bg-destructive/5 px-4 py-2 text-sm text-destructive"
      >
        <CircleAlert aria-hidden className="size-4 shrink-0" />
        <p>Can&apos;t reach the DocSense server. Retrying every 10 seconds.</p>
        <Button variant="outline" size="sm" className="h-7" onClick={() => void refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  if (!isPending || !slow) return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 border-b bg-muted/60 px-4 py-2 text-sm text-muted-foreground"
    >
      <LoaderCircle aria-hidden className="size-4 shrink-0 animate-spin" />
      <p>
        Starting the server. The free host pauses it when nobody has visited for a while, so this
        first load can take about a minute.
      </p>
    </div>
  );
}
