#!/usr/bin/env bash
# The README's quick start on a clean machine, timed: put an LLM in .env, `docker compose up
# --build`, wait for the samples, ask a question, expect a cited answer within 10 minutes.
# A stand-in server (stub_llm.py) plays the LLM, so no key is needed.
set -Eeuo pipefail

LIMIT_SECONDS=600
API=http://localhost:8000
COMPOSE=(docker compose -f docker-compose.yml -f .github/ci/compose.stub-llm.yml)
start=$(date +%s)
elapsed() { echo $(($(date +%s) - start)); }
trap '"${COMPOSE[@]}" logs --tail 60 backend stub-llm' ERR

wait_for() {
  local what=$1
  shift
  until "$@" >/dev/null 2>&1; do
    if [ "$(elapsed)" -ge "$LIMIT_SECONDS" ]; then
      echo "Timed out waiting for $what" >&2
      return 1
    fi
    sleep 5
  done
  echo "$what after $(elapsed) s"
}

samples_ready() {
  curl -sf "$API/documents" | python3 -c '
import json, sys
docs = json.load(sys.stdin)
sys.exit(not (len(docs) == 6 and all(d["status"] == "ready" for d in docs)))'
}

cat >.env <<'EOF'
LLM_PROVIDER=openai_compat
LLM_BASE_URL=http://stub-llm:8080/v1
LLM_MODEL=stub-model
LLM_API_KEY=stand-in
EOF

"${COMPOSE[@]}" up -d --build
echo "containers started after $(elapsed) s"
wait_for "API up" curl -sf "$API/health/live"
wait_for "six samples ready" samples_ready
wait_for "frontend up" curl -sf http://localhost:3000/

curl -sfN "$API/chat" -H "Content-Type: application/json" \
  -d '{"question": "What is the minimum password length?"}' >answer.sse
python3 - answer.sse <<'EOF'
import json, sys

events = {}
lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
for name, data in zip(lines, lines[1:]):
    if name.startswith("event: ") and data.startswith("data: "):
        events[name[7:]] = json.loads(data[6:])
sources, done = events["sources"]["sources"], events["done"]
assert sources, "no sources retrieved"
assert not done["not_covered"] and done["cited"] == [1], done
print(f"answer cites [1]: {sources[0]['document_name']} p. {sources[0]['page']}")
EOF

total=$(elapsed)
echo "Cited answer ${total} s after docker compose up --build (limit ${LIMIT_SECONDS} s)" |
  tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
[ "$total" -lt "$LIMIT_SECONDS" ]
