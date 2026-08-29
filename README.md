# Rental Buddy HackSprint Package

This is the portable, project-neutral Rental Buddy workspace for the Daytona HackSprint on 29 August 2026.

Rental Buddy is an AI-powered rental intelligence and location-discovery platform that helps people find a Singapore home that fits both their budget and their daily life. Instead of ranking properties using asking prices alone, Rental Buddy combines historical rental evidence, location data, public-transport estimates, and nearby amenities inside an interactive “God’s Eye” map.

The foundation of Rental Buddy is a five-year database of Singapore rental transactions derived from URA signed-rent data. Our packaged dataset contains approximately 494,000 historical rental records and produces 24,179 unit-profile rent estimates across 2,393 residential projects. For every recommendation, Rental Buddy explains the expected historical rent, estimated fair-rent range, floor area, rent per square foot, evidence count, evidence recency, and confidence grade. Historical estimates are clearly separated from live availability so users and AI systems can distinguish verified evidence from information that has not been checked.

Users can describe what they need by voice or text—for example: “Find me a two-bedroom apartment under S$3,500 near SGInnovate with groceries, schools, restaurants, and gyms nearby.” Nosana provides the GPU-powered language-intelligence layer that interprets the user’s spoken request and converts it into structured search criteria and map commands. Every value proposed by Nosana is validated by the Rental Buddy backend before it can affect the search or move the map. Nosana therefore makes the experience conversational while preserving factual accuracy and preventing unsupported AI-generated claims.

Daytona is the operational backbone of Rental Buddy. The complete application, API, databases, map experience, and Nosana integration run from our shared Daytona environment. Daytona also enabled Bryce and Jasper to collaborate simultaneously through isolated workspaces while using a shared, revision-controlled JSON coordination harness. That Daytona-hosted harness tracked task ownership, work status, sponsor integrations, review gates, and merges, allowing both developers and their AI agents to work independently without overwriting one another. Completed features were tested and integrated into the shared Daytona main environment throughout the hackathon.

The resulting God’s Eye experience plots recommended buildings using real coordinates and lets users inspect each property’s rental evidence and surrounding lifestyle infrastructure. Users can click and fly to the selected workplace, MRT stations, bus stops, grocery stores, schools, restaurants, gyms, yoga studios, and other fitness locations. Rental Buddy also displays sourced public-transport commute estimates where available.

Nosana makes Rental Buddy conversational. Daytona makes it collaborative, reliable, and deployable. URA rental evidence makes its recommendations explainable. Together, these components turn a simple property search into an evidence-backed answer to a more useful question: “What should my budget buy, and will this home actually fit my life?”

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
