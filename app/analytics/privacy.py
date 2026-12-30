"""The only door between raw answers and anything a person sees.

In anonymous campaigns:
1. Groups with fewer than MINIMUM answers never appear alone. They are merged into OTHER.
2. If they are still too few together, they leave the scores completely. Keeping them in the
   total would let anyone find them by subtracting the visible groups.
3. The same minimum applies to each question, since optional questions get fewer answers.
4. Comments lose the group and the person, and are shuffled.
"""

from dataclasses import dataclass

import pandas as pd

from app.analytics.dataset import Dataset

MINIMUM = 5
OTHER = "\x00other"


@dataclass
class Released:
    data: Dataset
    groups: list[str]
    left_out: int = 0
    enough: bool = True


def release(raw: Dataset, anonymous: bool) -> Released:
    table, comments = raw.table.copy(), raw.comments.copy()
    if not anonymous:
        return Released(Dataset(raw.items, table, comments), sorted(table["group"].unique()), enough=len(table) > 0)

    table = table.drop(columns="person")
    sizes = table["group"].value_counts()
    small = sizes[sizes < MINIMUM]
    if small.sum() >= MINIMUM:
        table["group"] = table["group"].where(~table["group"].isin(small.index), OTHER)
    else:
        table = table[~table["group"].isin(small.index)].copy()
    left_out = len(raw.table) - len(table)

    for item in raw.items:
        if item.kind != "text":
            answered = table[item.id].notna().groupby(table["group"]).transform("sum")
            table[item.id] = table[item.id].where(answered >= MINIMUM)

    comments = comments[comments["response"].isin(table.index)].sample(frac=1, random_state=7).reset_index(drop=True)
    comments["group"] = comments["person"] = None
    groups = sorted(table["group"].unique(), key=lambda name: (name == OTHER, name))
    enough = len(table) >= MINIMUM
    empty = Dataset(raw.items, table.iloc[:0], comments.iloc[:0])
    return Released(Dataset(raw.items, table, comments) if enough else empty, groups if enough else [], left_out, enough)


def band(score: float | None, top: int) -> str | None:
    """Low, middle or high: precise enough to read a comment, too vague to identify its author."""
    if score is None or pd.isna(score):
        return None
    low, middle = (7, 9) if top == 10 else (3, 4)
    return "low" if score < low else "middle" if score < middle else "high"
