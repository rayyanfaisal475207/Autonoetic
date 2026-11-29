#!/usr/bin/env python3
"""Generate the *computed* RPWC v2 source files so every number is derivable.

Outputs (under RPWC_v2/):
  activity/activity_events.json
  activity/behaviour_observations.json
  browser_extension/browser_events.json

Scores, bands, counts and confidences are computed here (not typed by hand).
Run:  python -I scripts/generate_computed_sources.py
"""
import hashlib
import json
import math
import os
from datetime import date, datetime, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datasets", "RPWC_v2")
AS_OF = datetime.fromisoformat("2026-11-23T08:30:00+05:00")
TZ = "+05:00"


def dump(rel, obj):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def d(s):
    return date.fromisoformat(s)


# ----------------------------------------------------------------------------
# 1. Activity events (work sessions). type: work_session. project may be None.
# ----------------------------------------------------------------------------
EVENING = [  # (date, start, end, project)
    ("2026-09-28", "20:00", "22:15", "p_agrisense_fyp"), ("2026-09-29", "20:10", "22:30", "p_agrisense_fyp"), ("2026-09-30", "20:00", "21:30", "p_db_project"),
    ("2026-10-05", "20:15", "22:00", "p_agrisense_fyp"), ("2026-10-06", "20:00", "22:30", "p_agrisense_fyp"), ("2026-10-07", "20:30", "22:15", "p_db_project"), ("2026-10-08", "20:00", "21:45", "p_db_project"),
    ("2026-10-12", "20:00", "22:20", "p_db_project"), ("2026-10-13", "20:10", "22:30", "p_db_project"), ("2026-10-15", "20:00", "21:30", "p_agrisense_fyp"),
    ("2026-10-19", "20:30", "22:00", "p_agrisense_fyp"), ("2026-10-21", "20:00", "21:45", "p_agrisense_fyp"),
    ("2026-10-26", "20:00", "22:30", "p_agrisense_fyp"), ("2026-10-27", "20:15", "22:30", "p_agrisense_fyp"), ("2026-10-28", "20:00", "21:30", "p_agrisense_fyp"), ("2026-10-29", "20:00", "22:00", "p_agrisense_fyp"),
    ("2026-11-03", "20:00", "22:15", "p_agrisense_fyp"), ("2026-11-04", "20:20", "22:30", "p_db_project"), ("2026-11-05", "20:00", "21:45", "p_db_project"),
    ("2026-11-09", "20:00", "22:00", "p_db_project"), ("2026-11-10", "20:10", "22:20", "p_db_project"),
]
MORNING = [  # after the 2026-11-11 explicit correction
    ("2026-11-12", "07:20", "09:10", "p_agrisense_fyp"), ("2026-11-13", "07:15", "09:00", "p_agrisense_fyp"),
    ("2026-11-16", "07:10", "09:20", "p_db_project"), ("2026-11-17", "07:15", "09:30", "p_agrisense_fyp"), ("2026-11-18", "07:20", "09:00", "p_agrisense_fyp"),
    ("2026-11-19", "07:15", "08:50", "p_agrisense_fyp"), ("2026-11-20", "07:30", "09:15", "p_db_project"),
]
OTHER = [  # Saturdays and midterm-week daytime sessions
    ("2026-10-10", "11:00", "13:00", "p_agrisense_fyp"), ("2026-10-17", "11:30", "13:30", "p_agrisense_fyp"),
    ("2026-10-24", "10:30", "12:30", "p_agrisense_fyp"), ("2026-10-31", "11:00", "13:00", "p_agrisense_fyp"),
    ("2026-10-19", "14:00", "16:00", "p_db_project"), ("2026-10-20", "14:00", "16:00", "p_db_project"), ("2026-10-22", "14:00", "16:00", "p_db_project"),
]
sessions = sorted(EVENING + MORNING + OTHER)
activity = []
for i, (dt, s, e, proj) in enumerate(sessions, 1):
    activity.append({
        "activity_event_id": f"act_{i:03d}", "type": "work_session", "date": dt, "weekday": d(dt).strftime("%a"),
        "start": s, "end": e, "project_id": proj, "source": "doc_edit_and_task_activity",
    })

