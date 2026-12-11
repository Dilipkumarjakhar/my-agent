"""Invoice Error Triage Agent.

A finance team member or developer pastes an invoice error message or issue description.
The agent sorts every detail, identifies the issue type, root cause, and recommended next
action, checks its own work, fixes it, and lists questions about missing information.

It works the moment you run it. With no AI key it runs in DEMO MODE using simple rules.
Add your own AI key (see README) and it switches to a real model.
It does not connect to any external ERP, billing database, Jira, or email system.
"""
import os
from html import escape

import pandas as pd
import streamlit as st

from agent import run, to_markdown
from demo import SECTIONS
from prompts import SYSTEM_PROMPT

st.set_page_config(page_title="Invoice Error Triage Agent", page_icon="🧾", layout="wide")


def setting(name: str, default: str = "") -> str:
    """Read a setting from Streamlit secrets first, then from the environment."""
    try:
        value = st.secrets.get(name, "")
    except Exception:  # no secrets file: perfectly normal in demo mode
        value = ""
    return str(value or os.getenv(name, default)).strip()


API_KEY = setting("AI_API_KEY")
BASE_URL = setting("AI_BASE_URL", "https://api.openai.com/v1")
MODEL = setting("AI_MODEL", "gpt-4o-mini")

STATUS_COLOUR = {"Green": "#16a34a", "Amber": "#d97706", "Red": "#dc2626"}
SECTION_ICON = {
    "Issue Type": "🚨",
    "Root Cause": "🔍",
    "Business Impact": "💸",
    "Recommended Action": "🛠️",
    "Invoice Details": "🧾",
}

