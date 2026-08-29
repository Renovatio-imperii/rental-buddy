# Sponsor Map

## Daytona — required core role

- Host the shared Rental Buddy service and JSON coordinator.
- Give the whole team one reachable board and one demo runtime.
- Run isolated workers for untrusted web, package, or agent tasks.
- Demonstration proof: live service URL, sandbox ID, and successful request.

## Oxylabs — fresh public web evidence

- Retrieve public pages or search results for the small final shortlist.
- Useful targets: building pages, current public rental signals, amenity pages, and other permitted sources.
- Every result needs source and checked time.
- A block or timeout remains unresolved.
- Demonstration proof: sanitized request metadata and a real returned result with no credentials.

## Neo4j — explainable relationship layer

Suggested minimal graph:

```text
(Building)-[:NEAR]->(BusStop)
(BusStop)-[:SERVED_BY]->(BusRoute)
(Building)-[:NEAR]->(Grocery)
(Building)-[:NEAR]->(School)
(Building)-[:HAS_PROFILE]->(RentalEstimate)
(Workplace)-[:REACHED_BY]->(RouteResult)
```

Build only the final shortlist, not all Singapore buildings. Demonstration proof should show one real query/path that explains a recommendation.

## Nosana — optional

Use only after the core demo works. A defensible role is an inference worker that converts the structured result into a short renter explanation while being forbidden to add facts. Remove it if it adds fragility without user value.

## Other workshop sponsors

Keep an adapter boundary until the workshop explains their strongest capabilities. Do not promise an integration tonight based on a name alone. Add a sponsor only when the team can state:

1. the user problem it solves;
2. the real API/SDK action;
3. the evidence proving the action occurred;
4. the fallback if it fails.