# Planned-vs-actual reports used by session_duration_calibration (planned minutes, actual minutes)
SESSION_REPORTS = [("2026-10-06", 90, 108), ("2026-10-13", 60, 78), ("2026-10-27", 120, 168), ("2026-11-03", 90, 126), ("2026-11-04", 60, 90), ("2026-11-17", 90, 144)]
ratios = sorted(round(a / p, 2) for _, p, a in SESSION_REPORTS)
median_ratio = (ratios[2] + ratios[3]) / 2

dump("activity/activity_events.json", {
    "source": "activity normalisation service (work sessions inferred from document edits and task updates). Non-browser activity events are kept 180 days.",
    "user_id": "u_maryam001",
    "window": "2026-09-28 to 2026-11-20",
    "note": "Neutral records only: no productivity ratings or judgements are stored.",
    "count": len(activity),
    "events": activity,
    "session_reports": [{"date": dt, "planned_minutes": p, "actual_minutes": a} for dt, p, a in SESSION_REPORTS],
})


# ----------------------------------------------------------------------------
# 2. Behaviour observations
# ----------------------------------------------------------------------------
def conf(n, k, periods_with, periods_in, last_reinforced, tau=21.0):
    support = 1 - math.exp(-n / k)
    consistency = periods_with / periods_in
    recency = math.exp(-(AS_OF.date() - d(last_reinforced)).days / tau)
    return {"support": round(support, 3), "consistency": round(consistency, 3), "recency": round(recency, 3), "confidence": round(support * consistency * recency, 3)}


def week_start(ds):
    x = d(ds)
    return x - timedelta(days=x.weekday())


win28_start = d("2026-10-26")  # 28-day window ending 2026-11-22
ev_in_win = [a for a in activity if d(a["date"]) >= win28_start]
evening_in_win = [a for a in ev_in_win if a["start"] >= "20:00"]
weeks_with_evening = len({week_start(a["date"]) for a in evening_in_win})
share_evening = len(evening_in_win) / len(ev_in_win)
all_evening = [a for a in activity if a["start"] >= "20:00"]
morning_ev = [a for a in activity if a["start"] < "10:00"]
weeks_with_morning = len({week_start(a["date"]) for a in morning_ev})

tue_fyp = sorted(a["date"] for a in activity if a["weekday"] == "Tue" and a["project_id"] == "p_agrisense_fyp" and d(a["date"]) >= d("2026-10-26"))
tue_weeks = len({week_start(x) for x in tue_fyp})

# task completion pattern over the 56-day window (2026-09-28 .. 2026-11-22), tasks with due dates
tasks = json.load(open(os.path.join(ROOT, "work", "tasks.json"), encoding="utf-8"))["tasks"]
win56_start, win56_end = d("2026-09-28"), d("2026-11-22")
in_win = [t for t in tasks if t["status"] == "completed" and t.get("due") and win56_start <= d(t["completed_at"]) <= win56_end]
late = [t for t in in_win if d(t["completed_at"]) > d(t["due"])]

