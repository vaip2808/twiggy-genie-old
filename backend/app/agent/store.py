"""Chat history, and which preview is waiting for the user's yes."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from google.genai import types
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import clock, db
from app.agent.consent import is_clear_yes
from app.agent.prompt import system_prompt
from app.errors import Conflict
from app.models import Chat, ChatMessage
from app.schemas import ChatIn, ChatMessageOut, ChatOut
from app.services import auth, limits, orders

TURN_SECONDS = 90
HISTORY_TURNS = 10  # user messages sent to the model
CONFIRMED = "Yes, place the order."


@dataclass
class Turn:
    """Everything needed to answer one user message."""

    user_id: uuid.UUID
    token: str
    system: str
    history: list[types.Content]
    confirmation_id: str | None  # shown before this message
    asked_again: bool
    approved: bool  # this message is the user's yes to that preview


def _is_user_message(content: types.Content) -> bool:
    return content.role == "user" and bool(content.parts and content.parts[0].text)


def _load(session: Session, user_id: uuid.UUID) -> list[types.Content]:
    rows = session.scalars(
        select(ChatMessage.content)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id)
    )
    return [types.Content.model_validate(row) for row in rows]


def _recent(history: list[types.Content]) -> list[types.Content]:
    """Cut at a user message, so no tool result loses its call."""
    starts = [i for i, c in enumerate(history) if _is_user_message(c)]
    return history[starts[-HISTORY_TURNS] :] if len(starts) > HISTORY_TURNS else history


def _dump(content: types.Content) -> dict:
    return content.model_dump(mode="json", exclude_none=True)


def begin_turn(token: str, data: ChatIn) -> Turn:
    """Check the user, limits and consent, and save the message."""
    now = clock.get_now()
    with Session(db.get_engine()) as session:
        user = auth.authenticate(session, token, now)
        limits.check_chat(session, user.id, now)

        session.execute(
            insert(Chat)
            .values(user_id=user.id, asked_again=False)
            .on_conflict_do_nothing()
        )
        chat = session.scalar(
            select(Chat).where(Chat.user_id == user.id).with_for_update()
        )
        if chat.busy_until is not None and chat.busy_until > now:
            raise Conflict("Genie is still answering.", code="chat_busy")
        if data.confirm is not None and data.confirm != chat.confirmation_id:
            raise Conflict(
                "That preview is out of date. Ask Genie for a new one.",
                code="confirmation_outdated",
            )
        said_yes = data.confirm is not None or is_clear_yes(data.message)

        message = types.Content(
            role="user", parts=[types.Part(text=data.message or CONFIRMED)]
        )
        session.add(ChatMessage(user_id=user.id, content=_dump(message)))
        chat.busy_until = now + timedelta(seconds=TURN_SECONDS + 10)
        session.flush()
        turn = Turn(
            user_id=user.id,
            token=token,
            system=system_prompt(user, now),
            history=_recent(_load(session, user.id)),
            confirmation_id=chat.confirmation_id,
            asked_again=chat.asked_again,
            approved=chat.confirmation_id is not None and said_yes,
        )
        session.commit()
        return turn


def save(user_id: uuid.UUID, *contents: types.Content) -> None:
    """A tool call and its result are saved together, so history stays valid."""
    with Session(db.get_engine()) as session, session.begin():
        for content in contents:
            session.add(ChatMessage(user_id=user_id, content=_dump(content)))
            session.flush()  # keeps the ids in order


def set_waiting(
    user_id: uuid.UUID, confirmation_id: str | None, asked_again: bool = False
) -> None:
    _update(user_id, confirmation_id=confirmation_id, asked_again=asked_again)


def end_turn(user_id: uuid.UUID) -> None:
    _update(user_id, busy_until=None)


def _update(user_id: uuid.UUID, **values) -> None:
    with Session(db.get_engine()) as session, session.begin():
        session.execute(update(Chat).where(Chat.user_id == user_id).values(**values))


def read_chat(token: str) -> ChatOut:
    with Session(db.get_engine()) as session:
        now = clock.get_now()
        user = auth.authenticate(session, token, now)
        chat = session.get(Chat, user.id)
        waiting = chat.confirmation_id if chat else None
        messages: list[ChatMessageOut] = []
        tools: list[str] = []
        for content in _load(session, user.id):
            text = "".join(p.text or "" for p in content.parts or [])
            tools += [p.function_call.name for p in content.parts if p.function_call]
            if text and content.role == "user":
                messages.append(ChatMessageOut(role="user", text=text, tools=[]))
                tools = []
            elif text:
                messages.append(ChatMessageOut(role="genie", text=text, tools=tools))
                tools = []
        return ChatOut(
            messages=messages,
            waiting_for=waiting,
            preview=(
                orders.waiting_preview(session, user, waiting, now) if waiting else None
            ),
            answering=bool(chat and chat.busy_until and chat.busy_until > now),
            asked_again=chat.asked_again if chat else False,
        )


def dismiss_preview(token: str) -> None:
    """The user pressed Cancel: a later yes must not order it."""
    now = clock.get_now()
    with Session(db.get_engine()) as session:
        user = auth.authenticate(session, token, now)
        chat = session.get(Chat, user.id, with_for_update=True)
        if chat is None:
            return
        if chat.busy_until is not None and chat.busy_until > now:
            raise Conflict("Genie is still answering.", code="chat_busy")
        chat.confirmation_id, chat.asked_again = None, False
        session.commit()


def clear_chat(token: str) -> None:
    now = clock.get_now()
    with Session(db.get_engine()) as session:
        user = auth.authenticate(session, token, now)
        chat = session.get(Chat, user.id, with_for_update=True)
        if chat is None:
            return
        if chat.busy_until is not None and chat.busy_until > now:
            raise Conflict("Genie is still answering.", code="chat_busy")
        session.execute(delete(Chat).where(Chat.user_id == user.id))
        session.commit()
