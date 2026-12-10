"""A staff member tells the bot about a payment: a receipt photo and a line like
"Tanga Market 3 oy" or "Tanga Market ustanovka 500 somoni" — and it is booked at once.

The bot forwards every private message from a linked staff Telegram here (signed).
Over one or more messages a draft collects: the receipt, the customer, what was paid
for (installation or N months) and the amount (from the tariff when not given). Anything
missing is asked for, with buttons where there is a short list to pick from. When all is
there, the payment is created with its receipt, booked to the primary card and confirmed
(if the person may confirm). Undoing it is only possible in Cora, with the password.
"""

import base64
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.deps import Principal, load_grants
from app.core.errors import AppError
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import User
from app.modules.customers import service as customers
from app.modules.customers.models import Customer, Payment, PaymentDraft, Tariff
from app.modules.settings.service import get_value

DRAFT_TTL = timedelta(minutes=30)
SYMBOL = {"TJS": "somoni", "UZS": "so'm", "USD": "$"}

T = {
    "ask_customer": {
        "uz": "🏪 Qaysi mijoz to'ladi? Nomini yoki telefonini yozing.\nMasalan: <b>Tanga Market 3 oy</b> yoki <b>Tanga Market ustanovka 500</b>",
        "ru": "🏪 Какой клиент оплатил? Напишите название или телефон.\nНапример: <b>Tanga Market 3 мес</b> или <b>Tanga Market установка 500</b>",
        "tg": "🏪 Кадом мизоҷ пардохт кард? Ном ё телефонро нависед.\nМасалан: <b>Tanga Market 3 моҳ</b>",
        "en": "🏪 Which customer paid? Write the name or phone.\nE.g. <b>Tanga Market 3 months</b> or <b>Tanga Market installation 500</b>"},
    "pick_customer": {"uz": "🔎 Qaysi biri?", "ru": "🔎 Какой из них?", "tg": "🔎 Кадомаш?", "en": "🔎 Which one?"},
    "not_found": {
        "uz": "🤷 «{q}» topilmadi. Nomini aniqroq yoki telefon raqamini yozing.",
        "ru": "🤷 «{q}» не найден. Напишите название точнее или телефон.",
        "tg": "🤷 «{q}» ёфт нашуд. Номро дақиқтар ё телефонро нависед.",
        "en": "🤷 \"{q}\" not found. Write the exact name or a phone number."},
    "ask_what": {
        "uz": "📦 <b>{name}</b> nima uchun to'ladi?", "ru": "📦 За что заплатил <b>{name}</b>?",
        "tg": "📦 <b>{name}</b> барои чӣ пардохт кард?", "en": "📦 What did <b>{name}</b> pay for?"},
    "ask_amount": {
        "uz": "💰 Summani yozing (masalan: <b>900</b> yoki <b>900 somoni</b>).", "ru": "💰 Напишите сумму (например: <b>900</b> или <b>900 сомони</b>).",
        "tg": "💰 Маблағро нависед (масалан: <b>900</b>).", "en": "💰 Write the amount (e.g. <b>900</b> or <b>900 TJS</b>)."},
    "ask_receipt": {
        "uz": "🧾 Endi to'lov <b>chekini</b> yuboring (rasm yoki PDF).", "ru": "🧾 Теперь пришлите <b>чек</b> (фото или PDF).",
        "tg": "🧾 Акнун <b>чек</b>-ро фиристед (сурат ё PDF).", "en": "🧾 Now send the <b>receipt</b> (photo or PDF)."},
    "summary": {"uz": "Hozircha:", "ru": "Пока так:", "tg": "Ҳоло:", "en": "So far:"},
    "installation": {"uz": "Ustanovka", "ru": "Установка", "tg": "Насб", "en": "Installation"},
    "months": {"uz": "{n} oy", "ru": "{n} мес.", "tg": "{n} моҳ", "en": "{n} mo"},
    "bonus": {"uz": "+{n} bonus", "ru": "+{n} бонус", "tg": "+{n} бонус", "en": "+{n} bonus"},
    "done": {"uz": "✅ <b>To'lov qo'shildi</b>", "ru": "✅ <b>Платёж добавлен</b>", "tg": "✅ <b>Пардохт илова шуд</b>", "en": "✅ <b>Payment added</b>"},
    "pending": {"uz": "⏳ <b>To'lov kiritildi</b>, tasdiqlash kutilmoqda", "ru": "⏳ <b>Платёж внесён</b>, ждёт подтверждения",
                "tg": "⏳ <b>Пардохт ворид шуд</b>, тасдиқро интизор аст", "en": "⏳ <b>Payment entered</b>, waiting for confirmation"},
    "due": {"uz": "📅 Yangi muddat: <b>{d}</b>", "ru": "📅 Оплачено до: <b>{d}</b>", "tg": "📅 Мӯҳлати нав: <b>{d}</b>", "en": "📅 Paid until: <b>{d}</b>"},
    "receipt_ok": {"uz": "🧾 Chek biriktirildi", "ru": "🧾 Чек прикреплён", "tg": "🧾 Чек замима шуд", "en": "🧾 Receipt attached"},
    "no_price": {"uz": "⚠️ {n} oylik tarifga narx qo'yilmagan. Narxni Cora → Sozlamalar → Tariflar'da kiriting, keyin qayta yuboring.",
                 "ru": "⚠️ У тарифа на {n} мес. нет цены. Укажите её в Cora → Настройки → Тарифы и отправьте снова.",
                 "tg": "⚠️ Тарифи {n} моҳа нарх надорад. Онро дар Cora → Танзимот → Тарифҳо ворид кунед ва боз фиристед.",
                 "en": "⚠️ The {n}-month plan has no price. Set it in Cora → Settings → Plans and send again."},
    "undo_web": {"uz": "🔒 Bekor qilish faqat Cora'da, parolingiz bilan.", "ru": "🔒 Отменить можно только в Cora, с вашим паролем.",
                 "tg": "🔒 Бекор кардан танҳо дар Cora, бо пароли шумо.", "en": "🔒 Undo only in Cora, with your password."},
    "drop": {"uz": "✖️ Bekor", "ru": "✖️ Отмена", "tg": "✖️ Бекор", "en": "✖️ Cancel"},
    "dropped": {"uz": "✖️ Bekor qilindi.", "ru": "✖️ Отменено.", "tg": "✖️ Бекор шуд.", "en": "✖️ Cancelled."},
    "no_right": {"uz": "⛔ Sizda to'lov kiritish huquqi yo'q.", "ru": "⛔ У вас нет права вносить платежи.",
                 "tg": "⛔ Шумо ҳуқуқи ворид кардани пардохтро надоред.", "en": "⛔ You may not enter payments."},
    "error": {"uz": "⚠️ Bo'lmadi: {why}", "ru": "⚠️ Не получилось: {why}", "tg": "⚠️ Нашуд: {why}", "en": "⚠️ Failed: {why}"},
}