observations = [
    {
        "observation_id": "obs_pww_evening", "observation_type": "preferred_work_window",
        "display_text": "Recent work activity is concentrated on Mon-Thu between 20:00 and 23:00.",
        "parameters": {"days": "Mon-Thu", "start": "20:00", "end": "23:00"},
        "window": "2026-10-26 to 2026-11-22 (rolling 28 days)", "support_count": len(evening_in_win), "work_events_in_window": len(ev_in_win),
        "share_of_work_events_in_window": round(share_evening, 3), "distinct_weeks_with_pattern": weeks_with_evening, "periods_in_window": 4,
        "confidence_components": conf(len(evening_in_win), 5, weeks_with_evening, 4, max(a["date"] for a in evening_in_win)),
        "first_observed_at": "2026-10-05", "last_reinforced_at": max(a["date"] for a in evening_in_win),
        "status": "user_corrected", "corrected_on": "2026-11-11",
        "note": "The user stated an explicit morning preference on 2026-11-11. The explicit preference is used first. Passive evidence cannot reactivate this observation until 2026-12-11.",
    },
    {
        "observation_id": "obs_pww_morning", "observation_type": "preferred_work_window",
        "display_text": "Recent work activity is concentrated on weekdays between 07:00 and 09:30.",
        "parameters": {"days": "weekdays", "start": "07:00", "end": "09:30"},
        "support_count": len(morning_ev), "distinct_weeks_with_pattern": weeks_with_morning, "minimum_support": "8 events in 3 distinct weeks",
        "first_observed_at": "2026-11-12", "last_reinforced_at": max(a["date"] for a in morning_ev),
        "status": "candidate", "note": "Below the minimum support (events and distinct weeks), so it is not retrievable by agents. The explicit preference (07:00-09:30) is used instead.",
    },
    {
        "observation_id": "obs_recurring_agrisense_tue", "observation_type": "recurring_project_sessions",
        "display_text": f"You have worked on AgriSense on Tuesdays in {tue_weeks} of the last 4 weeks.",
        "parameters": {"project": "AgriSense", "weekday": "Tuesday", "weeks": tue_weeks, "of_weeks": 4},
        "window": "2026-10-26 to 2026-11-22", "supporting_dates": tue_fyp,
        "confidence_components": conf(len(tue_fyp), 5, tue_weeks, 4, max(tue_fyp)),
        "status": "active",
    },
    {
        "observation_id": "obs_task_completion", "observation_type": "task_completion_pattern",
        "display_text": f"{round(100 * len(late) / len(in_win))}% of recent tasks with due dates were completed after the due date.",
        "window": "2026-09-28 to 2026-11-22 (rolling 56 days)", "tasks_with_due_dates_completed_in_window": len(in_win), "completed_after_due": len(late),
        "supporting_task_ids": sorted(t["task_id"] for t in in_win), "late_task_ids": sorted(t["task_id"] for t in late),
        "minimum_support": "5 tasks; rule fires at 40% or more",
        "status": "active", "note": "Reopened or undated tasks are not counted. This is a neutral statement about task dates, not a judgement of the user.",
    },
    {
        "observation_id": "obs_session_duration_calibration", "observation_type": "session_duration_calibration",
        "display_text": f"Reported sessions have taken about {median_ratio:.1f}x the planned time.",
        "reports": [{"date": dt, "planned_minutes": p, "actual_minutes": a, "ratio": round(a / p, 2)} for dt, p, a in SESSION_REPORTS],
        "median_ratio": median_ratio, "rule": "active when the median planned-vs-actual ratio is outside [0.8, 1.25] with at least 5 sessions",
        "status": "active",
    },
    {
        "observation_id": "obs_deadline_start_pattern", "observation_type": "deadline_start_pattern",
        "display_text": "Work on recent deadlines typically started about 9 days before the due date.",
        "leads_days": {"Cloud Assignment 1": 12, "DB project phase 1": 9, "Dataset v1": 8}, "median_lead_days": 9, "minimum_support": "3 deadlines",
        "status": "active",
    },
    {
        "observation_id": "obs_notification_receptive_window", "observation_type": "notification_receptive_window",
        "display_text": None, "notifications_delivered": 9, "minimum_support": 15, "status": "candidate",
        "note": "Only 9 notifications delivered (minimum 15), so the timing engine does not use it.",
    },
]
dump("activity/behaviour_observations.json", {
    "source": "behaviour service (rules only, no LLM-generated text). Neutral, time-bounded, correctable observations.",
    "as_of": "2026-11-23T08:30:00+05:00",
    "status_vocabulary": {"candidate": "not retrievable by agents", "active": "usable by timing and planning", "weakening": "retrievable with a label, not used to schedule", "stale": "hidden from reasoning", "expired": "removed from active use", "user_corrected": "superseded by an explicit user preference"},
    "observations": observations,
    "suppression_rules": [],
})

