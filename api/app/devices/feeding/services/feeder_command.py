import re
from collections.abc import Iterable

FEEDER_GROUPS = "ABCDE"
CAGES_PER_GROUP = 5
FEEDER_CAGE = re.compile(rf"^[{FEEDER_GROUPS}][1-{CAGES_PER_GROUP}]$")


class FeederCommand:
    """Builds the feeder's command text (`A1`, `AB!A3`, `ALL!C2,E5`), as documented in arduino/feeder/feeder.ino."""

    @staticmethod
    def is_on_feeder(cage_name: str) -> bool:
        return FEEDER_CAGE.match(cage_name) is not None

    @staticmethod
    def build(cage_names: Iterable[str]) -> str:
        names = set(cage_names)
        if not names or not all(FeederCommand.is_on_feeder(name) for name in names):
            raise ValueError(f"Only cages {FEEDER_GROUPS[0]}1–{FEEDER_GROUPS[-1]}{CAGES_PER_GROUP} are on the feeder")
        if len(names) == 1:
            return names.pop()

        # The feeder can't take a list of single cages, so it gets their groups minus the cages left out
        groups = "".join(sorted({name[0] for name in names}))
        skipped = [
            cage
            for group in groups
            for number in range(1, CAGES_PER_GROUP + 1)
            if (cage := f"{group}{number}") not in names
        ]
        target = "ALL" if groups == FEEDER_GROUPS else groups
        return f"{target}!{','.join(skipped)}" if skipped else target