st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; max-width: 1150px;}
      .hero {background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%); color: #fff; padding: 22px 26px;
             border-radius: 16px; margin-bottom: 18px;}
      .hero h1 {font-size: 1.7rem; margin: 0 0 4px 0; color: #fff;}
      .hero p {margin: 0; opacity: .85;}
      .notice {background: #f8fafc; color: #334155; border: 1px solid #cbd5e1; border-radius: 10px;
               padding: 10px 14px; font-size: .9rem; margin-bottom: 14px;}
      .card {background: #ffffff; color: #0f172a; border: 1px solid #e5e7eb; border-radius: 14px; padding: 14px 16px; margin-bottom: 12px;
             box-shadow: 0 1px 2px rgba(0,0,0,.04);}
      .card h4 {margin: 0 0 8px 0; font-size: 1.02rem;}
      .item {padding: 6px 0; border-top: 1px dashed #eef0f3; font-size: .95rem;}
      .item:first-of-type {border-top: none;}
      .tag {display: inline-block; font-size: .75rem; padding: 1px 8px; border-radius: 999px; background: #eef2ff; color: #3730a3;
            margin-left: 6px;}
      .status {display: inline-block; color: #fff; font-weight: 700; padding: 6px 14px; border-radius: 999px; font-size: 1rem;}
      .step {color: #0f172a; padding: 8px 12px; border-left: 4px solid #16a34a; background: #f8fafc; margin-bottom: 8px; border-radius: 6px;}
      .step.bad {border-left-color: #d97706;}
      .footer {color: #6b7280; font-size: .8rem; margin-top: 28px;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="hero"><h1>🧾 Invoice Error Triage Agent</h1>'
    "<p>Paste an invoice error message or issue description to get the issue type, root cause, "
    "and recommended next action—checked for accuracy before you act.</p></div>",
    unsafe_allow_html=True,
)

if API_KEY:
    st.success(f"Using a real AI model ({MODEL}).")
else:
    st.info("Demo mode: no AI key added yet, so the agent uses simple rules. Add your key to use a real model (see the README).")

st.markdown(
    '<div class="notice"><b>Made-up sample data only:</b> This agent is not connected to your ERP, '
    'billing database, Jira, or email. It uses made-up sample data and analyzes only what you paste here.</div>',
    unsafe_allow_html=True,
)

SAMPLES = {"Tax & PO mismatch error (sample_updates.txt)": "sample_updates.txt"}


def read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


if "updates" not in st.session_state:
    st.session_state.updates = ""

left, right = st.columns([1, 1.35], gap="large")

with left:
    pick = st.selectbox("Choose a made-up sample error", list(SAMPLES))
    c1, c2 = st.columns(2)
    if c1.button("Load sample error", use_container_width=True):
        st.session_state.updates = read(SAMPLES[pick])
    up = c2.file_uploader("or upload a .txt or .log file", type=["txt", "md", "csv", "log"], label_visibility="collapsed")
    if up is not None and st.session_state.get("_uploaded") != up.name:
        st.session_state.updates = up.read().decode("utf-8", errors="ignore")
        st.session_state._uploaded = up.name
    updates = st.text_area(
        "Invoice error message or issue description",
        key="updates",
        height=330,
        placeholder="Paste the invoice error log, API/ERP message, or description of the issue, one detail per line...",
    )
    go = st.button("Diagnose invoice error", type="primary", use_container_width=True)

with right:
    if go:
        if not updates.strip():
            st.warning("Paste an invoice error message first, or press 'Load sample error'.")
        else:
            with st.spinner("The agent is sorting the error details, diagnosing the cause, and checking its own work..."):
                try:
                    result, steps = run(updates, SYSTEM_PROMPT, API_KEY, BASE_URL, MODEL)
                except Exception as err:  # a wrong key, no credit, no network: say it in plain words
                    st.error(f"The AI model could not answer. Check your key and model name, then try again. Details: {err}")
                    st.stop()
            st.session_state.result, st.session_state.steps = result, steps

    result = st.session_state.get("result")
    steps = st.session_state.get("steps", [])
    if not result:
        st.markdown(
            '<div class="card"><h4>How it works</h4>'
            '<div class="item">1. Paste an invoice error message or issue description, or press <b>Load sample error</b>.</div>'
            '<div class="item">2. Press <b>Diagnose invoice error</b>.</div>'
            '<div class="item">3. The agent sorts every detail, identifies the issue type, root cause, and next actions, checks its own work, fixes it, and lists missing information.</div></div>',
            unsafe_allow_html=True,
        )
    else:
        items = result.get("items", [])
        count = lambda s: len([i for i in items if i.get("section") == s])
        colour = STATUS_COLOUR.get(result.get("status", ""), "#6b7280")
        st.markdown(
            f'<span class="status" style="background:{colour}">Severity: {escape(str(result.get("status", "Not enough information")))}</span>'
            f'&nbsp;&nbsp;<span style="color:#475569">{escape(str(result.get("status_reason", "")))}</span>',
            unsafe_allow_html=True,
        )
        st.write("")

        issue_type = result.get("issue_type") or "Not enough information"
        root_cause = result.get("root_cause") or "Not enough information"
        st.markdown(
            f'<div class="card" style="border-left:6px solid {colour}">'
            f'<h4>Issue type &amp; root cause</h4>'
            f'<div class="item"><b>Issue type:</b> {escape(str(issue_type))}</div>'
            f'<div class="item"><b>Root cause:</b> {escape(str(root_cause))}</div>'
            + (f'<div class="item">{escape(str(result["headline"]))}</div>' if result.get("headline") else "")
            + "</div>",
            unsafe_allow_html=True,
        )
        st.markdown(f"**Summary.** {result.get('summary', 'Not enough information.')}")

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Issue details", count("Issue Type"))
        k2.metric("Root causes", count("Root Cause"))
        k3.metric("Next actions", len(result.get("actions", [])))
        k4.metric("Missing info", len(result.get("questions", [])))

        tab_report, tab_register, tab_actions, tab_email, tab_questions, tab_steps = st.tabs(
            ["Diagnosis", "Impact & details", "Next actions", "Escalation note", "Missing info", "Agent steps"]
        )
        with tab_report:
            for s in SECTIONS:
                rows = [i for i in items if i.get("section") == s]
                body = "".join(
                    f'<div class="item">{escape(str(i.get("text", "")))}'
                    + (f'<span class="tag">👤 {escape(str(i["owner"]))}</span>' if i.get("owner") else "")
                    + (f'<span class="tag">📅 {escape(str(i["due"]))}</span>' if i.get("due") else "")
                    + "</div>"
                    for i in rows
                ) or '<div class="item">Nothing reported.</div>'
                st.markdown(f'<div class="card"><h4>{SECTION_ICON[s]} {s}</h4>{body}</div>', unsafe_allow_html=True)
        with tab_register:
            reg = [i for i in items if i.get("section") in ("Issue Type", "Root Cause", "Business Impact")]
            if reg:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Category": i["section"],
                                "Impact": i.get("impact") or "Not known",
                                "Owner": i.get("owner") or "Not known",
                                "Due": i.get("due") or "Not known",
                                "Detail": i.get("text", ""),
                            }
                            for i in reg
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.write("No critical error or impact details reported.")
        with tab_actions:
            st.markdown("**Recommended next actions**")
            for n, a in enumerate(result.get("actions", []) or [], 1):
                st.markdown(
                    f'<div class="step"><b>{n}. {escape(str(a.get("action", "")))}</b><br><span style="color:#475569">Owner: {escape(str(a.get("owner") or "Not known"))}'
                    f'  ·  Why: {escape(str(a.get("why", "")))}</span></div>',
                    unsafe_allow_html=True,
                )
            if not result.get("actions"):
                st.write("Not enough information to recommend an action.")
            st.markdown("**Decisions needed**")
            for dcs in result.get("decisions", []) or ["None stated in the input."]:
                st.markdown(f"- {dcs}")
        with tab_email:
            st.text_area("Ready to copy and send manually (no email system connected)", result.get("email", "") or "Not enough information.", height=240)
        with tab_questions:
            for q in result.get("questions", []) or ["No information is missing."]:
                st.markdown(f"- {q}")
        with tab_steps:
            for n, s in enumerate(steps, 1):
                st.markdown(
                    f'<div class="step {"" if s["ok"] else "bad"}"><b>{n}. {escape(str(s["name"]))}</b> {"✓" if s["ok"] else "!"}<br>'
                    f'<span style="color:#475569">{escape(str(s["detail"]))}</span></div>',
                    unsafe_allow_html=True,
                )

        st.download_button("Download triage report", to_markdown(result), file_name="invoice-error-report.md", use_container_width=True)
        st.caption("Review before acting. The agent uses only what you pasted and does not connect to any live ERP, database, Jira, or email.")

st.markdown('<div class="footer">Built at Zero to Live AI Agent on Cloud, Future Proof India.</div>', unsafe_allow_html=True)
