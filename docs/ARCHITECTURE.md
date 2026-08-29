# Architecture

```text
Renter brief
  budget • minimum size • bedrooms • workplace • commute limit
                          |
                          v
Historical rental engine (working baseline)
  signed-rent evidence • exact-size profile • rent range • rent PSF • confidence
                          |
                          v
Shortlisted building/unit profiles
                          |
             +------------+-------------+
             |                          |
             v                          v
Live/location adapters            Neo4j relationship graph
  routing • Oxylabs                 building • transit • work
  amenities • listings             grocery • school • source
             |                          |
             +------------+-------------+
                          v
Rental Buddy result contract
                          |
                          v
Web experience • demo • presentation
```

## Components

### `rental_buddy/engine.py`

Read-only search over the packaged underwriting database. It filters by budget, minimum size, and optional bedrooms; excludes evidence older than 18 months relative to the latest packaged rental month; balances confidence, recency, evidence count, rent PSF, space per dollar, and budget safety; then collapses to one representative profile per building.

### `rental_buddy/server.py`

Zero-dependency web service. It hosts the renter interface, recommendation endpoint, health endpoint, and shared board coordinator.

### `rental_buddy/board.py`

Revision-safe JSON coordinator. Mutations use a filesystem lock, check an expected revision, write atomically, and increment the board revision. This prevents last-writer-wins corruption when several computers report to one Daytona sandbox.

### `rental_buddy/adapters/`

Live enrichment boundaries. Adapter failure must return `unresolved`; it must not alter the historical rent estimate or silently remove a candidate.

### `data/runtime/`

Runtime databases. Read-only during normal work.

### `data/source/`

Compressed historical rental evidence for audit or later rebuilding. The working application does not need to decompress it.

### `harness/state/project.board.json`

Readable projection of team state: participants, tasks, claims, gates, sponsor work, and integration status. It is not a data store for rental results.

## Two JSON contracts

Do not confuse them:

- `project.board.json` coordinates people and tasks.
- Rental Buddy result JSON coordinates product components.

The first says who is doing the work. The second says what the product found.