def tr(key: str, lang: str, **kw) -> str:
    row = T[key]
    return (row.get(lang) or row["uz"]).format(**kw)


def money(amount: Decimal, currency: str) -> str:
    v = Decimal(amount)
    s = f"{v:,.2f}".replace(",", " ").removesuffix(".00")
    return f"${s}" if currency == "USD" else f"{s} {SYMBOL.get(currency, currency)}"


# ------------------------------------------------------------------ reading the message

INSTALL = re.compile(r"ustanovk|установк|o'?rnat|ornat|install|насб|setup")
MONTHS = re.compile(r"(\d{1,2})\s*-?\s*(oylik|oyga|oy|ойлик|ой|месяцев|месяца|месяц|мес|моҳа|моҳ|months?|mo)\b")
YEAR = re.compile(r"\b(yillik|yilga|1 yil|bir yil|годовой|год|year|yearly|сола|сол)\b")
CUR = [
    ("TJS", re.compile(r"somoni|сомони|смн|smn|\btjs\b|\bс\.")),
    ("USD", re.compile(r"\$|\busd\b|dollar|доллар")),
    ("UZS", re.compile(r"so'?m\b|сум\b|сўм|\bsum\b|\buzs\b")),
]
NUMBER = re.compile(r"(?<![\d#])(\d{1,3}(?:[ . ]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?!\d)")
STOP = {
    "to'lov", "tolov", "to'lovi", "qildi", "qilindi", "qildik", "uchun", "oylik", "oy", "paid", "payment", "pay",
    "оплата", "оплатил", "оплатила", "оплатили", "за", "для", "pul", "berdi", "tushdi", "va", "chek", "pardoxt",
    "пардохт", "кард", "барои", "somoni", "so'm", "som", "сум", "сомони", "usd", "tjs", "uzs", "мес", "месяц",
    "ustanovka", "установка", "summa", "сумма", "to'ladi", "toladi", "keldi", "plus", "bonus",
}


