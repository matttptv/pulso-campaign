# The statistics behind the results page

The code is in [`app/analytics/stats.py`](../app/analytics/stats.py). Random steps use a fixed seed, so the same answers always give the same numbers.

## Net promoter score

The share of people who gave 9 or 10, minus the share who gave 0 to 6. It goes from −100 to +100.

**Margin:** a 95% percentile bootstrap with 4,999 resamples. The score depends only on how many people fall in each of three bands, so resampling people is the same as drawing three counts from a multinomial distribution, which is much faster. Below 10 answers no margin is shown, because the interval would be unreliable. When everyone falls in the same band the interval has zero width, a known limit of the bootstrap.

## Averages

The interval uses Student's t distribution and is cut at the ends of the scale. Answers from 1 to 5 are ordered categories, so an average is a simplification. I kept it because readers understand it, and the median and the spread are shown beside it.

## Which group needs attention

Each group is compared with everyone else.

1. **Permutation test.** If the group made no difference, shuffling the labels would often produce a gap this large. I count how often it does in 4,999 shuffles. Unlike a t-test, it does not assume the scores follow a normal curve, and survey scores rarely do.
2. **Holm's correction.** Testing four groups gives chance four opportunities to fool you. Holm keeps the overall false alarm rate at 5% and is never weaker than Bonferroni.
3. **A minimum size.** With enough answers a trivial gap becomes statistically significant. The warning also needs a gap of 1 point on the 0 to 10 scale, or 0.5 on the 1 to 5 scale.

`test_false_alarms_stay_rare` checks this with 60 surveys made of pure noise.

Not finding a difference does not prove the groups are equal. In small groups only large gaps can be detected.

## What moves with the score

Spearman's rank correlation between each question and the main score. It uses order rather than distance, which suits ordered answers. It needs 20 answers. Without a recommendation question, each question is compared with the average of the others, because comparing it with an average that includes itself would inflate the result.

This is association. A topic at the top of the list is a good place to start asking, not a proven cause.

## Anonymity rules

- A group needs 5 answers to appear. Smaller ones are merged into "Other groups".
- If the merged group is still under 5, those answers leave the scores completely. Otherwise the total minus the visible groups would reveal them.
- The same minimum applies to each question, because optional questions get fewer answers.
- Results wait until the campaign closes. Watching the score move after each answer would reveal who gave it.
- Comments appear without group or name, in shuffled order, with only a low, middle or high score beside them.

Two limits remain. A comment can identify its author by what it says, so the survey warns people about it. And with several campaigns in the same small team, someone who knows exactly who joined or left could still learn something by comparing them.
