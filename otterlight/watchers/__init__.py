"""One watcher per kind of source, all with the same interface (see base.py)."""

from .ecfr import EcfrWatcher
from .federal_register import FederalRegisterWatcher
from .fedramp import FedrampWatcher
from .iso import IsoWatcher
from .nist import NistWatcher

WATCHERS = {
    "nist": NistWatcher,
    "fedramp": FedrampWatcher,
    "ecfr": EcfrWatcher,
    "federal_register": FederalRegisterWatcher,
    "iso": IsoWatcher,
}
