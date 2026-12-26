"""Check panel membership and plan read-only requests. No disk or network access."""
from hashlib import sha256
import re


def checked_ids(group):
    """Validate a group's full ordered IDs, including any supplied count and checksum."""
    ids = group["ids"]
    if not isinstance(ids, list) or not ids or any(
            not isinstance(uid, str) or not re.fullmatch("[0-9a-f]{32}", uid) for uid in ids):
        raise ValueError("Expected full ordered UUIDs.")
    if len(set(ids)) != len(ids) or group.get("count", len(ids)) != len(ids):
        raise ValueError("Duplicate UUID or unexpected group size.")
    digest = sha256("\n".join(ids).encode()).hexdigest()
    if group.get("ordered_ids_sha256", digest) != digest:
        raise ValueError("Ordered UUID checksum mismatch.")
    return ids.copy()


class Evidence:
    """Hold accessible field values for one revision in memory only."""

    def __init__(self, revision):
        if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Missing or invalid revision.")
        self.revision = revision
        self.rows = {}

    def missing(self, ids, fields):
        """Combine checked groups in order. Return only uncovered get_panel requests."""
        unique = list(dict.fromkeys(ids))
        if not unique:
            return []
        checked_ids({"ids": unique})
        needed = sorted(set(fields) - {"uuid"})
        gaps = {}
        for uid in unique:
            row = self.rows.get(uid, {})
            keys = tuple(field for field in needed if field not in row)
            if keys:
                gaps.setdefault(keys, []).append(uid)
        return [dict(revision=self.revision, ids=batch[i:i + 25], fields=list(keys))
                for keys, batch in gaps.items() for i in range(0, len(batch), 25)]

    def remember(self, request, result):
        """Validate a whole get_panel response before merging any of its values."""
        if request.get("revision") != self.revision or result.get("revision") != self.revision:
            raise ValueError("Dataset revision mismatch.")
        ids = checked_ids(request)
        profiles = result["profiles"]
        if result.get("ids") != ids or [p.get("uuid") for p in profiles] != ids:
            raise ValueError("Panel membership or order changed.")
        pending = {}
        for uid, profile in zip(ids, profiles):
            previous = self.rows.get(uid, {})
            if not set(request["fields"]).issubset(profile):
                raise ValueError("Incomplete profile.")
            if any(previous[k] != profile[k] for k in previous.keys() & profile.keys()):
                raise ValueError("Conflicting field values.")
            pending[uid] = {**previous, **profile}
        self.rows.update(pending)
