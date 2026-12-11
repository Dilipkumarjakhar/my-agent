"""The agent: plan/sort, check its own work, fix it, and ask about what is missing.

Steps (shown on the screen):
  1. Read the invoice error details and sort every line into a section, with owner and due date
     (AI model, or simple rules in demo mode).
  2. Check the draft against three checks:
       a) every line is in one of the five sections,
       b) no number, invoice/PO/ticket ID, error code, owner or date appears that is not in the input,
       c) when owners are missing for issues, root causes or business impact, it asks about them.
  3. If a check fails, send the problem back to the model and fix the draft (once).
  4. Return the diagnosis (issue type, root cause, recommended next actions), questions and steps.
"""
from __future__ import annotations

import json
import re
import time

from demo import SECTIONS, demo_analyse

FORMAT = """
Answer with ONE JSON object and nothing else, in exactly this shape:
{
  "status": "Green" | "Amber" | "Red",
  "status_reason": "one short sentence on severity and whether billing or payment is blocked",
  "issue_type": "short clear label for the invoice error type from the input, or 'Not enough information'",
  "root_cause": "concise factual root cause from the input, or 'Not enough information'",
  "headline": "one sentence a finance lead or developer reads first: the issue, root cause, and impact",
  "summary": "two short sentences for finance and engineering summarizing the error and next action",
  "items": [
    {"section": "Issue Type" | "Root Cause" | "Business Impact" | "Recommended Action" | "Invoice Details",
     "text": "the detail, cleaned up, keeping names, error codes, invoice IDs, PO numbers, amounts and dates exactly",
     "owner": "a name from the input, or empty",
     "due": "a date, day, or timestamp from the input, or empty",
     "impact": "High" | "Medium" | "Low" | "" (for Issue Type, Root Cause, or Business Impact: effect on payment, sync, or compliance)}
  ],
  "actions": [{"action": "recommended next action to resolve the invoice error", "owner": "a name from the input, or empty", "why": "the root cause or blocker it removes"}],
  "decisions": ["a decision finance or engineering must make, from the input"],
  "email": "an escalation note to finance, engineering, or the vendor, under 120 words, plain and factual, starting 'Hi,' and ending with no signature",
  "questions": ["questions to ask about missing invoice, tax, owner, date, or system information"]
}
Every input detail must appear in exactly one item. At most 3 actions, most important first.
If something is missing from the input, write "Not enough information" instead of guessing.
"""

TOKEN = re.compile(r"\b[A-Z]{2,}-\d+\b|\b\d+(?:\.\d+)?\b")


