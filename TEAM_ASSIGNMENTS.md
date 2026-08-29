# Rental Buddy Team Assignments

Use these assignments at kickoff unless the team's actual strengths strongly suggest a swap. Each person receives one durable participant ID and one primary job.

## Participant 1 — Rental Intelligence

- Prompt: `prompts/PARTICIPANT_1_RENTAL_INTELLIGENCE.md`
- Board task: `task-rental-engine-validation`
- Owns: historical rental accuracy, rent PSF, ranking, recency, confidence, and regression checks.
- Does not own: interface design, live scraping, routing, or presentation assembly.

## Participant 2 — Location and Sponsor Enrichment

- Prompt: `prompts/PARTICIPANT_2_LOCATION_SPONSORS.md`
- Board task: `task-location-enrichment`
- Owns: coordinates, real commute calculation, transit, groceries, schools, Oxylabs, and the shortlist Neo4j graph.
- Does not own: changing the historical rent method or redesigning the interface.

## Participant 3 — Product and Integration

- Prompt: `prompts/PARTICIPANT_3_PRODUCT_INTEGRATION.md`
- Board task: `task-renter-experience`
- Owns: renter input flow, result cards, API-to-interface integration, user-facing truth labels, and the live demonstration.
- For a three-person team, also owns final presentation assembly after the product lane is stable.

## Optional Participant 4 — Daytona and Presentation

- Prompt: `prompts/PARTICIPANT_4_PRESENTATION_DAYTONA.md`
- Board task: `task-demo-sponsor-story`
- Owns: Daytona coordinator/runtime, sponsor proof, presentation, timed demo, integration evidence, and fallback materials.
- If absent, Participant 3 assembles the presentation and Participant 1 remains the final integration lead.

## Review rotation

Three people:

```text
Participant 1 work -> Participant 3 reviews
Participant 2 work -> Participant 1 reviews
Participant 3 work -> Participant 2 reviews
```

Four people:

```text
Participant 1 work -> Participant 4 reviews
Participant 2 work -> Participant 1 reviews
Participant 3 work -> Participant 2 reviews
Participant 4 work -> Participant 3 reviews
```

## Shared rule

Every person reads the common files, but works only inside the write paths of their claimed board task. Passing work is not part of the demo until it is reviewed and deliberately integrated.

