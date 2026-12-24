"""What each agenda session and booth is about (F18): read by the AI once, saved, and then used for every student.

Agendas are written in many ways: "Coffee with alumni" is saved as a Talk without topics, but it is good for networking.
A label says how well an item suits each goal (0, 1 or 2) and which skills it covers. It is stored under a key made from
the text of the item, so the AI only reads an item again after somebody changes it.
"""
import hashlib
import json

from ..models import AIFeature, FairItemLabel
from .fair_rules import basic_label
from .providers import AIUnavailable, call_ai, get_provider

LABEL_VERSION = 1   # raise this after changing the prompt, so everything is read again
ITEMS_PER_REQUEST = 40


def item_key(item):
    content = {**item, "version": LABEL_VERSION, "provider": get_provider().name}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def saved_labels(items):
    """({key: label}, items the AI has not read yet)."""
    keys = {item_key(item): item for item in items}
    labels = {row.content_key: {"goals": row.goals, "skills": row.skills}
              for row in FairItemLabel.objects.filter(content_key__in=keys)}
    return labels, [item for key, item in keys.items() if key not in labels]


def read_new_items(items):
    """Let the AI read the items it has not read yet. Returns False if it is not available right now."""
    _, new = saved_labels(items)
    for start in range(0, len(new), ITEMS_PER_REQUEST):
        batch = new[start:start + ITEMS_PER_REQUEST]
        try:
            labels, _ = call_ai(AIFeature.FAIR_PREP, "label_fair_items", batch)
        except AIUnavailable:
            return False
        # If two students are first at the same moment, the label that was saved first counts for both
        FairItemLabel.objects.bulk_create(
            [FairItemLabel(content_key=item_key(item), kind=item["kind"], title=(item.get("title") or item["roles"])[:200],
                           goals=label["goals"], skills=label["skills"]) for item, label in zip(batch, labels)],
            ignore_conflicts=True)
    return True


def labels_for(items):
    """({key: label}, True if the AI has read every item). Items it has not read get a basic label from their type."""
    labels, new = saved_labels(items)
    return {**labels, **{item_key(item): basic_label(item) for item in new}}, not new
