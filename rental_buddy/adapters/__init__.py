"""Sponsor and live-data adapter boundaries.

The core rental engine never imports these adapters. A failed enrichment must leave
an explicit unresolved state instead of changing historical rent truth.
"""

