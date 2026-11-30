# Before and after

This page is a before/after view of one issue type. It sits beside the [influence scorecard](measuring-influence.md). The scorecard compares a quarter with the average of earlier quarters. This view does not do that, and it does not replace that baseline.

Each pair keeps one issue type and splits it on the day a lesson reached escalation management. The result shows the raw before side, the raw after side, and the delta. All figures are example data. They are not the practice case, they are not the quarter rows in `measurement.json`, and they are not results from any company.

## The split

An issue type is a product area the scorecard already rates. In the example file those are Template authoring and Launch picker. A pair names one issue type, one lesson, and `reached_on`: the day that lesson was accepted by the escalation manager.

The before window ends the day before `reached_on`. The after window starts on `reached_on`. The two windows cover the same number of days. A shorter or longer after window is rejected, so a raw count is not compared across unequal time.

## What a pair shows

| Piece | What it holds |
| --- | --- |
| Raw before and after | Window dates, escalations, repeats, median hours to resolve, and in-scope volume |
| Rate | Escalations ÷ volume × 100, the same ratio the scorecard uses for a product area, computed on this pair only |
| Delta | After minus before, for escalations, repeats, median hours, and the rate |

`window_days` is counted from the dates. It is not stored in the example file. A negative delta means the after number is smaller. The example file has one pair that moves down and one that does not, so the view is not a claim that every lesson improved.

| Pair | Issue type | Window | Before escalations | After escalations | Delta |
| --- | --- | --- | --- | --- | --- |
| EX-IMP-1 | Template authoring | 90 days | 12 | 4 | -8 |
| EX-IMP-2 | Launch picker | 90 days | 4 | 5 | +1 |

EX-IMP-1 also moves from 5 repeats to 1, and from 36 median hours to 14. Its rate moves from 3 per 100 draft edits to 1. EX-IMP-2 moves from 4 escalations to 5. Hours on that pair go from 20 to 18, and the rate goes from 2 per 100 launches to 2.5. Those are the example pairs, not a quarter average.

## Example file

`examples/lesson-impact.example.json` is labeled example data. `lesson_impact.load_impact` checks the label, the issue type, the split date, equal windows, and the counts.

Invalid input raises `ImpactMissingField`, `ImpactUnlabeled`, `ImpactUnexpectedField`, `UnknownIssueType`, `MismatchedIssueType`, `WindowOutOfOrder`, `UnequalWindows`, `ImpactCountInvalid`, `RepeatsExceedEscalations`, `DuplicateImpactPair`, or `QuarterBaselineRejected`. A file that includes `baseline_quarters`, `current_quarter`, or `groups` raises `QuarterBaselineRejected`. Those fields belong to the scorecard.

## How this differs from the quarter baseline

The quarter baseline averages 2026 Q1–Q3 and compares that average with 2026 Q4. This view never reads those quarters. Read the scorecard for the quarter. Read this view for one issue type, split on the day the lesson reached escalation management.
