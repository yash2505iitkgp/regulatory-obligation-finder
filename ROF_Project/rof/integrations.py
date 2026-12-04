"""FR-28 (could): mocked task pushes. Writes the payload that would be sent; nothing leaves the machine."""
from __future__ import annotations
from .util import write_json

def build_payloads(res, target):
    tasks = [r for r in res["rows"] if r["occurrences"]]
    out = []
    for r in tasks:
        for o in r["occurrences"]:
            base = {"title": f"{r['name']} ({r['scope_name']})", "due": o["date"], "owner": r["owner"], "owner_role": r["owner_role"], "status": r["status"], "citation": r["citation"], "verify": r["verify_tags"], "disclaimer": res["disclaimer"]}
            out.append({"jira": {"fields": {"project": {"key": "COMP"}, "summary": base["title"], "duedate": base["due"], "description": base["citation"], "labels": ["regulatory", r["category"]]}},
                        "servicenow": {"short_description": base["title"], "due_date": base["due"], "assignment_group": base["owner_role"], "description": base["citation"]},
                        "outlook": {"subject": base["title"], "start": base["due"], "isAllDay": True, "body": base["citation"]},
                        "teams": {"type": "message", "text": f"{base['title']} due {base['due']} - owner {base['owner']}"}}[target])
    return out

def push_mock(res, target, run_dir):
    payloads = build_payloads(res, target)
    write_json(f"{run_dir}/outbox/{target}_mock.json", {"mocked": True, "target": target, "count": len(payloads), "payloads": payloads})
    return len(payloads)
