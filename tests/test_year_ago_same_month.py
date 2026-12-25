"""Issue #317 (25 Dec 2026) printed remittance "down 8.8%" on a year ago. It compared
November 2026 with DECEMBER 2025. Against November 2025 it was UP 1.8%. Exports carried the
same fault. All values are EconDelta's published metric_history_monthly rows."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

import pytest

from brief import pipeline_v6
from brief.history import HistoryRow
from brief.pipeline_v6 import summarize_series_points
from brief.v6_schema import SeriesPointV6

REMIT = "remittance_usd_mn_monthly"
EXPORTS = "exports_usd_mn_monthly"


def _p(key, ts, value):
    return SeriesPointV6(key=key, ts=ts, value=value)


def test_the_month_next_door_is_not_a_year_ago():
    """The 12-month chart starts at Dec 2025, so it holds no Nov 2025 point at all."""
    digest = summarize_series_points([_p(REMIT, "2025-12-01", 3223.7), _p(REMIT, "2026-11-01", 2940.5)])
    assert (digest[REMIT]["value_1y_ago"], digest[REMIT]["ts_1y_ago"]) == (None, None)


def test_a_month_end_stamp_still_finds_the_same_month_stamped_at_its_start():
    """30 Nov 2026 minus a year is one day from 1 Dec 2025 and 29 from 1 Nov 2025."""
    digest = summarize_series_points([_p(EXPORTS, "2025-11-01", 4036.3), _p(EXPORTS, "2025-12-01", 4281.3),
                                      _p(EXPORTS, "2026-11-30", 4006.24)])
    assert (digest[EXPORTS]["value_1y_ago"], digest[EXPORTS]["ts_1y_ago"]) == (4036.3, "2025-11-01")


def test_a_daily_series_takes_the_nearest_session_in_that_month():
    digest = summarize_series_points([_p("dsex", "2025-12-18", 5000.0), _p("dsex", "2025-12-24", 5100.0),
                                      _p("dsex", "2026-12-24", 5612.38)], daily=True)
    assert digest["dsex"]["ts_1y_ago"] == "2025-12-24"


def test_a_daily_series_keeps_its_year_ago_session_across_a_month_edge():
    """The daily chart window opens 365 days before today, so in the first days of a
    month the nearest session a year back can sit one month over."""
    digest = summarize_series_points([_p("dsex", "2026-01-01", 5000.0), _p("dsex", "2026-12-31", 5600.0)],
                                     daily=True)
    assert digest["dsex"]["ts_1y_ago"] == "2026-01-01"


def test_a_daily_series_that_starts_too_late_has_no_year_ago_point():
    digest = summarize_series_points([_p("bofr", "2026-01-20", 9.9), _p("bofr", "2026-12-24", 9.39)],
                                     daily=True)
    assert digest["bofr"]["value_1y_ago"] is None


@pytest.mark.parametrize("last,prior", [("2028-02-29", "2027-02-28"), ("2027-01-01", "2026-01-01")])
def test_leap_day_and_new_year(last, prior):
    digest = summarize_series_points([_p("k", prior, 1.0), _p("k", last, 2.0)])
    assert digest["k"]["ts_1y_ago"] == prior


class _RemitHistory:
    """Newest-first rows per id, honouring `limit`, like the real client."""

    MONTHS = [(date(2025 + (m + 9) // 12, (m + 9) % 12 + 1, 1), v) for m, v in enumerate(
        [2500.0, 2889.7, 3223.7, 3100.0, 3000.0, 3300.0, 2900.0, 2950.0, 2820.0, 2858.68, 2700.0,
         2800.0, 2750.0, 2940.5])]

    def __init__(self, **_kw):
        pass

    def get_history_window(self, metric_ids, *, limit, table):
        rows = [HistoryRow(REMIT, d, v, "BB") for d, v in reversed(self.MONTHS)]
        return {mid: rows[: limit // len(metric_ids)] if mid == REMIT else [] for mid in metric_ids}


def test_remittance_is_up_on_a_year_ago_and_the_digest_still_describes_the_drawn_chart():
    today = date(2026, 12, 25)
    with patch("brief.history.MetricHistoryClient", _RemitHistory), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_dsex", return_value=([], [])), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_brent", return_value=[]), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_money_market", return_value=[]):
        digest = pipeline_v6._fetch_series_summaries(
            today=today, http=None, supabase_url="x", service_key="y")["remit"][REMIT]

    assert digest["last_value"] == 2940.5
    assert digest["value_1y_ago"] == 2889.7
    assert digest["last_value"] / digest["value_1y_ago"] - 1 == pytest.approx(0.0176, abs=1e-4)
    # The reader's chart is 12 points from Dec 2025; the extra month must not leak into
    # what the editor says the chart shows.
    chart = pipeline_v6.chart_series_fetcher.fetch_remit_monthly(_RemitHistory(), today=today)[REMIT]
    assert digest["n"] == len(chart) == 12
    assert (digest["first_ts"], digest["first_value"]) == (chart[0].ts, chart[0].value)
    assert digest["min"] == min(p.value for p in chart)


def test_the_daily_fetchers_ask_for_the_daily_rule():
    """1 Jan 2027: the DSEX window opens in January 2026, the newest close is 31 Dec."""
    edge = [_p("dsex", "2026-01-01", 5000.0), _p("dsex", "2026-12-31", 5600.0)]
    with patch("brief.history.MetricHistoryClient", _RemitHistory), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_dsex", return_value=(edge, [])), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_brent", return_value=edge), \
         patch("brief.pipeline_v6.chart_series_fetcher.fetch_money_market", return_value=edge):
        out = pipeline_v6._fetch_series_summaries(
            today=date(2027, 1, 1), http=None, supabase_url="x", service_key="y")
    assert {out[slug]["dsex"]["ts_1y_ago"] for slug in ("dse", "iran", "banking")} == {"2026-01-01"}
