"""The BAFU 2025 database as a ``System``: a second real case, at a tenth of ecoinvent's size and above.

The Life Cycle Inventory database of the Swiss Federal Administration (BAFU:2025), by the
Federal Office for the Environment (FOEN): 11,747 processes. Brightway's file server hosts it as
the project archive that ``bw2io.install_project("BAFU-2025-v2")`` downloads, read here as
``bwbench.useeio`` reads USEEIO's: the processed datapackages, renumbered, values unchanged.

FOEN's terms allow its use in LCA studies but not its distribution, alone or inside another
database. So the archive is fetched at run time into the cache, never into this repository or
a published dataset, and only timings and aggregate statistics leave the machine.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bwbench import useeio
from bwbench.cache import data_root
from bwbench.profiles import ARCHIVE_PINS

if TYPE_CHECKING:
    from pathlib import Path

    from bwbench.matrices import System
    from bwbench.profiles import Profile

URL, SHA256, METHODS = ARCHIVE_PINS["bafu"]


def archive() -> Path:
    """The project archive in the cache, downloaded on first use."""
    return useeio.fetch(data_root() / "bafu-2025-v2.tar.gz", URL, SHA256)


def system(p: Profile, seed: int) -> System:
    """The BAFU 2025 system of profile ``p``, fetched into the cache on first use."""
    return useeio.archive_system("bafu", p, seed, archive(), METHODS)