def _norm(text: str) -> str:
    return re.sub(r"[’‘`ʻʼ]", "'", (text or "").lower()).strip()


def parse(text: str) -> dict:
    """What a line says: customer words, installation or months, amount and currency."""
    t = _norm(text)
    out: dict = {}
    m = re.search(r"#(\d{1,7})\b", t)
    if m:
        out["customer_id"] = int(m.group(1))
        t = t.replace(m.group(0), " ")
    if INSTALL.search(t):
        out["kind"] = "installation"
    mm = MONTHS.search(t)
    if mm and 1 <= int(mm.group(1)) <= 36:
        out["months"], out["kind"] = int(mm.group(1)), out.get("kind") or "subscription"
        t = t.replace(mm.group(0), " ")
    elif YEAR.search(t):
        out["months"], out["kind"] = 12, out.get("kind") or "subscription"
        t = YEAR.sub(" ", t)
    for code, rx in CUR:
        if rx.search(t):
            out["currency"] = code
            t = rx.sub(" ", t)
            break
    phone = re.search(r"\+?\d[\d\s\-()]{7,}\d", t)
    if phone and len(re.sub(r"\D", "", phone.group(0))) >= 9:
        out["phone"] = re.sub(r"\D", "", phone.group(0))
        t = t.replace(phone.group(0), " ")
    amounts = []
    for n in NUMBER.finditer(t):
        whole = re.sub(r"[ . ]", "", n.group(1))
        try:
            v = Decimal(whole + (f".{n.group(2)}" if n.group(2) else ""))
        except InvalidOperation:
            continue
        if v > 0:
            amounts.append(v)
    if amounts:
        out["amount"] = max(amounts)
    t = NUMBER.sub(" ", t)
    t = INSTALL.sub(" ", t)
    words = [w for w in re.split(r"[\s,.;:!?()\-«»\"]+", t) if w and w not in STOP and len(w) > 1]
    if words:
        out["query"] = " ".join(words)
    return out


