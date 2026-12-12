from apps.core.constants.id_prefixes import ROLE_PREFIX_MAP
import uuid

def generate_user_ids(user_id: uuid.UUID, role: int) -> str:
    prefix = ROLE_PREFIX_MAP.get(role)

    if not prefix:
        raise ValueError("Invalid user role")

    unique_part = str(user_id).replace("-", "")[:8].upper()
    return f"{prefix}-{unique_part}"


def shorten_public_id(public_id: str) -> str:
    if not public_id:
        return ""

    public_id = str(public_id).strip()
    parts = public_id.split("-", 1)
    if len(parts) != 2:
        return public_id

    prefix, remainder = parts
    if len(remainder) > 8:
        remainder = remainder.replace("-", "")
        if len(remainder) >= 8:
            remainder = remainder[-8:]

    remainder = remainder[:8].upper()
    return f"{prefix.upper()}-{remainder}"
