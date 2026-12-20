"""
PVB Jobs Search (web).
1. Company career pages: direct Apply links, no key needed.
2. Adzuna search: needs a free Adzuna key.
It does NOT apply to jobs for you.
"""
import os
import re
import time

import pandas as pd
import requests
import streamlit as st

from config import SKILLS, COMPANY_BOARDS

FIELDS = [
    "Finance Analyst", "MIS Analyst", "Accounts Payable Analyst",
    "Reconciliation Analyst", "FP&A Analyst", "Intercompany Accounting",
    "Financial Analyst", "Business Analyst", "Accounts Executive",
]
CITIES = ["Bengaluru", "Pune", "Mumbai", "Gurugram", "Hyderabad",
          "Chennai", "Noida", "Kolkata", "Ahmedabad"]
EXP_LIMITS = {"Fresher (0-1 year)": 1, "Up to 3 years": 3, "Up to 5 years": 5}
FINANCE_WORDS = ["finance", "financial", "accounting", "accounts payable", "reconciliation",
                 "mis ", "fp&a", "intercompany", "audit", "controller", "treasury"]
HEADERS = {"User-Agent": "Mozilla/5.0"}


def has_word(skill, text):
    return re.search(r"\b" + re.escape(skill) + r"\b", text) is not None


def fetch_adzuna(term, city, app_id, app_key, min_salary, full_time):
    params = {
        "app_id": app_id, "app_key": app_key, "what": term, "where": city,
        "results_per_page": 20, "content-type": "application/json",
    }
    if min_salary:
        params["salary_min"] = min_salary
    if full_time:
        params["full_time"] = 1
    resp = requests.get("https://api.adzuna.com/v1/api/jobs/in/search/1",
                        params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("results", [])


def greenhouse_jobs(token):
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
                     headers=HEADERS, timeout=60)
    r.raise_for_status()
    return [{"title": j.get("title", ""),
             "location": j.get("location", {}).get("name", ""),
             "link": j.get("absolute_url", ""),
             "description": re.sub(r"<[^>]+>", " ", j.get("content", "") or "")}
            for j in r.json().get("jobs", [])]


