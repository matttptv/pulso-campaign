"""The plain shape the analysis works on. Nothing here knows about the database."""

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Item:
    """One question. `options` maps option ids to their text in multiple choice questions."""

    id: int
    kind: str
    text: str
    options: dict[int, str] = field(default_factory=dict)


@dataclass
class Dataset:
    """`table` has one row per response: the columns `group` and `person`, and one per question id.
    `comments` has the columns response, question, group, person and text."""

    items: list[Item]
    table: pd.DataFrame
    comments: pd.DataFrame

    def of_kind(self, kind: str) -> list[Item]:
        return [item for item in self.items if item.kind == kind]
