"""Optional Neo4j writer for shortlisted Rental Buddy relationships."""

from __future__ import annotations

import os
from typing import Any

from .base import unresolved, verified


def upsert_candidate_graph(candidate: dict[str, Any]) -> dict[str, Any]:
    uri = os.getenv("NEO4J_URI", "")
    username = os.getenv("NEO4J_USERNAME", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not uri or not username or not password:
        return unresolved("neo4j", "missing_credentials", building=candidate.get("building"))
    try:
        from neo4j import GraphDatabase  # Optional dependency; core app remains zero-dependency.
    except ImportError:
        return unresolved("neo4j", "neo4j_driver_not_installed", building=candidate.get("building"))

    query = """
    MERGE (b:Building {name: $building})
    SET b.district = $district,
        b.expectedRent = $expected_rent,
        b.sizeSqft = $size_sqft,
        b.confidenceGrade = $confidence_grade
    RETURN b.name AS building
    """
    try:
        with GraphDatabase.driver(uri, auth=(username, password)) as driver:
            record = driver.execute_query(
                query,
                building=candidate["building"],
                district=candidate.get("district"),
                expected_rent=candidate["rental_evidence"]["fair_rent_expected"],
                size_sqft=candidate["unit_profile"]["size_sqft"],
                confidence_grade=candidate["rental_evidence"]["confidence_grade"],
                database_=os.getenv("NEO4J_DATABASE", "neo4j"),
            )
        return verified("neo4j", uri, {"building": candidate["building"], "records": len(record.records)})
    except Exception as exc:
        return unresolved("neo4j", type(exc).__name__, building=candidate.get("building"))

