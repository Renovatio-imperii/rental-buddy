# Rental Buddy Product Brief

## User problem

Singapore renters can search listings, but it is difficult to know whether a rent is fair, which buildings offer more usable space for the same money, and whether a seemingly affordable home will work for the renter's daily commute.

## Product promise

Rental Buddy converts a simple renter brief into three or four explainable building and unit-profile recommendations.

Primary inputs:

- maximum monthly rent;
- minimum floor area;
- optional bedroom count;
- workplace or destination;
- maximum acceptable commute;
- later: schools, groceries, transport, furnishing, and neighbourhood preferences.

Primary output:

- building and supported unit size;
- conservative, expected, and upper historical rent estimate;
- expected monthly rent PSF;
- supporting signed-rent count and recency;
- confidence and warnings;
- verified commute and nearby amenities when enrichment succeeds;
- active listing evidence when a permitted live source succeeds;
- plain-language reasons for the recommendation.

## Meaning of “good rental”

A good Rental Buddy result:

1. fits the renter's hard budget and space constraints;
2. uses recent same-project, same-bedroom, same-size-band evidence where possible;
3. offers strong space per rental dollar without pretending that low PSF alone proves quality;
4. has enough recent evidence to support the estimate;
5. satisfies the commute rule only after a real routing calculation;
6. shows amenities and active availability only when sourced;
7. explains uncertainty rather than hiding it.

## MVP boundary

The baseline recommends building/unit profiles. It is not yet a complete active-listing marketplace.

The product may later attach active listings. Until that adapter succeeds, the UI and result JSON must say `not_checked` or `unresolved`, never `available`.

## Excluded investment-platform scope

Do not add:

- purchase prices;
- mortgage calculations;
- stamp duties;
- investment returns or cash flow;
- sale listings;
- investor ranking language;
- ownership or landlord workflows.

The exact-size unit archetypes were precomputed before the event. Runtime Rental Buddy is renter-only.

## Demo success

For a brief such as “S$3,500 per month, at least 600 sqft, workplace at SGInnovate, within 20 minutes,” Rental Buddy returns three or four recent, evidence-backed unit profiles and makes the status of commute, amenities, and availability unmistakable.

