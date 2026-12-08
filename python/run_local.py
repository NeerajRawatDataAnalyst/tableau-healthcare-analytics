"""Local end-to-end runner: CSV -> DuckDB (staging, star schema, KPI + rpt views, DQ gate) -> model,
forecast, planted-signal checks -> python/outputs/metrics.json.

Every number in the README "Demo Results" section and in the dashboard mockups comes from this file's
output. Usage: python python/run_local.py [--db path.duckdb]
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import census_forecast
import pipeline
import readmission_model
from generate_data import PLANTED, SEED

OUT = Path(__file__).resolve().parent / "outputs" / "metrics.json"
Y = "year(month_start) = 2025"


def q(con, sql, params=None):
    return con.execute(sql, params or []).df()


def scalar(con, sql):
    return con.execute(sql).fetchone()[0]


def records(df):
    out = []
    for r in df.to_dict(orient="records"):
        out.append({k: (v.date().isoformat() if isinstance(v, pd.Timestamp) and v == v.normalize()
                        else v.isoformat() if hasattr(v, "isoformat") else None if isinstance(v, float) and np.isnan(v)
                        else float(v) if isinstance(v, (np.floating, float)) else int(v) if isinstance(v, (np.integer,))
                        else bool(v) if isinstance(v, np.bool_) else v) for k, v in r.items()})
    return out


def headline(con, year: int) -> dict:
    y = f"year(month_start) = {year}"
    k = {}
    k["ip_discharges"] = int(scalar(con, f"SELECT SUM(discharges) FROM vw_los_monthly WHERE {y}"))
    k["alos_days"] = scalar(con, f"SELECT SUM(los_days) * 1.0 / SUM(discharges) FROM vw_los_monthly WHERE {y}")
    k["los_oe_ratio"] = scalar(con, f"SELECT SUM(los_days) / SUM(expected_los_days) FROM vw_los_monthly WHERE {y}")
    k["avg_daily_census"] = scalar(con, f"SELECT AVG(midnight_census) FROM vw_census_network_daily WHERE year(census_date) = {year}")
    k["occupancy_rate"] = scalar(con, f"SELECT SUM(midnight_census) * 1.0 / SUM(staffed_beds) FROM vw_census_network_daily WHERE year(census_date) = {year}")
    # readmissions: index discharges Jan-Nov (complete 30-day follow-up before the as-of date)
    r = con.execute(f"SELECT COUNT(*), SUM(readmit_30d) FROM vw_readmission_index WHERE year(discharge_date) = {year} AND month(discharge_date) <= 11").fetchone()
    k["readmission_index_stays"], k["readmissions_30d"] = int(r[0]), int(r[1])
    k["readmission_rate_30d"] = r[1] / r[0]
    e = con.execute(f"SELECT COUNT(*), median(door_to_provider_min), AVG(CASE WHEN is_lwbs THEN 1.0 ELSE 0 END) FROM fact_ed_visit WHERE year(arrival_date) = {year}").fetchone()
    k["ed_visits"], k["ed_median_door_to_provider_min"], k["ed_lwbs_rate"] = int(e[0]), float(e[1]), float(e[2])
    k["or_utilization"] = scalar(con, f"SELECT SUM(in_room_minutes) * 1.0 / SUM(available_minutes) FROM vw_or_utilization_monthly WHERE {y}")
    k["top_box_rate"] = scalar(con, f"SELECT SUM(top_box_responses) * 1.0 / SUM(responses) FROM vw_satisfaction_monthly WHERE {y}")
    c = con.execute(f"""SELECT SUM(billed_amount), SUM(allowed_amount), SUM(paid_amount), SUM(initially_denied_claims) * 1.0 / SUM(adjudicated_claims), SUM(claims)
                        FROM vw_claims_payer_monthly WHERE {y}""").fetchone()
    k["billed_amount"], k["allowed_amount"], k["paid_amount"], k["initial_denial_rate"], k["claims"] = float(c[0]), float(c[1]), float(c[2]), float(c[3]), int(c[4])
    k["net_collection_rate_closed"] = scalar(con, f"SELECT SUM(paid_amount) / SUM(allowed_amount) FROM fact_claim WHERE closed_date IS NOT NULL AND year(submit_date) = {year}")
    return {kk: (float(v) if isinstance(v, (float, np.floating)) else v) for kk, v in k.items()}


def planted_signals(con, forecast_res) -> dict:
    s = {}
    # 1. rising LOS unit: slope of monthly LOS O/E per inpatient unit
    df = q(con, "SELECT dept_id, month_start, SUM(los_days) / SUM(expected_los_days) AS oe FROM vw_los_monthly GROUP BY ALL ORDER BY 1, 2")
    slopes = {}
    for dept, g in df.groupby("dept_id"):
        t = np.arange(len(g))
        slopes[dept] = float(np.polyfit(t, g.oe.to_numpy(), 1)[0] * 12)  # change in O/E per year
    top = max(slopes, key=slopes.get)
    first = q(con, f"SELECT dept_id, SUM(los_days) / SUM(expected_los_days) oe FROM vw_los_monthly WHERE month_start < DATE '2024-07-01' GROUP BY 1")
    last = q(con, f"SELECT dept_id, SUM(los_days) / SUM(expected_los_days) oe FROM vw_los_monthly WHERE month_start >= DATE '2025-07-01' GROUP BY 1")
    f0, l0 = dict(zip(first.dept_id, first.oe)), dict(zip(last.dept_id, last.oe))
    others = [l0[d] / f0[d] - 1 for d in f0 if d != PLANTED["rising_los_unit"]]
    s["rising_los_unit"] = {"planted": PLANTED["rising_los_unit"], "detected": top,
                            "recovered": top == PLANTED["rising_los_unit"],
                            "oe_slope_per_year": slopes[top], "next_highest_slope": sorted(slopes.values())[-2],
                            "oe_h1_2024": f0[top], "oe_h2_2025": l0[top], "change_pct": l0[top] / f0[top] - 1,
                            "median_change_other_units": float(np.median(others)),
                            "slope_by_unit": slopes}
    # 2. high-denial payer and its top reason
    dp = q(con, "SELECT payer_id, SUM(initially_denied_claims) * 1.0 / SUM(adjudicated_claims) AS rate FROM vw_claims_payer_monthly GROUP BY 1")
    rates = dict(zip(dp.payer_id, dp.rate))
    worst = max(rates, key=rates.get)
    rr = q(con, f"SELECT denial_reason_code, denied_claims FROM vw_denial_reasons WHERE payer_id = '{worst}' ORDER BY 2 DESC")
    others_rate = [v for k, v in rates.items() if k != worst and v > 0]
    s["high_denial_payer"] = {"planted": PLANTED["high_denial_payer"], "detected": worst,
                              "recovered": worst == PLANTED["high_denial_payer"] and rr.denial_reason_code.iloc[0] == PLANTED["high_denial_top_reason"],
                              "denial_rate": rates[worst], "median_other_insured_payers": float(np.median(others_rate)),
                              "top_reason": rr.denial_reason_code.iloc[0],
                              "top_reason_share": float(rr.denied_claims.iloc[0] / rr.denied_claims.sum())}
    # 3. winter census surge
    w = con.execute("""SELECT AVG(CASE WHEN month(census_date) IN (12, 1, 2) THEN midnight_census END),
                              AVG(CASE WHEN month(census_date) IN (6, 7, 8) THEN midnight_census END)
                       FROM vw_census_network_daily""").fetchone()
    peak = q(con, "SELECT month(census_date) m, AVG(midnight_census) c FROM vw_census_network_daily GROUP BY 1 ORDER BY 2 DESC LIMIT 1")
    s["winter_census_surge"] = {"planted": "respiratory/infection DRGs peak mid-January", "winter_avg_census": w[0],
                                "summer_avg_census": w[1], "winter_vs_summer": w[0] / w[1] - 1,
                                "peak_month": int(peak.m.iloc[0]),
                                "recovered": (w[0] / w[1] - 1) > 0.10 and int(peak.m.iloc[0]) in (12, 1, 2)}
    # 4. ED crowding
    ed = q(con, "SELECT facility_id, median(door_to_provider_min) d2p, AVG(CASE WHEN is_lwbs THEN 1.0 ELSE 0 END) lwbs FROM fact_ed_visit GROUP BY 1 ORDER BY 1")
    wl = ed.loc[ed.lwbs.idxmax()]
    s["ed_crowding"] = {"planted": PLANTED["ed_crowding_facility"], "detected": wl.facility_id,
                        "recovered": wl.facility_id == PLANTED["ed_crowding_facility"] and ed.loc[ed.d2p.idxmax()].facility_id == wl.facility_id,
                        "by_facility": records(ed)}
    # 5. planted defects quarantined
    qe = scalar(con, "SELECT COUNT(*) FROM quarantine_encounters WHERE quarantine_reason = 'discharge_before_admit'")
    qo = scalar(con, "SELECT COUNT(*) FROM quarantine_claims WHERE quarantine_reason = 'orphan_encounter'")
    qc = scalar(con, "SELECT COUNT(*) FROM quarantine_claims WHERE quarantine_reason = 'encounter_quarantined'")
    s["planted_defects"] = {"bad_date_encounters_planted": PLANTED["bad_date_encounters"], "bad_date_encounters_quarantined": int(qe),
                            "orphan_claims_planted": PLANTED["orphan_claims"], "orphan_claims_quarantined": int(qo),
                            "claims_of_quarantined_encounters": int(qc),
                            "recovered": qe == PLANTED["bad_date_encounters"] and qo == PLANTED["orphan_claims"]}
    return s


def dashboard_series(con) -> dict:
    d = {}
    d["network_monthly"] = records(q(con, "SELECT * FROM vw_kpi_network_monthly"))
    d["admissions_by_facility_month"] = records(q(con, """SELECT facility_id, CAST(date_trunc('month', admit_date) AS DATE) month_start, COUNT(*) n
        FROM vw_ip_stays WHERE admit_date >= (SELECT period_start FROM cfg) GROUP BY ALL ORDER BY 1, 2"""))
    d["census_daily"] = records(q(con, "SELECT census_date, midnight_census, staffed_beds FROM vw_census_network_daily ORDER BY 1"))
    d["occupancy_unit_month"] = records(q(con, "SELECT dept_id, month_start, occupancy_rate FROM vw_census_monthly ORDER BY 1, 2"))
    d["los_oe_unit_month"] = records(q(con, "SELECT dept_id, month_start, SUM(los_days) / SUM(expected_los_days) oe, SUM(discharges) n FROM vw_los_monthly GROUP BY ALL ORDER BY 1, 2"))
    d["los_by_drg_2025"] = records(q(con, f"""SELECT l.drg_group_id, g.drg_group_name, SUM(discharges) n, SUM(los_days) * 1.0 / SUM(discharges) alos,
        AVG(g.expected_los_days) elos, SUM(los_days) / SUM(l.expected_los_days) oe FROM vw_los_monthly l JOIN dim_diagnosis_group g USING (drg_group_id)
        WHERE {Y} GROUP BY ALL ORDER BY oe DESC"""))
    d["readmission_by_facility_2025"] = records(q(con, """SELECT facility_id, COUNT(*) n, SUM(readmit_30d) r, AVG(readmit_30d) rate FROM vw_readmission_index
        WHERE year(discharge_date) = 2025 AND month(discharge_date) <= 11 GROUP BY 1 ORDER BY 1"""))
    d["readmission_by_drg_network"] = records(q(con, """SELECT drg_group_id, SUM(index_stays) n, SUM(readmissions) r, SUM(readmissions) * 1.0 / SUM(index_stays) rate,
        BOOL_OR(is_suppressed) any_suppressed FROM rpt_readmission_drg_facility GROUP BY 1 ORDER BY rate DESC"""))
    d["rpt_readmission_unit_quarter_2025"] = records(q(con, "SELECT * FROM rpt_readmission_unit_quarter WHERE year_quarter LIKE '2025%' AND year_quarter <> '2025-Q4' ORDER BY dept_id, year_quarter"))
    d["suppression_summary"] = records(q(con, """SELECT 'rpt_readmission_unit_quarter' v, COUNT(*) rows_total, SUM(CASE WHEN is_suppressed THEN 1 ELSE 0 END) rows_suppressed FROM rpt_readmission_unit_quarter
        UNION ALL SELECT 'rpt_readmission_drg_facility', COUNT(*), SUM(CASE WHEN is_suppressed THEN 1 ELSE 0 END) FROM rpt_readmission_drg_facility
        UNION ALL SELECT 'rpt_los_drg_facility_month', COUNT(*), SUM(CASE WHEN is_suppressed THEN 1 ELSE 0 END) FROM rpt_los_drg_facility_month
        UNION ALL SELECT 'rpt_satisfaction_unit_month', COUNT(*), SUM(CASE WHEN is_suppressed THEN 1 ELSE 0 END) FROM rpt_satisfaction_unit_month"""))
    d["ed_monthly"] = records(q(con, "SELECT facility_id, month_start, ed_visits, median_door_to_provider_min, lwbs_rate, admit_rate FROM vw_ed_monthly ORDER BY 1, 2"))
    d["ed_by_hour_2025"] = records(q(con, """SELECT facility_id, arrival_hour, COUNT(*) / 365.0 arrivals_per_day, median(door_to_provider_min) d2p
        FROM fact_ed_visit WHERE year(arrival_date) = 2025 GROUP BY ALL ORDER BY 1, 2"""))
    d["or_monthly"] = records(q(con, "SELECT * FROM vw_or_utilization_monthly ORDER BY 1, 2"))
    d["payer_2025"] = records(q(con, f"""SELECT payer_id, payer_name, SUM(claims) claims, SUM(billed_amount) billed, SUM(allowed_amount) allowed, SUM(paid_amount) paid,
        SUM(initially_denied_claims) * 1.0 / NULLIF(SUM(adjudicated_claims), 0) denial_rate FROM vw_claims_payer_monthly WHERE {Y} GROUP BY ALL ORDER BY 1"""))
    d["denial_rate_payer_month"] = records(q(con, """SELECT payer_id, month_start, SUM(initially_denied_claims) * 1.0 / NULLIF(SUM(adjudicated_claims), 0) rate
        FROM vw_claims_payer_monthly GROUP BY ALL ORDER BY 1, 2"""))
    d["denial_reasons"] = records(q(con, """SELECT denial_reason_code, denial_reason, SUM(denied_claims) n, SUM(CASE WHEN payer_id = 'P04' THEN denied_claims ELSE 0 END) n_p04,
        SUM(denied_allowed_amount) amount FROM vw_denial_reasons GROUP BY ALL ORDER BY n DESC"""))
    d["ar_days_asof"] = records(q(con, """SELECT a.payer_id, p.payer_name, open_ar_amount, days_in_ar FROM vw_ar_days a JOIN dim_payer p USING (payer_id)
        WHERE as_of = (SELECT as_of_date FROM cfg) ORDER BY days_in_ar DESC"""))
    d["ar_days_network_month"] = records(q(con, """SELECT as_of, SUM(open_ar_amount) / SUM(avg_daily_net_revenue) days_in_ar FROM vw_ar_days GROUP BY 1 ORDER BY 1"""))
    d["satisfaction_facility_2025"] = records(q(con, f"""SELECT facility_id, SUM(responses) n, SUM(top_box_responses) * 1.0 / SUM(responses) top_box
        FROM vw_satisfaction_monthly WHERE {Y} GROUP BY 1 ORDER BY 1"""))
    d["payer_mix_encounters_2025"] = records(q(con, """SELECT p.payer_name, COUNT(*) n FROM fact_encounter e JOIN dim_payer p USING (payer_id)
        WHERE encounter_type = 'IP' AND year(admit_date) = 2025 GROUP BY 1 ORDER BY 2 DESC"""))
    return d


def main(db_path: str = ":memory:") -> dict:
    timings = {}
    t = time.perf_counter()
    con = pipeline.build(db_path)
    timings["build_duckdb_all_layers_s"] = time.perf_counter() - t
    t = time.perf_counter()
    dq = pipeline.dq_results(con)
    timings["dq_checks_s"] = time.perf_counter() - t
    t = time.perf_counter()
    model = readmission_model.train_and_evaluate(readmission_model.load_features(con))
    timings["readmission_model_s"] = time.perf_counter() - t
    t = time.perf_counter()
    y = census_forecast.load_series(con)
    fc = census_forecast.backtest(y, [date(2025, m, 1) for m in range(7, 13)])
    fwd = census_forecast.fit_forecast(y, census_forecast.HORIZON)
    fc["forward_forecast"] = [{"date": i.date().isoformat(), "forecast": float(v)} for i, v in fwd.items()]
    timings["census_forecast_s"] = time.perf_counter() - t

    rows = {tname: int(scalar(con, f"SELECT COUNT(*) FROM {tname}")) for tname in
            ["fact_encounter", "fact_bed_day", "fact_ed_visit", "fact_claim", "fact_or_case", "fact_survey",
             "dim_date", "dim_facility", "dim_department", "dim_payer", "dim_diagnosis_group", "dim_provider", "dim_patient"]}
    enc_mix = dict(con.execute("SELECT encounter_type, COUNT(*) FROM fact_encounter GROUP BY 1 ORDER BY 1").fetchall())
    data_dir = pipeline.DATA_DIR
    files = {p.name: p.stat().st_size for p in sorted(data_dir.glob("*.csv"))}
    t = time.perf_counter()
    q(con, "SELECT * FROM vw_kpi_network_monthly")
    timings["kpi_network_monthly_query_ms"] = (time.perf_counter() - t) * 1000
    metrics = {
        "run": {"as_of_date": "2025-12-31", "reporting_period": "2024-01-01 to 2025-12-31", "seed": SEED,
                "engine": "DuckDB (local stand-in for the cloud SQL warehouse)", "timings": timings},
        "data": {"fact_rows": rows, "encounters_by_type": {k: int(v) for k, v in enc_mix.items()},
                 "sample_data_files": len(files), "sample_data_mb": sum(files.values()) / 1e6,
                 "largest_file_mb": max(files.values()) / 1e6},
        "dq": {"results": records(dq), "block_checks": int((dq.severity == "BLOCK").sum()),
               "block_passed": int(((dq.severity == "BLOCK") & (dq.status == "PASS")).sum()),
               "warn": records(dq[dq.status == "WARN"]), "publish_allowed": bool(((dq.severity == "BLOCK") & (dq.status != "PASS")).sum() == 0)},
        "kpis_2025": headline(con, 2025),
        "kpis_2024": headline(con, 2024),
        "ar_days_network_asof": float(scalar(con, "SELECT SUM(open_ar_amount) / SUM(avg_daily_net_revenue) FROM vw_ar_days WHERE as_of = (SELECT as_of_date FROM cfg)")),
        "readmission_model": model,
        "census_forecast": fc,
        "planted_signals": planted_signals(con, fc),
        "dashboard": dashboard_series(con),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return metrics


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=":memory:", help="optional DuckDB file to keep (gitignored)")
    m = main(ap.parse_args().db)
    k = m["kpis_2025"]
    print(f"DQ: {m['dq']['block_passed']}/{m['dq']['block_checks']} BLOCK checks passed, publish_allowed={m['dq']['publish_allowed']}")
    for name, v in k.items():
        print(f"  {name:34s} {v:,.4f}" if isinstance(v, float) else f"  {name:34s} {v:,}")
    print(f"  {'ar_days_network_asof':34s} {m['ar_days_network_asof']:.1f}")
    rm, fc = m["readmission_model"], m["census_forecast"]
    print(f"Readmission model: AUC test {rm['auc_test']:.3f} (train {rm['auc_train']:.3f}), top-decile lift {rm['top_decile_lift']:.2f}x")
    print(f"Census forecast MAPE: model {fc['mape_model']:.2%} | seasonal naive {fc['mape_seasonal_naive']:.2%} | last year {fc['mape_same_weekday_last_year']:.2%}")
    for name, s in m["planted_signals"].items():
        print(f"Signal {name:22s} recovered={s['recovered']}")
    print(f"Wrote {OUT}")