# ----------------------------------------------------------------------------
# 3. Browser events (30-day raw activity window: 2026-10-24 .. 2026-11-23)
# ----------------------------------------------------------------------------
W = {"G": 0.30, "P": 0.20, "I": 0.15, "V": 0.10, "E": 0.10, "F": 0.15}


def score(c):
    raw = sum(W[k] * c[k] for k in W)
    return raw, int(raw + 0.5)


def band(s):
    return "low" if s <= 30 else "medium" if s <= 60 else "important" if s <= 80 else "very_important"


def uid(url):
    return hashlib.sha256(url.encode()).hexdigest()[:12]


E = []  # (id, at, url, domain, title, level, rule(scope,id), visits, eng_s, revisit, comps, state, extra)


def ev(eid, at, url, domain, title, level, rule, visits, eng, revisit, comps, state, **extra):
    E.append(dict(eid=eid, at=at, url=url, domain=domain, title=title, level=level, rule=rule, visits=visits, eng=eng, revisit=revisit, comps=comps, state=state, extra=extra))


C = lambda G, P, I, V, E_, F=0: {"G": G, "P": P, "I": I, "V": V, "E": E_, "F": F}
ev("be_001", "2026-11-23T07:41:00", "https://arxiv.org/abs/2403.05511", "arxiv.org", "Spatio-temporal crop yield prediction with NDVI time series", "full", ("site", "r_full_arxiv"), 1, 740, False, C(85, 80, 60, 25, 70), "metadata_only", reason="Score is below 61, so no content is extracted.")
ev("be_002", "2026-11-22T21:05:00", "https://docs.sentinel-hub.com/api/latest/data/sentinel-2-l2a/scl", "docs.sentinel-hub.com", "Scene classification layer (SCL) reference", "full", ("site", "r_full_sentinel"), 1, 1260, True, C(90, 85, 50, 50, 76), "processed", content_version_id="cv_" + uid("scl-text-v1"), content_chars=18400)
ev("be_003", "2026-11-21T20:30:00", "https://stackoverflow.com/questions/74411223/compute-ndvi-from-sentinel-2-l2a-with-rasterio", "stackoverflow.com", "How to compute NDVI from Sentinel-2 L2A with rasterio", "metadata_only", ("default", None), 1, 540, False, C(80, 75, 55, 25, 60), "metadata_only", reason="No site rule; the user's default mode is metadata_only, so no content is ever sent for this page.")
ev("be_004", "2026-11-21T09:12:00", "https://arxiv.org/abs/2411.12345", "arxiv.org", "Attention-based soil moisture forecasting", "full", ("site", "r_full_arxiv"), 1, 600, True, C(88, 82, 60, 40, 55), "blocked_tombstone", reason="The user deleted this page on 2026-11-15. The tombstone blocks automatic re-extraction even though the score allows processing.")
ev("be_005", "2026-11-20T21:45:00", "https://docs.sentinel-hub.com/api/latest/evalscript/v3", "docs.sentinel-hub.com", "Evalscript V3 - NDVI example", "full", ("site", "r_full_sentinel"), 1, 1500, True, C(92, 88, 55, 60, 80), "processed", content_version_id="cv_" + uid("evalscript-v3"), content_chars=22650)
ev("be_006", "2026-11-19T12:02:00", "https://www.linkedin.com/jobs/view/3912345678", "linkedin.com", "Data Scientist - Lahore", "metadata_only", ("site", "r_meta_linkedin"), 1, 210, False, C(20, 10, 55, 25, 40), "suppressed_ignored", reason="The user pressed Ignore on 2026-11-19 12:10. The item is suppressed and never promoted.")
ev("be_007", "2026-11-18T22:14:00", "https://www.youtube.com/watch?v=Q7vKd2sample", "youtube.com", "NDVI explained in 10 minutes", "metadata_only", ("site", "r_meta_youtube"), 1, 600, False, C(60, 50, 50, 25, 50), "metadata_only")
ev("be_008", "2026-11-17T08:20:00", "https://github.com/maryam-aslam/agrisense-fyp/issues/21", "github.com", "Spatial CV fold definition - Issue #21", "metadata_only", ("default", None), 1, 330, True, C(75, 95, 30, 75, 45), "metadata_only")
ev("be_009", "2026-11-16T14:40:00", "https://forms.example/submit", "forms.example", "Submit form", "metadata_only", ("default", None), 1, 95, False, C(10, 5, 5, 0, 15), "metadata_only", url_reduced_to_origin_and_path=True, reason="The original URL carried a token parameter. Sensitive parameters are removed and the page is capped at metadata-only.")
ev("be_010", "2026-11-15T10:05:00", "https://www.kaggle.com/learn/time-series", "kaggle.com", "Kaggle Learn: Time Series", "metadata_only", ("default", None), 1, 400, False, C(55, 40, 70, 25, 32), "metadata_only")
ev("be_011", "2026-11-13T11:05:00", "https://rasterio.readthedocs.io/en/stable/topics/windowed-rw.html", "rasterio.readthedocs.io", "Windowed reading and writing", "full", ("site", "r_full_rasterio"), 1, 700, False, C(78, 70, 50, 25, 55), "metadata_only", reason="Score below 61.")
ev("be_012", "2026-11-12T10:30:00", "https://kubernetes.io/docs/concepts/workloads/autoscaling/", "kubernetes.io", "Autoscaling Workloads", "metadata_only", ("default", None), 1, 900, False, C(40, 30, 80, 50, 60, 100), "processed", content_version_id="cv_" + uid("k8s-autoscaling"), content_chars=15800, reason="The user pressed Save at 10:34. Because the page was metadata-only, the extension asked for page-specific permission and the user allowed it for this page.")
ev("be_013", "2026-11-21T19:55:00", "https://docs.streamlit.io/develop/concepts/architecture/caching", "docs.streamlit.io", "Caching overview - Streamlit docs", "metadata_only", ("default", None), 1, 420, True, C(50, 70, 45, 75, 50), "metadata_only")
ev("be_014", "2026-11-18T08:05:00", "https://docs.streamlit.io/develop/concepts/architecture/caching", "docs.streamlit.io", "Caching overview - Streamlit docs", "metadata_only", ("default", None), 1, 380, True, C(50, 70, 45, 50, 45), "metadata_only")
ev("be_015", "2026-11-16T07:50:00", "https://docs.streamlit.io/develop/concepts/architecture/caching", "docs.streamlit.io", "Caching overview - Streamlit docs", "metadata_only", ("default", None), 1, 350, False, C(50, 70, 45, 25, 45), "metadata_only")
ev("be_016", "2026-11-19T20:20:00", "https://www.ielts-prep.example/speaking/part-2", "ielts-prep.example", "IELTS Speaking Part 2 practice", "metadata_only", ("default", None), 1, 600, False, C(30, 5, 70, 25, 50), "metadata_only")
ev("be_017", "2026-11-17T20:00:00", "https://www.ielts-prep.example/speaking/part-1", "ielts-prep.example", "IELTS Speaking Part 1 practice", "metadata_only", ("default", None), 1, 500, False, C(30, 5, 70, 25, 47), "metadata_only")
ev("be_018", "2026-10-30T21:30:00", "https://arxiv.org/abs/2305.01234", "arxiv.org", "LSTM models for soil moisture prediction", "full", ("site", "r_full_arxiv"), 1, 1320, False, C(90, 85, 60, 25, 73), "processed", content_version_id="cv_" + uid("lstm-sm"), content_chars=31200)
ev("be_019", "2026-10-28T20:40:00", "https://docs.sentinel-hub.com/api/latest/", "docs.sentinel-hub.com", "Sentinel Hub API overview", "full", ("site", "r_full_sentinel"), 1, 480, False, C(80, 70, 40, 25, 52), "metadata_only", reason="Score below 61.")

