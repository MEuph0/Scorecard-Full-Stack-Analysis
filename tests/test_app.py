"""Fire every Dash callback once, the way a browser does when the page opens.

Chart functions can all be right while the wiring between them and the page is
wrong (a missing output, a misspelled ID). Only calling the callbacks shows that.
"""
import importlib

import pytest
from dash.development.base_component import Component

import dashboard.data
from test_dashboard import make


@pytest.fixture(scope="module")
def app():
    """The real app, fed a small made-up table instead of the database."""
    schools = make([dict(control=c, undergrad_enrollment=100 + i, admission_rate=(i % 10) / 10,
                         avg_net_price=9000 + 100 * i, cost_of_attendance=20000 + 100 * i,
                         sat_avg=1000 + i, pell_share=i / 200, completion_rate_4yr=i / 150,
                         median_debt_completers=15000 + 10 * i, median_earnings_10yr=40000 + 150 * i)
                    for i, c in enumerate(["Public", "Private nonprofit", "Private for-profit"] * 40)])
    original = dashboard.data.load_schools
    dashboard.data.load_schools = lambda: schools
    try:
        yield importlib.import_module("dashboard.app").app
    finally:
        dashboard.data.load_schools = original


def _value(app, dep):
    found = next(c for c in app.layout._traverse() if isinstance(c, Component)
                 and getattr(c, "id", None) == dep["id"])
    return dict(dep, value=getattr(found, dep["property"], None))


def test_every_callback_answers(app):
    client = app.server.test_client()
    assert client.get("/").status_code == 200
    callbacks = client.get("/_dash-dependencies").get_json()
    assert len(callbacks) == 5
    for cb in callbacks:
        ids = [part.rsplit(".", 1) for part in cb["output"].strip(".").split("...")]
        outputs = [dict(id=i, property=p) for i, p in ids]
        inputs = [_value(app, d) for d in cb["inputs"]]
        reply = client.post("/_dash-update-component", json=dict(
            output=cb["output"], outputs=outputs if len(outputs) > 1 else outputs[0], inputs=inputs,
            state=[_value(app, d) for d in cb["state"]],
            changedPropIds=[f"{inputs[0]['id']}.{inputs[0]['property']}"]))
        assert reply.status_code == 200, cb["output"]


def test_school_picker_defaults_are_real_options(app):
    picker = next(c for c in app.layout._traverse() if getattr(c, "id", None) == "schools")
    assert picker.value and set(picker.value) <= {o["value"] for o in picker.options}
