from fastapi import APIRouter, HTTPException, status
from sqlmodel import select, or_
from CateMate.models.cat import Cat
from CateMate.models.message import Message
from CateMate.models.owner import Owner, AllowedGender
from CateMate.schemas.message import MessageCreate, MessageRead
from CateMate.utils.auth import CurrentOwner, CurrentOwnerId
from CateMate.db import SessionDep

router = APIRouter(prefix="/messages", tags=["Messages"])


def _to_read(message: Message, cat_name: str | None) -> MessageRead:
    return MessageRead(**message.model_dump(), cat_name=cat_name)


@router.get("/", response_model=list[MessageRead], status_code=status.HTTP_200_OK)
def get_messages(session: SessionDep, owner_id: CurrentOwnerId):
    # Every message the current user is part of, newest first.
    # The cat name comes from an outer join: a message without a cat, or about a
    # cat that was deleted later, still loads with cat_name None.
    rows = session.exec(
        select(Message, Cat.name)
        .outerjoin(Cat, Message.cat_id == Cat.id)
        .where(or_(Message.sender_id == owner_id, Message.recipient_id == owner_id))
        .order_by(Message.created_at.desc())
    ).all()
    return [_to_read(message, cat_name) for message, cat_name in rows]


@router.post("/", response_model=MessageRead, status_code=status.HTTP_201_CREATED)
def send_message(data: MessageCreate, session: SessionDep, sender: CurrentOwner):
    if data.recipient_id == sender.id:
        raise HTTPException(status_code=400, detail="You cannot message yourself")

    recipient = session.get(Owner, data.recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")
    if recipient.deleted_at is not None:
        raise HTTPException(status_code=410, detail="This account was deleted")

    # Respect the recipient's messaging privacy preference.
    if recipient.allow_message_from == AllowedGender.B and sender.gender != recipient.gender:
        raise HTTPException(
            status_code=403,
            detail="This owner only accepts messages from owners of the same gender",
        )

    # A chat page opened before the cat was deleted may still send its id.
    if data.cat_id is not None and not session.get(Cat, data.cat_id):
        raise HTTPException(status_code=404, detail="Cat not found")

    message = Message(
        sender_id=sender.id,
        recipient_id=data.recipient_id,
        cat_id=data.cat_id,
        content=data.content,
    )
    try:
        session.add(message)
        session.commit()
        session.refresh(message)
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to send message")

    cat = session.get(Cat, message.cat_id) if message.cat_id else None
    return _to_read(message, cat.name if cat else None)
