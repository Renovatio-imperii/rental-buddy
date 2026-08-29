# Daytona Setup

## Fast path at the venue

1. Create one persistent Daytona sandbox.
2. Upload or clone this entire folder into its workspace.
3. Open a terminal in the folder.
4. Configure team names and shared URLs.
5. Start the service.
6. Expose port 8000 using the Daytona preview mechanism available at the workshop.
7. Give every teammate the preview/coordinator URL and repository URL.

Example:

```bash
python3 scripts/configure_kickoff.py \
  --coordinator-url "https://REPLACE-WITH-DAYTONA-PREVIEW" \
  --repository-url "https://REPLACE-WITH-GIT-REPOSITORY" \
  --member "Alice" --member "Ben" --member "Chen"

bash scripts/daytona_bootstrap.sh
```

The service itself needs no downloaded Python packages. If the Neo4j adapter is selected:

```bash
python3 -m pip install -r requirements-optional.txt
```

## Shared-state rule

Only the coordinator process mutates the canonical board during the event. Teammates call its endpoints with the current board revision. A stale update is rejected, forcing the client to reread instead of overwriting another participant.

## Data rule

The runtime uses `data/runtime/rental_intelligence.db`. Do not decompress the source database for normal use. Do not put the databases into a shared write volume and let several workers modify them.

## Secrets

Add credentials through Daytona's secret/environment mechanism. Never paste them into the board, code, agent prompt, Git, screenshots, or presentation.

## First verification

```bash
curl -s "$COORDINATOR_URL/api/health"
curl -s "$COORDINATOR_URL/api/board"
curl -s "$COORDINATOR_URL/api/recommendations?monthly_budget=3500&minimum_sqft=600&limit=4"
```

Use a task-specific shell variable such as `COORDINATOR_URL`; do not repurpose system variables.