def lever_jobs(token):
    r = requests.get(f"https://api.lever.co/v0/postings/{token}",
                     params={"mode": "json"}, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return [{"title": j.get("text", ""),
             "location": (j.get("categories") or {}).get("location", ""),
             "link": j.get("hostedUrl", ""),
             "description": j.get("descriptionPlain", "") or ""}
            for j in r.json()]


def fetch_company_jobs(kind, token):
    return greenhouse_jobs(token) if kind == "greenhouse" else lever_jobs(token)


st.set_page_config(page_title="PVB Jobs Search", layout="wide")
st.title("PVB Jobs Search")
st.caption("Finds finance job listings and gives you links to apply. It never applies for you.")

with st.sidebar:
    st.header("Your Adzuna keys")
    st.caption("Only needed for section 4.")
    app_id = st.text_input("App ID", value=os.environ.get("ADZUNA_APP_ID", ""))
    app_key = st.text_input("App Key", value=os.environ.get("ADZUNA_APP_KEY", ""), type="password")
    st.caption("Get free keys at developer.adzuna.com. Keys are used only for your search and are not saved.")

st.subheader("1. Paste your resume text")
st.caption("Used only to match skills in section 4.")
resume = st.text_area("Copy the text from your resume PDF and paste it here.",
                      height=150, key="resume")

st.subheader("2. Filters")
col1, col2 = st.columns(2)
with col1:
    fields = st.multiselect("Job titles", FIELDS,
                            default=["Finance Analyst", "MIS Analyst", "Reconciliation Analyst"])
    custom = st.text_input("Another job title (optional)")
    cities = st.multiselect("Cities", CITIES, default=["Bengaluru", "Pune", "Mumbai"])
with col2:
    exp = st.selectbox("Maximum experience the job should ask for", list(EXP_LIMITS), index=1)
    min_salary = st.number_input("Minimum yearly salary in INR (0 = any)", min_value=0,
                                 value=0, step=50000)
    must = st.text_input("Must mention these words (optional, comma separated)",
                         placeholder="e.g. SAP, reconciliation")
    remote = st.checkbox("Include work-from-home jobs")
    full_time = st.checkbox("Full-time only", value=True)

resume_skills = [s for s in SKILLS if has_word(s, resume.lower())] if resume.strip() else []
if not resume_skills:
    resume_skills = SKILLS

# ---------- Section 3: company career pages ----------
st.subheader("3. Company career pages (apply directly)")
st.caption("Checks each company's own job board. Finance-type jobs in your chosen cities are shown with a direct Apply link.")

if st.button("Check company career pages", type="primary"):
    status, found = [], []
    for kind, token in COMPANY_BOARDS:
        try:
            jobs = fetch_company_jobs(kind, token)
        except Exception as e:
            status.append({"Company board": token, "Result": str(e)[:120], "Jobs checked": 0})
            continue
        status.append({"Company board": token, "Result": "OK", "Jobs checked": len(jobs)})
        for j in jobs:
            title, loc = j["title"], j["location"]
            if not any(w in title.lower() for w in FINANCE_WORDS):
                continue
            loc_low = loc.lower()
            if not (any(c.lower() in loc_low for c in cities) or "india" in loc_low):
                continue
            text = f"{title} {j.get('description', '')}".lower()
            matched = [s for s in resume_skills if has_word(s, text)]
            found.append({
                "Match %": round(100 * len(matched) / len(resume_skills)),
                "Company": token,
                "Job title": title,
                "Location": loc,
                "Matched skills": ", ".join(matched),
                "Apply": j["link"],
            })
    found.sort(key=lambda r: r["Match %"], reverse=True)
    st.session_state["company_status"] = status
    st.session_state["company_rows"] = found

if "company_status" in st.session_state:
    with st.expander("Which company boards were checked"):
        st.dataframe(pd.DataFrame(st.session_state["company_status"]), hide_index=True)
    rows = st.session_state.get("company_rows", [])
    if rows:
        shown = rows[:max(10, len(rows))]
        st.success(f"{len(rows)} finance-type jobs found. Sorted by how well they match your resume.")
        st.dataframe(
            pd.DataFrame(shown),
            hide_index=True,
            column_config={"Apply": st.column_config.LinkColumn("Apply", display_text="Apply on company site")},
        )
    else:
        st.info("No matching finance jobs on these company pages right now. You can add more companies in config.py.")

# ---------- Section 4: Adzuna search ----------
st.subheader("4. Adzuna search (needs your free Adzuna key)")
if st.button("Search Adzuna"):
    if not app_id or not app_key:
        st.error("Enter your Adzuna App ID and App Key in the left sidebar.")
        st.stop()
    terms = fields + ([custom.strip()] if custom.strip() else [])
    if not terms or not cities:
        st.error("Pick at least one job title and one city in section 2.")
        st.stop()

    jobs = {}
    total = len(terms) * len(cities)
    bar = st.progress(0, text="Searching...")
    done = 0
    for term in terms:
        for city in cities:
            done += 1
            query = term + (" work from home" if remote else "")
            try:
                for job in fetch_adzuna(query, city, app_id, app_key, min_salary, full_time):
                    link = job.get("redirect_url")
                    if link and link not in jobs:
                        jobs[link] = job
            except requests.RequestException as e:
                st.warning(f"Could not search {term} in {city}: {e}")
            bar.progress(done / total, text=f"Searching {term} in {city}")
            time.sleep(1)
    bar.empty()

    limit = EXP_LIMITS[exp]
    must_words = [w.strip().lower() for w in must.split(",") if w.strip()]
    rows = []
    for link, job in jobs.items():
        text = f"{job.get('title', '')} {job.get('description', '')}".lower()
        years = [int(n) for n in re.findall(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?years?", text)]
        if years and min(years) > limit:
            continue
        if must_words and not all(w in text for w in must_words):
            continue
        matched = [s for s in resume_skills if has_word(s, text)]
        rows.append({
            "Match %": round(100 * len(matched) / len(resume_skills)),
            "Title": job.get("title", ""),
            "Company": job.get("company", {}).get("display_name", ""),
            "Location": job.get("location", {}).get("display_name", ""),
            "Years asked": str(min(years)) + "+" if years else "not stated",
            "Matched skills": ", ".join(matched),
            "Open job": link,
        })
    rows.sort(key=lambda r: r["Match %"], reverse=True)
    st.session_state["adzuna_rows"] = rows

rows = st.session_state.get("adzuna_rows")
if rows is not None:
    if not rows:
        st.info("No Adzuna jobs matched these filters. Try more cities, more titles, or a higher experience limit.")
    else:
        st.success(f"{len(rows)} jobs found. Click 'Open job' to see the listing and its Apply button.")
        df = pd.DataFrame(rows)
        st.dataframe(
            df,
            hide_index=True,
            column_config={"Open job": st.column_config.LinkColumn("Open job", display_text="Open job")},
        )
        st.download_button(
            "Download results (CSV)",
            df.to_csv(index=False).encode("utf-8"),
            file_name="pvb_jobs.csv",
            mime="text/csv",
        )
