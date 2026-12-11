from datetime import datetime
from apps.core.constants.id_prefixes import ROLE_PREFIX_MAP
import uuid

def generate_user_ids(user_id: uuid.UUID, role: int) -> str:
    prefix = ROLE_PREFIX_MAP.get(role)

    if not prefix:
        raise ValueError("Invalid user role")

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{timestamp}-{str(user_id).replace('-', '')[:12]}"