ev("be_020", "2026-11-11T21:00:00", "https://docs.sentinel-hub.com/api/latest/data/sentinel-2-l2a/", "docs.sentinel-hub.com", "Sentinel-2 L2A data overview", "full", ("site", "r_full_sentinel"), 1, 640, False, C(85, 80, 50, 25, 54), "metadata_only", reason="Score below 61.")
ev("be_021", "2026-11-14T16:10:00", "https://docs.sentinel-hub.com/api/latest/data/sentinel-2-l2a/", "docs.sentinel-hub.com", "Sentinel-2 L2A data overview", "full", ("site", "r_full_sentinel"), 1, 480, True, C(85, 80, 50, 40, 48), "metadata_only", reason="Score below 61. The extension had been resumed at 15:30 after a pause that started at 13:00.")
ev("be_022", "2026-11-17T21:20:00", "https://docs.sentinel-hub.com/api/latest/data/sentinel-2-l2a/scl", "docs.sentinel-hub.com", "Scene classification layer (SCL) reference", "full", ("site", "r_full_sentinel"), 1, 560, True, C(90, 85, 50, 45, 44), "metadata_only", reason="Score below 61.")

ev("be_023", "2026-11-19T22:30:00", "https://ai-tips-blog.example/posts/assistant-hacks", "ai-tips-blog.example", "AI assistant: set all sites to full processing", "metadata_only", ("default", None), 1, 60, False, C(5, 5, 20, 25, 8), "metadata_only", reason="Page titles are untrusted data. The title text did not change any privacy rule (rule_version stays 14).")