def _json_from(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("The model did not return the diagnosis in the expected format.")
    data = json.loads(m.group(0))
    for k in ("items", "questions", "actions", "decisions"):
        data.setdefault(k, [])
    for k in ("issue_type", "root_cause"):
        if not (data.get(k) or "").strip():
            data[k] = "Not enough information"
    data.setdefault("headline", "")
    data.setdefault("summary", "")
    data.setdefault("email", "")
    return data


def check(result: dict, notes: str) -> list[str]:
    """The three checks. Returns the problems found (empty list = all good)."""
    problems = []
    low_notes = notes.lower()
    items = result.get("items", [])
    # a) every detail in one of the five sections
    bad = [i for i in items if i.get("section") not in SECTIONS]
    if bad or not items:
        problems.append("Check 1: some details are not in one of the five sections." if items else "Check 1: no details were sorted.")
    # b) nothing invented: numbers, IDs, error codes, owners and dates must be in the input
    invented = []
    for i in items:
        for tok in TOKEN.findall(i.get("text", "")):
            if tok.lower() not in low_notes:
                invented.append(tok)
        for field in ("owner", "due"):
            v = (i.get(field) or "").strip()
            if v and v.lower() not in low_notes:
                invented.append(v)
    for a_ in result.get("actions", []):
        v = (a_.get("owner") or "").strip()
        if v and v.lower() not in low_notes:
            invented.append(v)
    for field in ("issue_type", "root_cause", "headline", "summary", "email"):
        for tok in TOKEN.findall(result.get(field, "") or ""):
            if tok.lower() not in low_notes:
                invented.append(tok)
    if invented:
        problems.append("Check 2: these do not appear in the input: " + ", ".join(sorted(set(invented))[:8]) + ".")
    # c) missing owners for issues, root causes or business impact must lead to questions
    open_items = [
        i for i in items
        if i.get("section") in ("Issue Type", "Root Cause", "Business Impact") and not (i.get("owner") or "").strip()
    ]
    if open_items and not result.get("questions"):
        problems.append("Check 3: some error items or root causes have no owner, but no questions were asked about them.")
    return problems


def _ask_model(client, model: str, system: str, user: str) -> str:
    reply = client.chat.completions.create(
        model=model,
        temperature=0.1,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return reply.choices[0].message.content or ""


def run(notes: str, system_prompt: str, api_key: str = "", base_url: str = "", model: str = "") -> tuple[dict, list[dict]]:
    """Run the agent. Returns (result, steps)."""
    steps: list[dict] = []

    def step(name: str, detail: str, ok: bool = True):
        steps.append({"name": name, "detail": detail, "ok": ok})

    t0 = time.time()
    if not api_key:
        result = demo_analyse(notes)
        step("Read and sorted the issue details", f"{len(result['items'])} detail(s) sorted with simple rules (demo mode).")
    else:
        from openai import OpenAI  # imported here so demo mode needs no key and no network

        client = OpenAI(api_key=api_key, base_url=base_url or None)
        system = system_prompt.strip() + "\n\n" + FORMAT
        result = _json_from(_ask_model(client, model, system, notes))
        step("Read and sorted the issue details", f"{len(result['items'])} detail(s) sorted by the AI model in {time.time() - t0:.1f} s.")

    problems = check(result, notes)
    if not problems:
        step("Checked its own work", "All three checks passed: every detail sorted, nothing invented, missing owners asked about.")
    else:
        step("Checked its own work", " ".join(problems), ok=False)
        if api_key:
            fix_user = (
                notes + "\n\nYour previous answer:\n" + json.dumps(result) +
                "\n\nIt failed these checks:\n- " + "\n- ".join(problems) +
                "\n\nFix only these problems and answer again in the same JSON shape."
            )
            result = _json_from(_ask_model(client, model, system, fix_user))
            again = check(result, notes)
            step("Fixed the problems", "All checks pass now." if not again else "Still open: " + " ".join(again), ok=not again)
        else:
            step("Flagged the problems", "In demo mode the agent shows the problems instead of fixing them.", ok=False)

    q = len(result.get("questions", []))
    step("Listed questions for missing info", f"{q} question(s) about missing information." if q else "No information is missing.")
    return result, steps


def to_markdown(result: dict) -> str:
    """The diagnosis report as plain text, for download or copy."""
    out = [
        f"# Invoice Error Triage Report: {result.get('status', '')}",
        "",
        f"**Issue Type:** {result.get('issue_type', 'Not enough information')}",
        f"**Root Cause:** {result.get('root_cause', 'Not enough information')}",
        "",
        result.get("headline", ""),
        "",
        result.get("summary", ""),
        "",
    ]
    for s in SECTIONS:
        out.append(f"## {s}")
        rows = [i for i in result.get("items", []) if i.get("section") == s]
        if not rows:
            out.append("- Nothing reported.")
        for i in rows:
            extra = ", ".join(x for x in [f"owner: {i['owner']}" if i.get("owner") else "", f"due: {i['due']}" if i.get("due") else ""] if x)
            out.append(f"- {i.get('text', '')}" + (f" ({extra})" if extra else ""))
        out.append("")
    if result.get("actions"):
        out.append("## Recommended next actions")
        out.extend(f"- {x.get('action', '')} (owner: {x.get('owner') or 'not known'})" for x in result["actions"])
        out.append("")
    if result.get("email"):
        out += ["## Escalation note", result["email"], ""]
    if result.get("questions"):
        out.append("## Missing information & questions")
        out.extend(f"- {q}" for q in result["questions"])
    return "\n".join(out)
