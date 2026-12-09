import math, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic import make_floor
from medgas_architect.pipeline import run
from medgas_architect.understand.engine import understand, load_state

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}}


def understand_spec(spec):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "floor.dxf")
    truth = make_floor(p, spec)
    understand(p, os.path.join(d, "u"), unit=spec.get("unit", "m"), project=PROJECT, maps=False)
    return truth, load_state(os.path.join(d, "u")), d


def full_run(spec, project=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "floor.dxf")
    truth = make_floor(p, spec)
    pr = dict(PROJECT, **(project or {}))
    pr.setdefault("source", {"floor": "F1", "xy": list(truth["source"])})
    r = run(p, os.path.join(d, "run"), unit=spec.get("unit", "m"), project=pr, maps=False)
    return truth, r


def matched(truth, demands, f, tol_m=0.6):
    """number of truth positions with a demand within tol at the head wall"""
    n = 0
    for t in truth["positions"]:
        if any(math.dist(t["connection"], x.xy) * f <= tol_m for x in demands):
            n += 1
    return n
