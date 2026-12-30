"""Statistics as pure functions: numbers in, numbers out. docs/STATISTICS.md explains each choice."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

SEED = 7
ROUNDS = 4999
MIN_FOR_MARGIN = 10
MIN_FOR_DRIVERS = 20
ALPHA = 0.05


def nps(scores: pd.Series) -> float:
    """Net promoter score: share of 9 and 10 minus share of 0 to 6, from -100 to 100."""
    return float(100 * ((scores >= 9).mean() - (scores <= 6).mean()))


def nps_margin(scores: pd.Series) -> tuple[float, float] | None:
    """95% bootstrap interval. Resampling people is the same as drawing the three counts."""
    n = len(scores)
    if n < MIN_FOR_MARGIN:
        return None
    happy, unhappy = (scores >= 9).mean(), (scores <= 6).mean()
    draws = np.random.default_rng(SEED).multinomial(n, [happy, unhappy, max(0.0, 1 - happy - unhappy)], size=ROUNDS)
    low, high = np.percentile(100 * (draws[:, 0] - draws[:, 1]) / n, [2.5, 97.5])
    return float(low), float(high)


def mean_margin(scores: pd.Series, bottom: float, top: float) -> tuple[float, float] | None:
    """95% interval of the mean, by Student's t, kept inside the scale."""
    n = len(scores)
    if n < MIN_FOR_MARGIN:
        return None
    reach = stats.t.ppf(0.975, n - 1) * scores.std(ddof=1) / np.sqrt(n)
    return max(bottom, float(scores.mean() - reach)), min(top, float(scores.mean() + reach))


def holm(p_values: list[float]) -> list[float]:
    """Holm's correction: testing many groups must not make a false alarm more likely."""
    order = np.argsort(p_values)
    corrected, running = [0.0] * len(p_values), 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[index]))
        corrected[index] = running
    return corrected


@dataclass(frozen=True)
class Gap:
    group: str
    mean: float
    others: float
    p: float


def compare_groups(scores: pd.Series, groups: pd.Series) -> list[Gap]:
    """Each group against everyone else, by permutation test: how often would shuffling the
    group labels alone produce a difference this large?"""
    names = [name for name, count in groups.value_counts().sort_index().items() if count >= 2]
    pairs = [(scores[groups == name].to_numpy(float), scores[groups != name].to_numpy(float)) for name in names]
    if len(names) < 2 or any(len(rest) < 2 for _, rest in pairs):
        return []

    def difference(a, b, axis):
        return np.mean(a, axis=axis) - np.mean(b, axis=axis)

    p_values = [stats.permutation_test(pair, difference, vectorized=True, n_resamples=ROUNDS, batch=500,
                                       rng=np.random.default_rng(SEED)).pvalue for pair in pairs]
    return [Gap(name, float(mine.mean()), float(rest.mean()), float(p))
            for name, (mine, rest), p in zip(names, pairs, holm(p_values), strict=True)]


def needs_attention(gaps: list[Gap], top: int) -> Gap | None:
    """The group furthest below the others, if the gap is both unlikely to be chance and big enough to matter."""
    smallest = 1.0 if top == 10 else 0.5
    found = [gap for gap in gaps if gap.p < ALPHA and gap.others - gap.mean >= smallest]
    return max(found, key=lambda gap: gap.others - gap.mean, default=None)


def drivers(questions: pd.DataFrame, main: pd.Series | None) -> list[tuple[int, float]]:
    """Spearman correlation of each question with the main score, strongest first. Without a separate
    main score, each question is compared with the mean of the others, never with itself."""
    found = []
    for column in questions:
        target = main if main is not None else questions.drop(columns=column).mean(axis=1)
        both = pd.concat([questions[column], target], axis=1).dropna()
        if len(both) >= MIN_FOR_DRIVERS and both.nunique().min() > 1:
            found.append((column, float(stats.spearmanr(both.iloc[:, 0], both.iloc[:, 1]).statistic)))
    return sorted(found, key=lambda pair: -pair[1])
