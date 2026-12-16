"""One watcher per kind of source, all with the same interface (see base.py)."""

from .ecfr import EcfrWatcher
from .federal_register import FederalRegisterWatcher
from .fedramp import FedrampWatcher
from .fedramp_updates import FedrampFeedsWatcher, FedrampRfcWatcher
from .iso import IsoWatcher
from .nist import NistWatcher

WATCHERS = {
    "nist": NistWatcher,
    "fedramp": FedrampWatcher,
    "fedramp_feeds": FedrampFeedsWatcher,
    "fedramp_rfcs": FedrampRfcWatcher,
    "ecfr": EcfrWatcher,
    "federal_register": FederalRegisterWatcher,
    "iso": IsoWatcher,
}
