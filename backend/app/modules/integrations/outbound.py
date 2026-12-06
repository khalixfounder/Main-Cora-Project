"""Hub -> bot -> customer.

What people do here reaches the customer through the Cora AI bot, in the
customer's own language:

- a message typed under the chat is sent to the customer;
- "Take it" on a ticket (or moving a lead to "Contacted") runs the bot's own
  "I'll take it" button: the customer is told who is contacting them;
- "Resolved" runs the bot's "Contacted" button: the customer is told the
  problem is solved and asked for a 1-5 star rating;
- other lead stages send a short note (demo, proposal, sale) and keep the
  bot's lead status in step.

The bot cannot be reached from here, so commands wait in `bot_commands`
and the bot pulls them every few seconds.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import User
from app.modules.crm.models import Lead, PipelineStage
from app.modules.integrations.models import BotCommand, BotFile
from app.modules.settings.service import get_value
from app.modules.support.models import SupportTicket

SOURCE = "cora_bot"

# Seeded stage names (bootstrap.DEFAULT_PIPELINE). A renamed stage only counts by its kind.
STAGE_KEYS = {
    "Новый лид": "new",
    "Связались": "contacted",
    "Демо / встреча": "demo",
    "КП отправлено": "proposal",
    "Продано": "won",
    "Отказ": "lost",
}

# Bot language codes: tj, ru, uz, en.
LEAD_TEXTS = {
    "demo": {
        "uz": "📅 Demo uchrashuv rejalashtirildi. Mutaxassisimiz siz bilan qulay vaqtni kelishib oladi.",
        "ru": "📅 Демо-встреча запланирована. Наш специалист согласует с вами удобное время.",
        "tj": "📅 Вохӯрии демо ба нақша гирифта шуд. Мутахассиси мо вақти мувофиқро бо шумо мувофиқа мекунад.",
        "en": "📅 Your demo is being scheduled. Our specialist will agree on a convenient time with you.",
    },
    "proposal": {
        "uz": "📄 Siz uchun tijorat taklifi tayyorlandi. Savollaringiz bo'lsa, shu yerga yozing.",
        "ru": "📄 Для вас подготовлено коммерческое предложение. Если есть вопросы — пишите сюда.",
        "tj": "📄 Барои шумо пешниҳоди тиҷоратӣ омода шуд. Агар савол бошад, ҳамин ҷо нависед.",
        "en": "📄 A commercial proposal has been prepared for you. Any questions — write here.",
    },
    "won": {
        "uz": "🎉 CORA'ni tanlaganingiz uchun rahmat! O'rnatish bo'yicha mutaxassisimiz siz bilan bog'lanadi.",
        "ru": "🎉 Спасибо, что выбрали CORA! Наш специалист свяжется с вами по установке.",
        "tj": "🎉 Ташаккур, ки CORA-ро интихоб кардед! Мутахассиси мо оид ба насб бо шумо тамос мегирад.",
        "en": "🎉 Thank you for choosing CORA! Our specialist will contact you about the installation.",
    },
}


def stage_key(stage: PipelineStage) -> str | None:
    if stage.kind in ("won", "lost"):
        return stage.kind
    return STAGE_KEYS.get((stage.name or "").strip())


def _lang(extra: dict | None) -> str:
    lang = ((extra or {}).get("bot") or {}).get("language") or "uz"
    return {"tg": "tj"}.get(lang, lang) if lang in ("tj", "tg", "ru", "uz", "en") else "uz"


def _manager(user: User | None) -> dict:
    return {"id": user.tg_id, "name": user.full_name} if user else {}


def queue(session: AsyncSession, conversation_id: str, action: str, payload: dict, created_by: int | None) -> BotCommand:
    cmd = BotCommand(conversation_id=conversation_id, action=action, payload=payload, created_by_id=created_by)
    session.add(cmd)
    return cmd


def send_text(session: AsyncSession, conversation_id: str, text: str | None, user: User,
              location: dict | None = None) -> BotCommand:
    """A message, or a map pin (with an optional caption sent after it)."""
    payload: dict = {"text": text or "", "manager": _manager(user)}
    if location:
        payload["location"] = location
    return queue(session, conversation_id, "send", payload, user.id)


async def attach(session: AsyncSession, conversation_id: str, data: bytes, filename: str | None,
                 content_type: str | None, caption: str | None, wanted: str | None, user: User) -> BotCommand:
    """Keep an uploaded file and have the bot send it. A voice recording becomes OGG/Opus first."""
    from app.modules.integrations import files

    if len(data) > files.MAX_SIZE:
        raise files.FileTooLarge("The file is larger than 20 MB")
    mime = files.guess_mime(filename, content_type)
    kind = files.kind_for(mime, filename, wanted)
    name = (filename or "").strip()[:200] or None
    if kind == "voice":
        data, mime, name = files.to_voice(data), "audio/ogg", "voice.ogg"
    row = await files.save(session, data, conversation_id=conversation_id, kind=kind, mime=mime, name=name,
                           direction="out", created_by_id=user.id)
    return send_file(session, conversation_id, row, (caption or "").strip()[:1000] or None, user)


def send_file(session: AsyncSession, conversation_id: str, file: BotFile, caption: str | None, user: User) -> BotCommand:
    """A photo, video, voice message, music or file, with an optional caption."""
    payload = {"text": caption or "", "manager": _manager(user),
               "media": {"key": file.key, "kind": file.kind, "name": file.name, "mime": file.mime}}
    return queue(session, conversation_id, "send", payload, user.id)


async def lead_stage_changed(session: AsyncSession, lead: Lead, stage: PipelineStage, actor_id: int | None) -> None:
    """A person moved a bot lead to another stage."""
    if actor_id is None or lead.external_source != SOURCE or not lead.external_id:
        return
    key = stage_key(stage)
    if key in (None, "new"):
        return
    user = await session.get(User, actor_id)
    notify_customer = bool(await get_value(session, "bot_notify_customer"))
    payload: dict = {"manager": _manager(user)}
    if key in ("contacted", "demo", "proposal"):
        payload.update(status="claim", notify=notify_customer and key == "contacted")
    elif key == "won":
        payload["status"] = "done"
    elif key == "lost":
        payload["status"] = "reject"
    if notify_customer and key in LEAD_TEXTS:
        payload["text"] = LEAD_TEXTS[key][_lang(lead.extra)]
    queue(session, lead.external_id, "status", payload, actor_id)


async def ticket_changed(session: AsyncSession, ticket: SupportTicket, old_status: str, user: User) -> None:
    """A person took, resolved, closed or reopened a ticket."""
    if ticket.source != SOURCE or ticket.status == old_status:
        return
    notify_customer = bool(await get_value(session, "bot_notify_customer"))
    status = {"in_progress": "claim", "resolved": "cont", "closed": "done", "open": "pend"}[ticket.status]
    if status == "cont" and not notify_customer:
        status = "done"  # no rating request when the customer must not be messaged
    payload = {"status": status, "manager": _manager(user), "notify": notify_customer and status == "claim"}
    queue(session, ticket.conversation_id, "status", payload, user.id)