def _score(q: str, name: str) -> float:
    n = _norm(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if len(q) >= 3 and (q in n or n in q):
        return 0.92
    qt, nt = q.split(), n.split()
    hits = sum(1 for w in qt if any(x.startswith(w[:4]) or w.startswith(x[:4]) for x in nt if len(x) >= 2))
    token = hits / len(qt) if qt else 0
    return max(SequenceMatcher(None, q, n).ratio(), token * 0.88)


async def find_customers(session: AsyncSession, principal: Principal, query: str | None, phone: str | None) -> list[tuple[float, Customer]]:
    from app.core.deps import scope_filter

    rows = (await session.scalars(select(Customer).where(
        Customer.archived_at.is_(None),
        scope_filter(principal, "payments.create", Customer.attached_user_id, Customer.region)))).all()
    scored: list[tuple[float, Customer]] = []
    for c in rows:
        s = 0.0
        if phone and c.phone:
            d = re.sub(r"\D", "", c.phone)
            if d and (d.endswith(phone[-9:]) or phone.endswith(d[-9:])):
                s = 1.0
        if query:
            s = max(s, _score(query, c.business_name), _score(query, c.owner_name or "") * 0.9)
        if s >= 0.45:
            scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    return scored


# ------------------------------------------------------------------ the conversation


def _priced(t: Tariff, currency: str | None) -> bool:
    return customers.price_in(t, currency) is not None or bool(t.price and t.price > 0)


async def _tariff(session: AsyncSession, customer: Customer, months: int, currency: str | None = None) -> Tariff | None:
    """The tariff for `months`: the customer's own if it fits, else one for their product, else any — priced first."""
    own = await session.get(Tariff, customer.tariff_id) if customer.tariff_id else None
    if own and own.months == months and not own.is_trial and own.deleted_at is None and _priced(own, currency):
        return own
    rows = (await session.scalars(select(Tariff).where(
        Tariff.months == months, Tariff.is_trial.is_(False), Tariff.is_active.is_(True), Tariff.deleted_at.is_(None))
        .order_by(Tariff.id))).all()
    rank = sorted(rows, key=lambda t: (
        not _priced(t, currency), customers.price_in(t, currency) is None,
        0 if (t.product or None) == (customer.product or None) else 1 if not t.product else 2, t.id))
    return rank[0] if rank else None


async def _month_buttons(session: AsyncSession, lang: str) -> list[list[dict]]:
    months = sorted({m for (m,) in (await session.execute(select(Tariff.months).where(
        Tariff.is_trial.is_(False), Tariff.is_active.is_(True), Tariff.deleted_at.is_(None)))).all()}) or [1, 3, 6, 12]
    row = [{"text": tr("months", lang, n=m), "data": f"m:{m}"} for m in months[:5]]
    return [[{"text": "🛠 " + tr("installation", lang), "data": "k:inst"}], row]


def _what(d: PaymentDraft, lang: str, bonus: int = 0) -> str:
    if d.kind == "installation":
        return tr("installation", lang)
    if d.months:
        return tr("months", lang, n=d.months) + (f" ({tr('bonus', lang, n=bonus)})" if bonus else "")
    return "—"


async def _draft(session: AsyncSession, user: User) -> PaymentDraft:
    d = await session.scalar(select(PaymentDraft).where(
        PaymentDraft.user_id == user.id, PaymentDraft.state == "open",
        PaymentDraft.updated_at >= utcnow() - DRAFT_TTL).order_by(PaymentDraft.id.desc()).with_for_update())
    if d is None:
        d = PaymentDraft(user_id=user.id, state="open")
        session.add(d)
        await session.flush()
    return d


def _drop_btn(lang: str) -> list[dict]:
    return [{"text": tr("drop", lang), "data": "d:drop"}]


async def _next(session: AsyncSession, principal: Principal, d: PaymentDraft, lang: str) -> dict:
    """Ask for what is missing, or book the payment."""
    customer = await session.get(Customer, d.customer_id) if d.customer_id else None
    if customer is None:
        cands = d.candidates or []
        if cands:
            rows = [[{"text": c["name"][:40], "data": f"c:{c['id']}"}] for c in cands[:6]]
            return {"text": tr("pick_customer", lang), "buttons": rows + [_drop_btn(lang)]}
        return {"text": tr("ask_customer", lang), "buttons": [_drop_btn(lang)] if (d.receipt_key or d.text) else []}
    if d.kind is None:
        return {"text": tr("ask_what", lang, name=customer.business_name),
                "buttons": await _month_buttons(session, lang) + [_drop_btn(lang)]}
    if not d.currency:
        d.currency = customer.currency or str(await get_value(session, "default_currency"))
    if d.kind == "subscription" and d.months:
        # a plan's price comes from Settings > Plans only; what was typed does not change it
        tariff = await _tariff(session, customer, d.months, d.currency)
        if customers.price_in(tariff, d.currency) is None and tariff is not None and tariff.price and tariff.price > 0:
            d.currency = tariff.currency
        cost = await customers.plan_amount(session, tariff, d.currency, customer.users_count)
        price = cost["total"] if cost else None
        if price is None:
            d.state = "dropped"
            return {"text": tr("no_price", lang, n=d.months), "buttons": []}
        d.amount = price
    if d.amount is None:
        if d.kind == "installation" and customer.install_fee and customer.install_fee > 0:
            d.amount, d.currency = customer.install_fee, customer.install_fee_currency or d.currency
    if d.amount is None:
        head = f"🏪 <b>{customer.business_name}</b> · {_what(d, lang)}\n\n"
        return {"text": head + tr("ask_amount", lang), "buttons": [_drop_btn(lang)]}
    if not d.receipt_key:
        head = (f"{tr('summary', lang)}\n🏪 <b>{customer.business_name}</b>\n📦 {_what(d, lang)}\n"
                f"💰 {money(d.amount, d.currency)}\n\n")
        return {"text": head + tr("ask_receipt", lang), "buttons": [_drop_btn(lang)]}
    return await _book(session, principal, d, customer, lang)


async def _book(session: AsyncSession, principal: Principal, d: PaymentDraft, customer: Customer, lang: str) -> dict:
    from app.modules.accounts.models import PaymentAccount
    from app.modules.accounts.router import resolve_account

    customer = await customers.get_customer_scoped(session, principal, customer.id, "payments.create")
    tariff = await _tariff(session, customer, d.months, d.currency) if d.kind == "subscription" and d.months else None
    account_id = await resolve_account(session, None)
    if not principal.user.is_superadmin:
        # money comes in only with the owner's yes: keep it as a request, he gets it in his Telegram
        from app.modules.approvals import service as approvals

        body = {"kind": d.kind, "tariff_id": tariff.id if tariff else None, "amount": str(Decimal(d.amount).quantize(Decimal("0.01"))),
                "currency": d.currency, "provider": "manual", "paid_at": utcnow().isoformat(),
                "note": ("Bot: " + d.text[:300]) if d.text else "Bot", "confirm": True, "account_id": account_id}
        if d.kind == "subscription" and d.months:
            body["months"] = d.months
        ar = await approvals.open_request(session, principal.user, "payment.create", "POST",
                                          f"/api/v1/customers/{customer.id}/payments", None, body, file_key=d.receipt_key)
        d.state = "done"
        lines = [approvals.tr("sent", lang, id=ar.id), "", f"🏪 <b>{customer.business_name}</b>",
                 f"📦 {_what(d, lang)}", f"💰 <b>{money(Decimal(d.amount), d.currency)}</b>"]
        return {"text": "\n".join(lines), "buttons": [], "approval": True}
    payment = Payment(
        customer_id=customer.id, kind=d.kind, tariff_id=tariff.id if tariff else None,
        months=d.months if d.kind == "subscription" else None, amount=Decimal(d.amount).quantize(Decimal("0.01")),
        currency=d.currency, provider="manual", status="pending", paid_at=utcnow(), receipt_key=d.receipt_key,
        note=("Bot: " + d.text[:300]) if d.text else "Bot", created_by_id=principal.id, account_id=account_id)
    payment.bonus_chosen = False
    payment.bonus_months = 0
    session.add(payment)
    await session.flush()
    record(session, actor_id=principal.id, action="payment.create", entity=payment, after=snapshot(payment), meta={"via": "bot"})
    confirmed = principal.has("payments.confirm")
    if confirmed:
        await customers.confirm_payment(session, principal, payment)
    if d.kind == "installation" and not customer.install_fee:
        customer.install_fee, customer.install_fee_currency = payment.amount, payment.currency
    d.state, d.payment_id = "done", payment.id
    acc = await session.get(PaymentAccount, account_id) if account_id else None
    lines = [tr("done" if confirmed else "pending", lang), "",
             f"🏪 <b>{customer.business_name}</b>",
             f"📦 {_what(d, lang, payment.bonus_months or 0)}",
             f"💰 <b>{money(payment.amount, payment.currency)}</b>" + (f" → {acc.name}" if acc else "")]
    if confirmed and d.kind == "subscription" and customer.next_payment_at:
        lines.append(tr("due", lang, d=customer.next_payment_at.strftime("%d.%m.%Y")))
    lines.append(tr("receipt_ok", lang))
    lines.append(tr("undo_web", lang))
    return {"text": "\n".join(lines), "buttons": [], "done": True}


async def handle(session: AsyncSession, data: dict) -> dict:
    """One message or button press from a staff member's private chat with the bot."""
    try:
        tg_id = int(data.get("tg_id"))
    except (TypeError, ValueError):
        return {"staff": False}
    user = await session.scalar(select(User).where(User.tg_id == tg_id, User.is_active.is_(True)))
    if user is None:
        return {"staff": False}
    if data.get("probe"):
        return {"staff": True}
    lang = user.language if user.language in ("uz", "ru", "tg", "en") else "uz"
    principal = Principal(user=user, grants=await load_grants(session, user.id))
    button = str(data.get("button") or "")[:64]
    text = str(data.get("text") or "")[:1000].strip()
    file = data.get("file") if isinstance(data.get("file"), dict) else None

    if button.startswith("ap:"):
        # the owner's answer to an approval request, pressed in his Telegram
        from app.modules.approvals import service as approvals

        return {"staff": True, "handled": True, "text": await approvals.decide_from_telegram(session, user, button),
                "buttons": []}

    if button.startswith("x:"):
        # money is never undone from a chat: only in Cora, with the person's own password
        return {"staff": True, "handled": True, "text": tr("undo_web", lang), "buttons": []}

    open_draft = await session.scalar(select(PaymentDraft).where(
        PaymentDraft.user_id == user.id, PaymentDraft.state == "open", PaymentDraft.updated_at >= utcnow() - DRAFT_TTL))
    parsed = parse(text) if text else {}
    looks_like_payment = bool(file) or bool(button) or open_draft is not None or bool(
        parsed.get("kind") or re.search(r"to'?lov|tolov|оплат|paid|пардохт|\bchek\b|чек", _norm(text)))
    if not looks_like_payment:
        return {"staff": True, "handled": False}
    if not principal.has("payments.create"):
        return {"staff": True, "handled": True, "text": tr("no_right", lang), "buttons": []}

    d = await _draft(session, user)
    if button == "d:drop":
        d.state = "dropped"
        await session.commit()
        return {"staff": True, "handled": True, "text": tr("dropped", lang), "buttons": []}
    if button.startswith("c:"):
        d.customer_id, d.candidates = int(button[2:]), None
    elif button == "k:inst":
        d.kind, d.months = "installation", None
    elif button.startswith("m:"):
        d.kind, d.months = "subscription", int(button[2:])

    if file:
        try:
            raw = base64.b64decode(str(file.get("data") or ""), validate=True)
        except (ValueError, TypeError):
            raw = b""
        if raw:
            from app.modules.chats.avatars import image_mime
            from app.modules.integrations import files

            mime = image_mime(raw) or ("application/pdf" if raw[:5] == b"%PDF-" else None)
            if mime:
                stored = await files.save(session, raw, conversation_id=f"draft:{d.id}",
                                          kind="photo" if mime.startswith("image/") else "document", mime=mime,
                                          name=str(file.get("name") or "receipt")[:100], direction="receipt",
                                          created_by_id=user.id)
                d.receipt_key = stored.key
    if text:
        d.text = f"{d.text}\n{text}" if d.text else text
        if parsed.get("kind"):
            d.kind = parsed["kind"]
            d.months = parsed.get("months") if parsed["kind"] == "subscription" else None
        if parsed.get("currency"):
            d.currency = parsed["currency"]
        if parsed.get("amount") is not None and (parsed.get("months") is None or parsed["amount"] != parsed["months"]):
            # a bare small number while we wait for the customer is not an amount
            if d.customer_id or parsed.get("query") or parsed["amount"] >= 10:
                d.amount = parsed["amount"]
        if parsed.get("customer_id"):
            d.customer_id, d.candidates = parsed["customer_id"], None
        elif parsed.get("query") or parsed.get("phone"):
            found = await find_customers(session, principal, parsed.get("query"), parsed.get("phone"))
            best = found[0] if found else None
            clear = best and best[0] >= 0.8 and (len(found) == 1 or found[1][0] < best[0] - 0.12)
            if clear:
                d.customer_id, d.candidates = best[1].id, None
            elif found:
                d.customer_id = None
                d.candidates = [{"id": c.id, "name": c.business_name} for _, c in found[:6]]
            elif not d.customer_id:
                await session.commit()
                return {"staff": True, "handled": True, "text": tr("not_found", lang, q=parsed.get("query") or parsed.get("phone")),
                        "buttons": [_drop_btn(lang)]}
    try:
        out = await _next(session, principal, d, lang)
    except AppError as exc:
        await session.rollback()
        return {"staff": True, "handled": True, "text": tr("error", lang, why=exc.code), "buttons": []}
    if out.get("done") and d.receipt_key:
        # the receipt file now belongs to the payment
        from app.modules.integrations.models import BotFile

        row = await session.scalar(select(BotFile).where(BotFile.key == d.receipt_key))
        if row is not None:
            row.conversation_id = f"payment:{d.payment_id}"
    await session.commit()
    out.pop("done", None)
    out.pop("approval", None)
    return {"staff": True, "handled": True, **out}
