# Rental Buddy HackSprint Package

This is the portable, project-neutral Rental Buddy workspace for the Daytona HackSprint on 29 August 2026.

It contains:

- a working historical rental recommendation engine;
- a refreshed precomputed rent-underwriting database;
- the compressed historical rental source database;
- the original underwriting builder code and methodology;
- a zero-dependency web interface and JSON API;
- sponsor adapter boundaries for Oxylabs, routing, Neo4j, and optional inference;
- a revision-safe shared JSON team board;
- team rules, task packets, demo material, and a universal agent prompt;
- setup and validation scripts for Daytona.

Start with [`START_HERE.md`](START_HERE.md). Every teammate and every AI assistant should read [`AGENTS.md`](AGENTS.md) before changing anything.

Tomorrow's one-file-per-person assignments are in [`TEAM_ASSIGNMENTS.md`](TEAM_ASSIGNMENTS.md) and the `prompts/` directory.

Quick local check:

```bash
python3 -m unittest discover -s tests -v
python3 -m rental_buddy.cli recommend --budget 3500 --min-sqft 600 --limit 4
python3 -m rental_buddy.server --host 0.0.0.0 --port 8000
```

Then open `http://localhost:8000`.

The core app uses the Python standard library only. Optional sponsor adapters may require credentials or the packages listed in `requirements-optional.txt`.
