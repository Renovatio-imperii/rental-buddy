# Rent Underwriting Engine

## Main change

The screener should not go out and calculate comparable rents from scratch every time.

Instead, we should run a monthly script that uses URA rental data and URA sales data to build a precomputed rent-underwriting database. The screener and report builder should then read from that baked database.

## Identity rules

The strongest rent evidence is:

Same project + same bedroom count + same rental size band + recent rental transactions.

Bedroom count matters. Size alone is not enough. A 700 sqft 1-bedroom and a 700 sqft 2-bedroom can rent very differently.

Same-project evidence is strongly preferred. Nearby buildings and district-level averages can distort Singapore rent estimates because one project can rent very differently from another project across the street.

## Exact-size problem

Rental data has size bands, such as 400-500 sqft. Sales data has exact floor areas, such as 40 sqm, 41 sqm, 45 sqm, or 46 sqm.

The engine should use sales data to infer which exact unit sizes exist in each project, then allocate rent estimates within the URA rental band.

Example:

For Queens Peak 1-bedroom rentals in the 400-500 sqft band, the lower rents may represent 431 sqft units, while the higher rents may represent larger units such as 484/495 sqft units. The engine should not just average the whole band and apply the same rent to all exact sizes.

## Bedroom inference

Because sales data does not show bedrooms, the engine must infer bedroom scenarios from rental data.

Rules:

- If a project + size band only has one bedroom count in rental data, infer that bedroom count for sales sizes in that band.
- If a project + size band has multiple bedroom counts, mark bedroom ambiguity.
- If one bedroom count is dominant, the system may infer it but must add a warning.
- If bedroom count is ambiguous, store and present multiple scenarios.

User-facing example:

- If 1 Bed: rent $X, confidence high/medium.
- If 2 Bed: rent $Y, confidence lower/higher.
- Manual check: confirm bedroom count/floorplan.

Ambiguity should not exclude the candidate. It should reduce confidence and trigger a visible warning.

## Outliers

Some rental records can be unusually high or low. The engine should trim outliers when there are enough comps.

Current principle:

- If there are many comps and one is far away from the cluster, remove it from calculations.
- If there are only a few comps, do not over-trim, but lower confidence if values disagree.
- If two rents are close, such as $3,700 and $3,800, confidence should improve.
- If two rents are far apart, use a middle or conservative estimate and reduce confidence.

## Recency

Prefer the most recent rents.

Suggested time windows:

- 0-3 months: strongest.
- 0-6 months: strong.
- 0-12 months: usable.
- 0-18 months: usable but lower confidence.
- Older than 18 months: weak unless adjusted by same-project trend and clearly explained.

For small projects, the engine should expand the window instead of excluding the building.

If using older data, the report should state the age of the evidence and whether rents appear to have moved up or down since then.

## Exact-size allocation inside a band

Within a project + bedroom + rental size band:

- Use known exact sale sizes inside the band.
- Sort exact sale sizes from smaller to larger.
- Sort recent rental comps from lower to higher.
- Assume lower rents are more likely smaller units and higher rents are more likely larger units.
- Allocate conservative/base/optimistic rent estimates by exact size.
- Check whether implied rent PSF is stable or unstable.

If PSF spread is large, confidence should fall and the evidence section should explain the issue.

The system should lean conservative, but not aggressively conservative. If $3,700 and $3,800 are both supported, using $3,800 can be reasonable. The goal is a realistic underwriting number that is slightly cautious, not a number that kills valid deals.

## Rent scenarios

For every estimate, store:

- Conservative rent.
- Base rent.
- Optimistic rent.
- Confidence score from 0-100.
- Letter grade.
- Method.
- Evidence count.
- Recency window used.
- Included comps.
- Excluded comps.
- Warning flags.
- Manual-check notes.

## Confidence scoring

Rent confidence should be separate from deal quality.

A low-confidence rent does not mean a bad deal. It means the investor or agent needs to verify the rent before acting.

Score should increase with:

- Same project match.
- Bedroom certainty.
- Exact or close size support.
- More comps.
- More recent comps.
- Tight rent cluster.
- Low outlier pressure.
- Consistent rent PSF across size allocation.

Score should decrease with:

- Bedroom ambiguity.
- Thin comps.
- Older comps.
- Wide rent spread.
- Mixed bedroom counts in same band.
- Weak exact-size support.
- Heavy allocation assumptions.

## Known V1 issue to tune

V1 made Queens Peak 40/41 sqm estimates likely too conservative:

- 40 sqm / about 431 sqft base around $3,532.
- 41 sqm / about 441 sqft base around $3,640.
- 45 sqm / about 484 sqft base around $3,792.
- 46 sqm / about 495 sqft base around $4,247.

User's PropertyGuru observations suggest 431/441 sqft units can realistically be around $3,800. V1 also kept a $4,500 record as a non-outlier because the outlier threshold was broad.

Next tuning should focus on:

- Better treatment of high-end outliers in dense comp groups.
- Better lower-size allocation when many 400-500 sqft rents cluster around $3,700-$3,900.
- Testing exact-size estimates against known buildings such as Queens Peak.

## Queens Peak insight for V2

Queens Peak shows a common Singapore problem: exact unit size is not always linear value.

Known example:

- 431 sqft and 441 sqft 1-bedroom units likely rent very similarly.
- 495 sqft 1-bedroom units have a small study area and can rent meaningfully higher.
- The 495 sqft unit may achieve higher rent PSF, not lower rent PSF, because the extra study changes the layout utility.

This means V2 should not blindly assume rent moves smoothly from the smallest exact size to the largest exact size.

V2 should introduce size/layout families inside each rental band:

- Treat very close exact sizes as one rent family when market behavior suggests they rent similarly.
- Detect larger jumps in exact size as possible layout-product changes.
- Allow a larger exact size to receive a premium if the data supports a separate rent cluster.
- Lower confidence when the engine cannot tell whether the size jump represents a real layout feature.

Outlier note:

The V1 25% outlier band is too wide. V2 should use tighter cluster-aware outlier handling, especially when there are many recent comps in the same project/bedroom/band.

## Queens Peak V2 review feedback

After reviewing V2:

- V1 may be more realistic for Queens Peak 431 sqft and 441 sqft units.
- V2 may be more realistic for Queens Peak 484 sqft and 495 sqft units.

This suggests V2 overcorrected the smaller size family by pulling 431/441 sqft up to the central $3,800 rent cluster.

Next tuning should avoid choosing one global cluster for every size family. A better approach may be:

- smaller/lower family uses a lower cluster or lower-supported rent range.
- larger/study-like family uses the central or upper-supported cluster.
- base rent for small family should not jump to the same base rent as larger family unless evidence clearly supports it.
- optimistic rent can still show the upside if current asking/signed rents support it.

For Queens Peak, this means a possible target behavior is:

- 431/441 sqft: closer to V1 base than V2 base.
- 484/495 sqft: closer to V2 base/optimistic than V1's high mechanical allocation.

## Owner calibration: Queens Peak 441 sqft

The user owns a Queens Peak 441 sqft low-floor unit.

Known owner data:

- Current rent: $3,700 per month.
- Lease is about 2.5 years old as of June 2026.
- Unit is furnished very nicely, above typical standard.
- If re-listed today, user believes it might get around $4,000.
- If furnished like a normal/typical 441 sqft 1-bedroom unit, user estimates it would likely rent around $3,600-$3,700.

This reinforces the screener concept:

- The screener should use a realistic discussion-starting rent, not the highest possible rent.
- For Queens Peak 431/441 sqft, the screening rent should likely be closer to $3,600-$3,700 than V2's $3,800 base.
- Higher rents such as $3,800-$4,000 should be shown as supported/upside scenarios, especially if the unit is well furnished or market rent has moved up.
- The final report should let the user/realtor see how the deal changes if rent is verified at the higher number.
