"""
PVB Jobs Search (web). Fill in filters, press Search, open job pages to apply yourself.
It does NOT apply to jobs for you.
"""
import os
import re
import time
from urllib.parse import quote_plus

import pandas as pd
import requests
import streamlit as st

from config import SKILLS

FIELDS = [
    "Finance Analyst", "MIS Analyst", "Accounts Payable Analyst",
    "Reconciliation Analyst", "FP&A Analyst", "Intercompany Accounting",
    "Financial Analyst", "Business Analyst", "Accounts Executive",
]
CITIES = ["Bengaluru", "Pune", "Mumbai", "Gurugram", "Hyderabad",
          "Chennai", "Noida", "Kolkata", "Ahmedabad"]
EXP_LIMITS = {"Fresher (0-1 year)": 1, "Up to 3 years": 3, "Up to 5 years": 5}
HEADERS = {"User-Agent": "Mozilla/5.0"}


def fetch(term, city, app_id, app_key, min_salary, full_time):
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


def company_link(url):
    """Follow Adzuna's link and return the company's own page, if it leads there."""
    try:
        r = requests.get(url, allow_redirects=True, timeout=10, headers=HEADERS)
        return "" if "adzuna" in r.url.lower() else r.url
    except requests.RequestException:
        return ""


def has_word(skill, text):
    return re.search(r"\b" + re.escape(skill) + r"\b", text) is not None


def search_links(title, company, city):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return {
        "Naukri": f"https://www.naukri.com/{slug}-jobs-in-{city.lower().replace(' ', '-')}",
        "LinkedIn": "https://www.linkedin.com/jobs/search/?keywords="
                    + quote_plus(title) + "&location=" + quote_plus(city),
        "Indeed": "https://in.indeed.com/jobs?q=" + quote_plus(title) + "&l=" + quote_plus(city),
        "Company careers": "https://www.google.com/search?q="
                           + quote_plus(f"{company} careers {title}"),
    }


st.set_page_config(page_title="PVB Jobs Search", layout="wide")
st.title("PVB Jobs Search")
st.caption("Finds job listings and gives you links to apply. It never applies for you.")

with st.sidebar:
    st.header("Your Adzuna keys")
    app_id = st.text_input("App ID", value=os.environ.get("ADZUNA_APP_ID", ""))
    app_key = st.text_input("App Key", value=os.environ.get("ADZUNA_APP_KEY", ""), type="password")
    st.caption("Get free keys at developer.adzuna.com. Keys are used only for your search and are not saved.")

st.subheader("1. Paste your resume text")
resume = st.text_area("Copy the text from your resume PDF and paste it here.",
                      height=180, key="resume")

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

if st.button("Search jobs", type="primary"):
    if not app_id or not app_key:
        st.error("Enter your Adzuna App ID and App Key in the left sidebar.")
        st.stop()
    terms = fields + ([custom.strip()] if custom.strip() else [])
    if not terms or not cities:
        st.error("Pick at least one job title and one city.")
        st.stop()

    resume_skills = [s for s in SKILLS if has_word(s, resume.lower())] if resume.strip() else []
    if not resume_skills:
        resume_skills = SKILLS

    # 1. Search
    jobs = {}
    total = len(terms) * len(cities)
    bar = st.progress(0, text="Searching...")
    done = 0
    for term in terms:
        for city in cities:
            done += 1
            query = term + (" work from home" if remote else "")
            try:
                for job in fetch(query, city, app_id, app_key, min_salary, full_time):
                    link = job.get("redirect_url")
                    if link and link not in jobs:
                        jobs[link] = job
            except requests.RequestException as e:
                st.warning(f"Could not search {term} in {city}: {e}")
            bar.progress(done / total, text=f"Searching {term} in {city}")
            time.sleep(1)
    bar.empty()

    # 2. Filter and score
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
            "Company site": "",
            "Naukri": "", "LinkedIn": "", "Indeed": "", "Company careers": "",
            "Adzuna link": link,
        })
    rows.sort(key=lambda r: r["Match %"], reverse=True)

    # 3. Company links for the top 25 (keeps it reasonably fast)
    if rows:
        cbar = st.progress(0, text="Finding company sites...")
        top = rows[:25]
        for i, r in enumerate(top, start=1):
            r["Company site"] = company_link(r["Adzuna link"])
            city = r["Location"].split(",")[0].strip() or "India"
            r.update(search_links(r["Title"], r["Company"], city))
            cbar.progress(i / len(top), text=f"Finding company site {i} of {len(top)}")
        cbar.empty()

    st.session_state["rows"] = rows

# Results stay on screen after you click Download (session state keeps them)
rows = st.session_state.get("rows")
if rows is not None:
    if not rows:
        st.info("No jobs matched these filters. Try more cities, more titles, or a higher experience limit.")
    else:
        st.success(f"{len(rows)} jobs match your filters. Use 'Company site' first. "
                   "If it's blank, use the search links.")
        df = pd.DataFrame(rows)
        st.dataframe(
            df.drop(columns=["Adzuna link"]),
            hide_index=True,
            column_config={
                "Company site": st.column_config.LinkColumn("Company site", display_text="Open company page"),
                "Naukri": st.column_config.LinkColumn("Naukri", display_text="Search Naukri"),
                "LinkedIn": st.column_config.LinkColumn("LinkedIn", display_text="Search LinkedIn"),
                "Indeed": st.column_config.LinkColumn("Indeed", display_text="Search Indeed"),
                "Company careers": st.column_config.LinkColumn("Company careers", display_text="Search careers"),
            },
        )
        st.download_button(
            "Download results (CSV)",
            df.to_csv(index=False).encode("utf-8"),
            file_name="jarvis_jobs.csv",
            mime="text/csv",
        )
