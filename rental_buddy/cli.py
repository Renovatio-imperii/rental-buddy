"""Command-line entry points for Rental Buddy."""

from __future__ import annotations

import argparse
import json

from .engine import RentalSearch, database_stats, recommend


def main() -> None:
    parser = argparse.ArgumentParser(description="Rental Buddy historical rent recommender")
    subparsers = parser.add_subparsers(dest="command", required=True)

    recommend_parser = subparsers.add_parser("recommend", help="Return building/unit profiles that fit a renter brief")
    recommend_parser.add_argument("--budget", type=float, required=True)
    recommend_parser.add_argument("--min-sqft", type=float, required=True)
    recommend_parser.add_argument("--bedrooms", type=int)
    recommend_parser.add_argument("--workplace", default="")
    recommend_parser.add_argument("--max-commute", type=int)
    recommend_parser.add_argument("--limit", type=int, default=4)

    subparsers.add_parser("stats", help="Show packaged rental data statistics")
    args = parser.parse_args()

    if args.command == "stats":
        result = database_stats()
    else:
        result = recommend(RentalSearch(
            monthly_budget=args.budget,
            minimum_sqft=args.min_sqft,
            bedrooms=args.bedrooms,
            workplace=args.workplace,
            maximum_commute_minutes=args.max_commute,
            limit=args.limit,
        ))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