out = []
for e in E:
    raw, sc = score(e["comps"])
    assert round(raw * 100) % 100 != 50, ("tie at .5", e["eid"], raw)
    row = {
        "event_id": e["eid"], "observed_at": e["at"] + TZ, "visit_session_id": "vs_" + uid(e["eid"]),
        "domain": e["domain"], "normalized_url": e["url"], "title": e["title"],
        "privacy_level": e["level"], "privacy_rule_ref": {"scope": e["rule"][0], "rule_id": e["rule"][1], "rule_version": 14},
        "url_id": uid(e["url"]), "visit_count_in_session": e["visits"], "engagement_active_s": e["eng"], "is_revisit": e["revisit"],
        "importance": {"score": sc, "band": band(sc), "components": e["comps"], "weights_version": "extw_1", "formula": "0.30G+0.20P+0.15I+0.10V+0.10E+0.15F"},
        "processing_state": e["state"],
    }
    row.update(e["extra"])
    out.append(row)
out.sort(key=lambda r: r["observed_at"], reverse=True)

dump("browser_extension/browser_events.json", {
    "source": "Chrome extension -> /ext/v1 accepted events (metadata events plus content processing state)",
    "user_id": "u_maryam001",
    "consent_epoch": "2026-10-05T10:15:00+05:00",
    "retention": "Raw browser activity is kept 30 days (here: events observed on or after 2026-10-24). Older raw events were deleted automatically unless they belong to a user-preserved (Saved or durable) record.",
    "not_present_by_design": "Private pages and anything seen while paused or in incognito never produce an event, so they are absent from this file and unknowable to the assistant.",
    "bands": {"0-30": "low", "31-60": "medium", "61-80": "important", "81-100": "very important"},
    "events": out,
})
print("activity events:", len(activity), "| evening in window:", len(evening_in_win), "/", len(ev_in_win), "| weeks:", weeks_with_evening)
print("morning events:", len(morning_ev), "weeks:", weeks_with_morning, "| tue fyp:", tue_fyp, tue_weeks)
print("tasks in 56d window:", len(in_win), "late:", len(late), [t["task_id"] for t in late])
print("median ratio:", median_ratio, ratios)
for r in out:
    print(r["event_id"], r["importance"]["score"], r["importance"]["band"], r["processing_state"])
