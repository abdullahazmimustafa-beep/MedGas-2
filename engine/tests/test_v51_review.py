"""Engine 5.1 review round (independent reviewer of 5a21ebe, data/review51/review_visual.py): his tests kept as
regression tests, plus the fixes' own tests."""

import copy, json, os, sys, tempfile
import numpy as np
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from test_v51_visual import built, fixture_reply, Fixture, region_at_m
from test_v50_proposals import PROJECT
from medgas_architect.understand import visual as VI
from medgas_architect.agent.exchange import Exchange
from medgas_architect.plan import proposals as PR
from medgas_architect import legend_mode as LM
from medgas_architect.pipeline import run

RUN = {"programme": {"approved": True, "source": "synthetic test"}}


def test_provider_failure_leaves_the_run_as_without_visual_reading():
    d, p, truth, S, rec = built()
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project=RUN)

    class Boom:
        supports_tools = False; label = "boom"
        def __call__(self, task, prompt, request, tools=None):
            if task == "floor_reading":
                raise RuntimeError("simulated provider outage")
            return {"contract": "1.0", "task": task, "request_id": request.get("request_id", ""), "items": []}
    try:
        r = run(p, os.path.join(d, "run"), unit="m", project=dict(RUN, legend_answers=ans), maps=False, legend=True, provider=Boom())
    except Exception as ex:
        pytest.fail(f"provider failure broke the run: {type(ex).__name__}: {ex}")
    assert r["legend"]["completeness"]["status"] == "COMPLETE"



def test_a_failed_visual_reading_is_listed_with_its_floor_and_reason():
    d, p, truth, S, rec = built()

    class Boom:
        supports_tools = False; label = "boom"
        def __call__(self, task, prompt, request, tools=None):
            raise RuntimeError("simulated provider outage")
    res, visual = LM.visual_stage(p, d, S, PROJECT, rec, provider=Boom())
    assert visual == {}
    fl = next(iter(res["floors"].values()))
    assert fl["status"] == "failed" and "simulated provider outage" in fl["reason"]
    it = res["items"][0]
    assert it["code"] == "L-VISUAL-FAILED" and it["message"].startswith("visual reading failed on floor ")
