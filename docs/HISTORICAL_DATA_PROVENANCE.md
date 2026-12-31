# Historical data provenance

## Source

The baseline comes from a BBMP grievance extract supplied to the project as eight CSV files. The figures here use **part 8 only**. They are not the complete BBMP grievance history and do not describe current performance.

## Extract used

| Property | Value |
| --- | --- |
| File | `citizen-grievances_part_8.csv` |
| Rows | 25,065 |
| Date range | 8 February 2020 to 21 May 2020 |
| Aggregate file | [`backend/seeds/bbmp_grievances_part8_aggregates.json`](../backend/seeds/bbmp_grievances_part8_aggregates.json) |

## Status counts

| Status as recorded | Count |
| --- | --- |
| Closed | 22,173 |
| Rejected | 2,192 |
| Resolved | 582 |
| Registered | 109 |
| Long Term Solution | 3 |
| ReOpen | 3 |
| Non Relevant | 3 |
| **Total** | **25,065** |

## Calculation

- Closed: 22,173 ÷ 25,065 × 100 = 88.46%, shown as **88.5%**
- Resolved: 582 ÷ 25,065 × 100 = 2.32%, shown as **2.3%**

Each row counts once, under its recorded `Grievance Status`. All statuses are included in the denominator.

The row count, overall status and category counts, and per-ward totals in the aggregate file were recomputed from part 8 during verification and matched. The script that originally generated the aggregate file is not in the repository.

## Interpretation limits

- The extract does not define the difference between "Closed" and "Resolved".
- It has no closure timestamps or evidence fields.
- The figures do not show whether any particular problem was physically fixed.

## Raw data

Raw CSV files are not intended to be part of the public repository, because the records include information about individual staff. Only aggregate counts are published. Staff names and remarks are omitted from the aggregate file.