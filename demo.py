"""Demo mode: the same agent steps without an AI key, using simple rules.

It sorts each invoice error line into sections, finds owners and dates where it can,
summarizes issue type, root cause, and recommended next actions, and lists questions for
missing information. A real AI model (add your key) does this far better.
"""
import re

SECTIONS = ["Issue Type", "Root Cause", "Business Impact", "Recommended Action", "Invoice Details"]

KEYWORDS = {
    "Recommended Action": [
        "to check", "to fix", "to follow up", "to update", "to verify", "to retry",
        "to cancel", "to resolve", "to manually", "to contact", "to resend", "to issue",
        "to clear", "to re-sync", "retry", "rerun", "escalate", "reassign", "reprocess",
        "should ", "needs to ", "need someone", "action:",
    ],
    "Business Impact": [
        "payment run", "will be delayed", "blocked", "sla", "penalty", "cannot pay",
        "needs this invoice", "customer impact", "vendor payment", "late fee", "on hold",
    ],
    "Root Cause": [
        "missing ", "without a ", "without ", "mismatch", "does not match", "invalid", "expired",
        "rounding", "mapping", "null", "not found", "not loaded", "because", "root cause",
        "caused by", "submitted the same", "twice", "portal timeout", "broke after",
    ],
    "Issue Type": [
        "error:", "error ", "message:", "http ", "400", "401", "403", "404", "409", "422", "500", "502", "503", "504",
        "exception", "failed", "failure", "timeout", "duplicate", "rejected", "unprocessable",
    ],
}

PREFIX = re.compile(r"^\s*(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\s*[:\-]\s*", re.I)
NAME_ACTION = re.compile(
    r"\b([A-Z][a-z]{1,20})\s+(?:to\s+(?:check|fix|follow\s+up|update|verify|retry|investigate|confirm|escalate|cancel|resolve|manually|contact|resend|issue|clear)"
    r"|checked|found|fixed|is|was|reported|investigating|opened|raised|confirmed)\b"
)
NAME_LABEL = re.compile(r"\b(?:owner|assigned\s+to|contact)\s*[:\-]\s*([A-Z][a-z]{1,20})\b", re.I)
NON_NAMES = {
    "Error", "Message", "Invoice", "Finance", "Tax", "Batch", "System", "Vendor",
    "Billing", "Order", "Payment", "Line", "Header", "Status", "No", "Not", "The",
    "This", "That", "Check", "Please", "Team", "Procurement", "Client",
}
DATE = re.compile(
    r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s+\d{4})?"
    r"|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|next week|tomorrow|today)\b",
    re.I,
)


def _clean(line: str) -> str:
    return PREFIX.sub("", re.sub(r"^[\s\-\*•\d\.\)]+(?=[A-Za-z])", "", line)).strip()


def _owner(line: str) -> str:
    for pattern in (NAME_LABEL, NAME_ACTION):
        m = pattern.search(line)
        if m and m.group(1) not in NON_NAMES:
            return m.group(1)
    return ""


def demo_analyse(notes: str) -> dict:
    """Return the same structure the AI model returns (see agent.py)."""
    items = []
    for raw in notes.splitlines():
        line = _clean(raw)
        if not line:
            continue
        low = line.lower()
        section = "Invoice Details"
        if low.startswith(("error:", "error ", "http ", "status ")):
            section = "Issue Type"
        else:
            for name in ("Recommended Action", "Business Impact", "Root Cause", "Issue Type"):
                if any(w in low for w in KEYWORDS[name]):
                    section = name
                    break
        d = DATE.search(line)
        impact = "High" if section == "Business Impact" else "Medium" if section in ("Issue Type", "Root Cause") else ""
        items.append({
            "section": section,
            "text": line,
            "owner": _owner(line),
            "due": d.group(1) if d else "",
            "impact": impact,
        })

    issues = [i for i in items if i["section"] == "Issue Type"]
    causes = [i for i in items if i["section"] == "Root Cause"]
    impacts = [i for i in items if i["section"] == "Business Impact"]
    rec_actions = [i for i in items if i["section"] == "Recommended Action"]

    if impacts or len(issues) >= 2:
        status = "Red"
    elif issues or causes:
        status = "Amber"
    else:
        status = "Green"

    issue_type = issues[0]["text"] if issues else "Not enough information"
    root_cause = causes[0]["text"] if causes else "Not enough information"

    actions = []
    for i in rec_actions[:3]:
        actions.append({
            "action": i["text"],
            "owner": i["owner"],
            "why": root_cause if root_cause != "Not enough information" else "Resolves reported invoice error",
        })
    if not actions:
        for i in (causes + issues)[:3]:
            actions.append({
                "action": "Investigate and resolve: " + i["text"],
                "owner": i["owner"],
                "why": i["section"],
            })

    questions = []
    for i in issues + causes + impacts:
        if not i["owner"]:
            questions.append(f"Who owns follow-up on this item, and by when will it be resolved: \"{i['text']}\"?")
    if not causes:
        questions.append("Not enough information on root cause: what data, rule, or system failure triggered this error?")
    if not rec_actions:
        questions.append("Not enough information on next action: what fix or manual step has been agreed?")
    for i in items:
        low = i["text"].lower()
        if any(w in low for w in ("no response", "waiting on", "waiting for", "pending")):
            questions.append(f"What is the current status or expected ETA for: \"{i['text']}\"?")
    if not items:
        questions.append("Not enough information: no invoice error message or issue description was given.")

    lead = issues[0]["text"] if issues else (causes[0]["text"] if causes else "Not enough information")
    status_reason = (
        "Payment or ERP sync is blocked or at risk."
        if status == "Red"
        else "Invoice error needs investigation or manual fix."
        if status == "Amber"
        else "No blocking invoice failure detected in the input."
    )
    headline = f"{status}: {lead}"
    summary = (
        f"Issue type: {issue_type}. "
        f"Root cause: {root_cause}."
    )
    next_step_line = actions[0]["action"] if actions else "Not enough information."
    email = (
        f"Hi,\n\n"
        f"We are triaging an invoice error ({status} severity).\n"
        f"Issue type: {issue_type}\n"
        f"Root cause: {root_cause}\n"
        f"Recommended next action: {next_step_line}\n\n"
        f"Please confirm any missing details listed in the triage report."
    )

    return {
        "status": status,
        "status_reason": status_reason,
        "issue_type": issue_type,
        "root_cause": root_cause,
        "headline": headline,
        "summary": summary,
        "items": items,
        "actions": actions,
        "decisions": [],
        "email": email,
        "questions": questions[:5],
    }
