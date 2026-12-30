"""Every expected number here was worked out by hand or comes from a property the method must have."""

import numpy as np
import pandas as pd
import pytest

from app.analytics import stats
from app.analytics.themes import theme_of


def test_nps_by_hand():
    # 4 happy (9, 10), 3 unhappy (0 to 6), 10 people: 40% - 30%
    assert stats.nps(pd.Series([9, 10, 10, 9, 7, 8, 8, 6, 0, 3])) == pytest.approx(10)
    assert stats.nps(pd.Series([10, 9])) == 100
    assert stats.nps(pd.Series([0, 6])) == -100


def test_mean_margin_by_hand():
    # mean 5.5, sd 3.02765, t(0.975, 9) = 2.26216: 5.5 +- 2.16585
    low, high = stats.mean_margin(pd.Series(range(1, 11)), 0, 10)
    assert (low, high) == (pytest.approx(3.33415, abs=1e-4), pytest.approx(7.66585, abs=1e-4))
    assert stats.mean_margin(pd.Series([5] * 9), 1, 5) is None
    assert stats.mean_margin(pd.Series([5] * 9 + [1]), 1, 5)[1] == 5


def test_nps_margin_matches_the_formula():
    scores = pd.Series([10] * 100 + [7] * 50 + [3] * 50)
    # variance of one person's contribution: 0.5 + 0.25 - 0.25^2 = 0.6875
    reach = 1.96 * 100 * np.sqrt(0.6875 / 200)
    low, high = stats.nps_margin(scores)
    assert low == pytest.approx(25 - reach, abs=1) and high == pytest.approx(25 + reach, abs=1)
    assert stats.nps_margin(scores) == (low, high)
    assert stats.nps_margin(pd.Series([10] * 9)) is None


def test_holm_by_hand():
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert stats.holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])


def test_permutation_exact_case():
    # {1,2,3} against {4,5,6}: 2 of the 20 splits are this extreme, so p = 0.1, corrected to 0.2
    gaps = stats.compare_groups(pd.Series([1, 2, 3, 4, 5, 6]), pd.Series(list("aaabbb")))
    assert [gap.p for gap in gaps] == pytest.approx([0.2, 0.2])
    assert stats.needs_attention(gaps, 10) is None


def test_alert_needs_both_significance_and_size():
    rng = np.random.default_rng(1)
    groups = pd.Series(np.repeat(["a", "b", "c"], 30))
    clear = pd.Series(np.r_[rng.integers(8, 11, 60), rng.integers(3, 6, 30)])
    assert stats.needs_attention(stats.compare_groups(clear, groups), 10).group == "c"
    tiny = pd.Series(np.r_[np.full(1000, 8), np.full(1000, 7.5)] + rng.normal(0, 0.1, 2000))
    gaps = stats.compare_groups(tiny, pd.Series(np.repeat(["a", "b"], 1000)))
    assert min(gap.p for gap in gaps) < 0.05 and stats.needs_attention(gaps, 10) is None
    high = pd.Series(np.r_[rng.integers(4, 7, 60), rng.integers(9, 11, 30)])
    found = stats.needs_attention(stats.compare_groups(high, groups), 10)
    assert found is None or found.group != "c"


def test_false_alarms_stay_rare():
    rng = np.random.default_rng(3)
    groups = pd.Series(np.repeat(list("abcd"), 12))
    alarms = sum(stats.needs_attention(stats.compare_groups(pd.Series(rng.integers(0, 11, 48)), groups), 10) is not None
                 for _ in range(60))
    assert alarms <= 7


def test_drivers():
    main = pd.Series(range(20))
    questions = pd.DataFrame({1: main, 2: -main, 3: [3] * 20})
    assert stats.drivers(questions, main) == [(1, pytest.approx(1)), (2, pytest.approx(-1))]
    assert stats.drivers(questions.head(19), main) == []
    pair = pd.DataFrame({1: main, 2: main})
    assert dict(stats.drivers(pair, None))[1] == pytest.approx(1)


def test_themes():
    assert theme_of("My manager never listens") == "Leadership"
    assert theme_of("Too much overtime and stress") == "Workload"
    assert theme_of("Meu salário precisa de reajuste") == "Pay"
    assert theme_of("Purple") == "Other"
