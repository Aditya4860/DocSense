import { Suspense } from "react";

import { EvalPage } from "@/components/eval/eval-page";

export default function EvaluationPage() {
  return (
    <Suspense>
      <EvalPage />
    </Suspense>
  );
}
