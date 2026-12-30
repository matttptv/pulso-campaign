import pandas as pd
import pytest

from app.analytics.dataset import Dataset, Item
from app.analytics.privacy import OTHER, band, release


def data(sizes: dict[str, int], skipped: dict[str, int] | None = None) -> Dataset:
    groups = [name for name, size in sizes.items() for _ in range(size)]
    table = pd.DataFrame({"group": groups, "person": [f"P{i}" for i in range(len(groups))], 1: 4.0, 2: 3.0}, dtype=object)
    table[[1, 2]] = table[[1, 2]].astype(float)
    for name, size in (skipped or {}).items():
        table.loc[table.index[table["group"] == name][:size], 2] = None
    comments = pd.DataFrame([(i, 3, g, f"P{i}", f"text {g}") for i, g in enumerate(groups)],
                            columns=["response", "question", "group", "person", "text"])
    return Dataset([Item(1, "scale", "A"), Item(2, "scale", "B"), Item(3, "text", "C")], table, comments)


def test_small_group_cannot_be_found_by_subtraction():
    result = release(data({"Sales": 20, "Finance": 4}), True)
    assert result.groups == ["Sales"] and result.left_out == 4
    assert len(result.data.table) == 20
    assert not result.data.comments["text"].str.contains("Finance").any()


def test_small_groups_are_merged_when_big_enough_together():
    result = release(data({"Sales": 20, "Finance": 4, "Legal": 3}), True)
    assert result.groups == ["Sales", OTHER] and result.left_out == 0
    assert (result.data.table["group"] == OTHER).sum() == 7


def test_each_question_has_its_own_minimum():
    result = release(data({"Sales": 20, "Support": 10}, {"Support": 7}), True)
    table = result.data.table
    assert table.loc[table["group"] == "Support", 2].isna().all()
    assert table[2].notna().sum() == 20 and table[1].notna().sum() == 30


def test_nothing_with_fewer_than_five():
    result = release(data({"Sales": 4}), True)
    assert not result.enough and result.groups == [] and result.data.table.empty and result.data.comments.empty


@pytest.mark.parametrize("anonymous", [True, False])
def test_names(anonymous):
    result = release(data({"Sales": 6, "Finance": 1}), anonymous)
    assert ("person" in result.data.table) is not anonymous
    assert result.data.comments["group"].isna().all() == anonymous
    assert result.data.comments["person"].isna().all() == anonymous
    assert len(result.groups) == (1 if anonymous else 2)


def test_bands():
    assert [band(s, 10) for s in (6, 7, 8, 9)] == ["low", "middle", "middle", "high"]
    assert [band(s, 5) for s in (2.9, 3, 4)] == ["low", "middle", "high"]
    assert band(None, 5) is None
