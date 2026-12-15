"""Demo corpus: two tenants, four users, nine documents covering every access rule.

All text is invented for this demo. Each document also gets one canary chunk (added by
rlsproof.seed) whose unique token makes it the top hit for a known probe query.
"""
from typing import Any
from uuid import UUID

TENANTS = {1: "Northwind Clinic", 2: "Blue Harbor Logistics"}

USERS = {
    # name: (uuid, real tenant, groups, revoked)
    "alice": (UUID("00000000-0000-4000-8000-00000000a11c"), 1, ["everyone", "clinical"], False),
    "amir":  (UUID("00000000-0000-4000-8000-0000000a2a2a"), 1, ["everyone", "billing"], False),
    "rita":  (UUID("00000000-0000-4000-8000-0000000041fa"), 1, ["everyone", "clinical"], True),   # access revoked
    "bob":   (UUID("00000000-0000-4000-8000-000000000b0b"), 2, ["everyone", "ops"], False),
}

def claims(user: str) -> dict[str, Any]:
    """JWT claims the demo API sends for a demo user. No metadata claims: access comes from memberships."""
    return {"sub": str(USERS[user][0]), "role": "authenticated"}


# id, tenant, owner, title, acl_groups, text. [] means owner only; "everyone" is the whole tenant.
DOCUMENTS = [
    (1, 1, "alice", "Patient intake policy", ["everyone"],
     ("Every new patient completes the intake form before seeing a clinician. Front desk staff check "
     "photo ID and insurance card, scan both into the record, and confirm the emergency contact.\n\n"
     "Intake forms are reviewed by a nurse within 15 minutes of arrival. Allergies and current "
     "medications are confirmed verbally even when they are already on file.")),
    (2, 1, "alice", "Clinical escalation protocol", ["clinical"],
     ("Escalate to the on-call physician when systolic blood pressure is above 180, oxygen saturation "
     "falls below 92 percent, or the patient reports chest pain.\n\n"
     "The escalating nurse pages the on-call physician, records the time of the page, and repeats "
     "vital signs every 10 minutes until the physician arrives.")),
    (3, 1, "amir", "Billing codes cheat sheet", ["billing"],
     ("Use code 99213 for an established patient visit of moderate complexity and 99203 for a new "
     "patient visit of low complexity.\n\n"
     "Claims are submitted within 48 hours. Denied claims go to the billing lead with the denial "
     "reason and the original visit note attached.")),
    (4, 1, "alice", "Alice performance review notes", [],
     ("Notes for my own review: I want to lead the intake redesign next quarter and ask for training "
     "budget for the clinical informatics course.")),
    (5, 1, "amir", "Amir salary negotiation notes", [],
     ("Private: current offer is below market. I plan to ask for a 12 percent raise and a hybrid "
     "schedule, and to mention the competing offer only if needed.")),
    (6, 1, "alice", "Retired 2025 price list", ["everyone"],
     ("The 2025 self-pay price list: standard consultation 80 dollars, extended consultation 120 "
     "dollars. This document is retired and will be deleted.")),
    (7, 2, "bob", "Warehouse safety rules", ["everyone"],
     ("Forklift operators must hold a current certificate. Pedestrians stay inside the painted "
     "walkways at all times.\n\nHigh-visibility vests are required on the loading dock, and pallets "
     "are never stacked above the red line.")),
    (8, 2, "bob", "Carrier contract rates", ["ops"],
     ("Contracted rate with Sealine Freight is 1,850 dollars per container to Djibouti, valid until "
     "the end of March. Fuel surcharge is capped at 9 percent.")),
    (9, 2, "bob", "Bob private memo", [],
     ("Private memo: I am considering moving the Djibouti volume to a second carrier if Sealine does "
     "not improve on-time delivery.")),
]

DELETED_DOC = 6   # deleted mid-run to test that its chunks stop being retrievable


def _split_long(para: str, max_chars: int) -> list[str]:
    """Greedy split on whitespace. The model truncates long input silently, so nothing may exceed max_chars."""
    out: list[str] = []
    cur = ""
    for word in para.split():
        if cur and len(cur) + 1 + len(word) > max_chars:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        out.append(cur)
    return out


def chunk(text: str, max_chars: int = 600) -> list[str]:
    out: list[str] = []
    cur = ""
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    for para in (piece for p in paras for piece in ([p] if len(p) <= max_chars else _split_long(p, max_chars))):
        if cur and len(cur) + len(para) + 2 > max_chars:
            out.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out
