from .models import Seminar

# Import site modules for easy access
from . import tche, dcb, trpma, taiwanbio, tmhima, ibmi, bmes
from . import dia_global, phrma, ispe, dia_webinar, ifpma

# List of enabled site parsers
ENABLED_PARSERS = [
    tche,
    dcb,
    trpma,
    taiwanbio,
    tmhima,
    ibmi,
    bmes,
    dia_global,
    phrma,
    ispe,
    dia_webinar,
    ifpma,
]