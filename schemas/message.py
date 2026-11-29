from datetime import datetime
from typing import Annotated
from pydantic import BaseModel, StringConstraints


class MessageCreate(BaseModel):
    recipient_id: int
    # Trimmed first, so a message of only spaces or new lines is refused.
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    cat_id: int | None = None


class MessageRead(BaseModel):
    id: int
    sender_id: int
    recipient_id: int
    cat_id: int | None = None
    # Name of the cat the message is about (None if there is none or it was deleted).
    cat_name: str | None = None
    content: str
    created_at: datetime
