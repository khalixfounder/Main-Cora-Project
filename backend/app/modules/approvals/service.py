"""Every change to money (and to settings, plans and customers) happens only with the owner's yes.

- The owner (a superadmin) does it himself: his own sign-in password is asked, every time.
- Anyone else: the change is not made. It is kept as an approval request, the owner gets it in Cora
  and in his Telegram with "Approve" / "Reject" buttons, and on "Approve" exactly that request is
  run (as the owner, through the same checks), then the staff member is told how it went.
"""

import hashlib
import hmac
import json
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.core.errors import AppError, BusinessRuleError, NotFound, PermissionDenied
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit.service import record
from app.modules.auth.models import User

EXEC_HEADER = "X-Approval-Exec"
TTL = timedelta(days=7)
GATEWAY_PROVIDERS = ("payme", "click", "uzum")

# action -> group. "money" and "settings" always need the owner; "customers" can be switched off in Settings.
ACTIONS: dict[str, str] = {
    "payment.create": "money", "payment.confirm": "money", "payment.cancel": "money", "customer.install_fee": "money",
    "expense.create": "money", "expense.update": "money", "expense.delete": "money",
    "hr.employee.create": "money", "hr.employee.update": "money", "hr.employee.delete": "money",
    "hr.entry.create": "money", "hr.entry.delete": "money", "hr.payroll.pay": "money",
    "account.create": "money", "account.update": "money", "account.delete": "money", "account.primary": "money",
    "account.attach": "money", "transfer.create": "money", "transfer.delete": "money",
    "tariff.create": "settings", "tariff.update": "settings", "tariff.delete": "settings",
    "settings.update": "settings", "gateway.update": "settings",
    "expense.category.create": "settings", "expense.category.update": "settings", "expense.category.delete": "settings",
    "customer.update": "customers", "customer.block": "customers", "customer.unblock": "customers",
    "customer.archive": "customers", "customer.unarchive": "customers", "contract.delete": "customers",
}

LABELS: dict[str, dict[str, str]] = {
    "payment.create": {"uz": "To'lov qabul qilish", "ru": "Принять платёж", "tg": "Қабули пардохт", "en": "Take a payment"},
    "payment.confirm": {"uz": "To'lovni tasdiqlash", "ru": "Подтвердить платёж", "tg": "Тасдиқи пардохт", "en": "Confirm a payment"},
    "payment.cancel": {"uz": "To'lovni bekor qilish", "ru": "Отменить платёж", "tg": "Бекор кардани пардохт", "en": "Cancel a payment"},
    "customer.install_fee": {"uz": "Ustanovka narxini o'zgartirish", "ru": "Изменить цену установки", "tg": "Тағйири нархи насб", "en": "Change installation fee"},
    "expense.create": {"uz": "Xarajat qo'shish", "ru": "Добавить расход", "tg": "Илова кардани хароҷот", "en": "Add an expense"},
    "expense.update": {"uz": "Xarajatni o'zgartirish", "ru": "Изменить расход", "tg": "Тағйири хароҷот", "en": "Change an expense"},
    "expense.delete": {"uz": "Xarajatni o'chirish", "ru": "Удалить расход", "tg": "Нест кардани хароҷот", "en": "Delete an expense"},
    "hr.employee.create": {"uz": "Xodim qo'shish (HR)", "ru": "Добавить сотрудника (HR)", "tg": "Илова кардани корманд (HR)", "en": "Add an employee (HR)"},
    "hr.employee.update": {"uz": "Xodim ma'lumoti / oyligini o'zgartirish", "ru": "Изменить сотрудника / оклад", "tg": "Тағйири корманд / маош", "en": "Change an employee / salary"},
    "hr.employee.delete": {"uz": "Xodimni o'chirish (HR)", "ru": "Удалить сотрудника (HR)", "tg": "Нест кардани корманд (HR)", "en": "Delete an employee (HR)"},
    "hr.entry.create": {"uz": "Oylik / avans / bonus yozish", "ru": "Зарплата / аванс / бонус", "tg": "Маош / пешпардохт / бонус", "en": "Salary / advance / bonus"},
    "hr.entry.delete": {"uz": "Oylik yozuvini o'chirish", "ru": "Удалить запись зарплаты", "tg": "Нест кардани сабти маош", "en": "Delete a salary entry"},
    "hr.payroll.pay": {"uz": "Oylik to'lash", "ru": "Выплатить зарплату", "tg": "Пардохти маош", "en": "Pay salaries"},
    "account.create": {"uz": "Karta / kassa qo'shish", "ru": "Добавить карту / кассу", "tg": "Илова кардани корт / касса", "en": "Add a card / cash desk"},
    "account.update": {"uz": "Karta / kassani o'zgartirish", "ru": "Изменить карту / кассу", "tg": "Тағйири корт / касса", "en": "Change a card / cash desk"},
    "account.delete": {"uz": "Karta / kassani o'chirish", "ru": "Удалить карту / кассу", "tg": "Нест кардани корт / касса", "en": "Delete a card / cash desk"},
    "account.primary": {"uz": "Asosiy kartani almashtirish", "ru": "Сменить основную карту", "tg": "Ивази корти асосӣ", "en": "Change the main card"},
    "account.attach": {"uz": "Pullarni kartaga biriktirish", "ru": "Привязать платежи к карте", "tg": "Пайваст кардани пулҳо ба корт", "en": "Attach money to a card"},
    "transfer.create": {"uz": "Pul o'tkazish (karta ↔ kassa)", "ru": "Перевод денег (карта ↔ касса)", "tg": "Интиқоли пул (корт ↔ касса)", "en": "Move money (card ↔ cash)"},
    "transfer.delete": {"uz": "O'tkazmani o'chirish", "ru": "Удалить перевод", "tg": "Нест кардани интиқол", "en": "Delete a transfer"},
    "tariff.create": {"uz": "Tarif qo'shish", "ru": "Добавить тариф", "tg": "Илова кардани тариф", "en": "Add a plan"},
    "tariff.update": {"uz": "Tarif narxi / muddatini o'zgartirish", "ru": "Изменить тариф (цена / срок)", "tg": "Тағйири тариф", "en": "Change a plan"},
    "tariff.delete": {"uz": "Tarifni o'chirish", "ru": "Удалить тариф", "tg": "Нест кардани тариф", "en": "Delete a plan"},
    "settings.update": {"uz": "Sozlamani o'zgartirish", "ru": "Изменить настройку", "tg": "Тағйири танзимот", "en": "Change a setting"},
    "gateway.update": {"uz": "To'lov tizimi kalitlarini o'zgartirish", "ru": "Изменить ключи платёжной системы", "tg": "Тағйири калидҳои системаи пардохт", "en": "Change payment gateway keys"},
    "expense.category.create": {"uz": "Xarajat turi qo'shish", "ru": "Добавить статью расходов", "tg": "Илова кардани навъи хароҷот", "en": "Add an expense category"},
    "expense.category.update": {"uz": "Xarajat turini o'zgartirish", "ru": "Изменить статью расходов", "tg": "Тағйири навъи хароҷот", "en": "Change an expense category"},
    "expense.category.delete": {"uz": "Xarajat turini o'chirish", "ru": "Удалить статью расходов", "tg": "Нест кардани навъи хароҷот", "en": "Delete an expense category"},
    "customer.update": {"uz": "Mijoz ma'lumotini o'zgartirish", "ru": "Изменить данные клиента", "tg": "Тағйири маълумоти мизоҷ", "en": "Change customer data"},
    "customer.block": {"uz": "Mijozni bloklash", "ru": "Заблокировать клиента", "tg": "Бастани мизоҷ", "en": "Block a customer"},
    "customer.unblock": {"uz": "Mijozni blokdan chiqarish", "ru": "Разблокировать клиента", "tg": "Кушодани мизоҷ", "en": "Unblock a customer"},
    "customer.archive": {"uz": "Mijozni arxivlash", "ru": "Архивировать клиента", "tg": "Бойгонӣ кардани мизоҷ", "en": "Archive a customer"},
    "customer.unarchive": {"uz": "Mijozni arxivdan qaytarish", "ru": "Вернуть клиента из архива", "tg": "Баргардонидани мизоҷ", "en": "Unarchive a customer"},
    "contract.create": {"uz": "Shartnoma qo'shish", "ru": "Добавить договор", "tg": "Илова кардани шартнома", "en": "Add a contract"},
    "contract.delete": {"uz": "Shartnomani o'chirish", "ru": "Удалить договор", "tg": "Нест кардани шартнома", "en": "Delete a contract"},
}

FIELD_ICONS = {"amount": "💰", "months": "📅", "tariff": "📦", "account": "💳", "from": "↗️", "to": "↘️", "provider": "🏦",
               "method": "🏦", "kind": "🏷", "period": "🗓", "reason": "❓", "note": "📝", "name": "✏️", "setting": "⚙️",
               "value": "➡️", "users": "👥", "fee": "🛠"}

TEXTS = {
    "ask": {"uz": "🔐 Ruxsat so'rovi #{id}", "ru": "🔐 Запрос разрешения #{id}", "tg": "🔐 Дархости иҷозат #{id}", "en": "🔐 Approval request #{id}"},
    "ok_btn": {"uz": "✅ Ruxsat berish", "ru": "✅ Разрешить", "tg": "✅ Иҷозат додан", "en": "✅ Approve"},
    "no_btn": {"uz": "❌ Rad etish", "ru": "❌ Отклонить", "tg": "❌ Рад кардан", "en": "❌ Reject"},
    "approved": {"uz": "✅ Ruxsat berildi va bajarildi", "ru": "✅ Разрешено и выполнено", "tg": "✅ Иҷозат дода шуд ва иҷро гардид", "en": "✅ Approved and done"},
    "rejected": {"uz": "❌ Rad etildi", "ru": "❌ Отклонено", "tg": "❌ Рад шуд", "en": "❌ Rejected"},
    "failed": {"uz": "⚠️ Ruxsat berildi, lekin bajarilmadi: {why}", "ru": "⚠️ Разрешено, но не выполнено: {why}", "tg": "⚠️ Иҷозат дода шуд, вале иҷро нашуд: {why}", "en": "⚠️ Approved but failed: {why}"},
    "gone": {"uz": "ℹ️ Bu so'rov allaqachon ko'rib chiqilgan ({status})", "ru": "ℹ️ Этот запрос уже рассмотрен ({status})", "tg": "ℹ️ Ин дархост аллакай баррасӣ шудааст ({status})", "en": "ℹ️ Already decided ({status})"},
    "expired": {"uz": "⌛ So'rov muddati o'tgan", "ru": "⌛ Срок запроса истёк", "tg": "⌛ Мӯҳлати дархост гузашт", "en": "⌛ The request has expired"},
    "not_owner": {"uz": "⛔ Faqat ega ruxsat bera oladi", "ru": "⛔ Разрешать может только владелец", "tg": "⛔ Танҳо соҳиб иҷозат медиҳад", "en": "⛔ Only the owner can approve"},
    "you_ok": {"uz": "✅ So'rovingiz #{id} tasdiqlandi va bajarildi: {what}", "ru": "✅ Ваш запрос #{id} одобрен и выполнен: {what}", "tg": "✅ Дархости шумо #{id} тасдиқ ва иҷро шуд: {what}", "en": "✅ Your request #{id} was approved and done: {what}"},
    "you_no": {"uz": "❌ So'rovingiz #{id} rad etildi: {what}", "ru": "❌ Ваш запрос #{id} отклонён: {what}", "tg": "❌ Дархости шумо #{id} рад шуд: {what}", "en": "❌ Your request #{id} was rejected: {what}"},
    "you_fail": {"uz": "⚠️ So'rovingiz #{id} tasdiqlandi, lekin bajarilmadi: {what} ({why})", "ru": "⚠️ Запрос #{id} одобрен, но не выполнен: {what} ({why})", "tg": "⚠️ Дархости #{id} тасдиқ шуд, вале иҷро нашуд: {what} ({why})", "en": "⚠️ Request #{id} approved but failed: {what} ({why})"},
    "sent": {"uz": "⏳ <b>Egasidan ruxsat so'raldi</b> (#{id}). Tasdiqlansa, avtomatik qo'shiladi va sizga xabar keladi.",
             "ru": "⏳ <b>Запрошено разрешение владельца</b> (#{id}). После одобрения добавится автоматически, вам придёт сообщение.",
             "tg": "⏳ <b>Аз соҳиб иҷозат пурсида шуд</b> (#{id}). Пас аз тасдиқ худкор илова мешавад.",
             "en": "⏳ <b>Owner's approval requested</b> (#{id}). Once approved it is added automatically and you are told."},
}
PROVIDERS = {"manual": {"uz": "Naqd pul", "ru": "Наличные", "tg": "Пули нақд", "en": "Cash"},
             "cash": {"uz": "Naqd pul", "ru": "Наличные", "tg": "Пули нақд", "en": "Cash"},
             "card": {"uz": "Karta orqali", "ru": "Картой", "tg": "Бо корт", "en": "By card"}}
STATUS_WORD = {"done": "✅", "rejected": "❌", "failed": "⚠️", "cancelled": "✖️", "expired": "⌛", "approved": "⏳", "executing": "⏳"}


def lang_of(user: User | None) -> str:
    return user.language if user and user.language in ("uz", "ru", "tg", "en") else "uz"


def tr(key: str, lang: str, **kw) -> str:
    return TEXTS[key].get(lang, TEXTS[key]["uz"]).format(**kw)


def label(action: str, lang: str) -> str:
    return LABELS.get(action, {}).get(lang) or action


def sign(approval_id: int) -> str:
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, f"approval:{approval_id}".encode(), hashlib.sha256).hexdigest()


def _money(amount, currency: str | None) -> str:
    try:
        d = Decimal(str(amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return str(amount)[:40]
    whole, _, cents = f"{d:f}".partition(".")
    sign_ = "-" if whole.startswith("-") else ""
    whole = whole.lstrip("-")
    grouped = " ".join(reversed([whole[::-1][i:i + 3][::-1] for i in range(0, len(whole), 3)]))
    return f"{sign_}{grouped}{'.' + cents if cents and cents != '00' else ''} {currency or ''}".strip()


def _short(v) -> str:
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    return str(v)[:120]


async def describe(session: AsyncSession, path: str, data: dict) -> dict:
    """What the owner needs to decide: whom it is about and the figures, read from the request."""
    from app.modules.accounts.models import AccountTransfer, PaymentAccount
    from app.modules.customers.models import Customer, Payment, Tariff
    from app.modules.expenses.models import Expense
    from app.modules.hr.models import Employee, PayrollEntry

    what: str | None = None
    lines: list[list[str]] = []

    async def acc_name(i) -> str | None:
        try:
            a = await session.get(PaymentAccount, int(i))
        except (TypeError, ValueError):
            return None
        return a.name if a else None

    if m := re.search(r"/payments/(\d+)", path):
        p = await session.get(Payment, int(m.group(1)))
        if p:
            c = await session.get(Customer, p.customer_id)
            what = c.business_name if c else f"#{p.id}"
            lines.append(["amount", _money(p.amount, p.currency) + (f" · {p.months}" if p.months else "")])
    elif m := re.search(r"/customers/(\d+)", path):
        c = await session.get(Customer, int(m.group(1)))
        what = c.business_name if c else None
    elif m := re.search(r"/expenses/(\d+)", path):
        e = await session.get(Expense, int(m.group(1)))
        if e:
            what = e.payee or e.note or f"#{e.id}"
            lines.append(["amount", _money(e.amount, e.currency)])
    elif m := re.search(r"/accounts/transfers/(\d+)", path):
        t = await session.get(AccountTransfer, int(m.group(1)))
        if t:
            lines.append(["amount", _money(t.amount, t.currency)])
            lines.append(["from", await acc_name(t.from_account_id) or "?"])
            lines.append(["to", await acc_name(t.to_account_id) or "?"])
    elif m := re.search(r"/accounts/(\d+)", path):
        what = await acc_name(m.group(1))
    elif m := re.search(r"/tariffs/(\d+)", path):
        t = await session.get(Tariff, int(m.group(1)))
        what = t.name if t else None
    elif m := re.search(r"/hr/employees/(\d+)", path):
        e = await session.get(Employee, int(m.group(1)))
        what = e.full_name if e else None
    elif m := re.search(r"/hr/entries/(\d+)", path):
        e = await session.get(PayrollEntry, int(m.group(1)))
        if e:
            emp = await session.get(Employee, e.employee_id)
            what = emp.full_name if emp else None
            lines.append(["amount", _money(e.amount, e.currency)])
            lines.append(["kind", e.kind])
    elif m := re.search(r"/settings/(\w+)", path):
        lines.append(["setting", m.group(1)])
    elif m := re.search(r"/paylinks/gateways/(\w+)", path):
        what = m.group(1).capitalize()

    done = {"currency", "confirm", "tariff_id", "account_id", "from_account_id", "to_account_id", "amount", "paid_at",
            "spent_on", "moved_on", "paid_on", "bonus_months", "payment_url", "external_id", "secrets", "config"}
    if "amount" in data and data.get("amount") not in (None, ""):
        lines.append(["amount", _money(data["amount"], data.get("currency"))])
    if data.get("tariff_id"):
        t = await session.get(Tariff, int(data["tariff_id"])) if str(data["tariff_id"]).isdigit() else None
        if t:
            lines.append(["months", f"{t.months}{' +' + str(t.bonus_months) if t.bonus_months else ''}"])
    for key, field in (("account_id", "account"), ("from_account_id", "from"), ("to_account_id", "to")):
        if data.get(key):
            lines.append([field, await acc_name(data[key]) or f"#{data[key]}"])
    if "value" in data and re.search(r"/settings/", path):
        lines.append(["value", _short(data["value"])])
        done.add("value")
    for k, v in data.items():
        if k in done or v in (None, "", [], {}):
            continue
        field = {"full_name": "name", "business_name": "name", "users_count": "users", "install_fee": "fee"}.get(k, k)
        lines.append([field, _short(v)])
        if len(lines) >= 12:
            break
    return {"what": what, "lines": lines}


def tg_text(ar: ApprovalRequest, requester: User | None, lang: str) -> str:
    s = ar.summary or {}
    out = [tr("ask", lang, id=ar.id), f"👤 {requester.full_name if requester else '?'}", f"📌 {label(ar.action, lang)}"]
    if s.get("what"):
        out.append(f"🏪 {s['what']}")
    months = {"uz": "oy", "ru": "мес.", "tg": "моҳ", "en": "mo"}[lang]
    for field, value in s.get("lines") or []:
        if field == "months":
            value = f"{value} {months}"
        elif field in ("provider", "method"):
            value = PROVIDERS.get(str(value), {}).get(lang, value)
        out.append(f"{FIELD_ICONS.get(field, '•')} {value}")
    if ar.file_key:
        out.append("🧾 ✓")
    return "\n".join(out)


def what_of(ar: ApprovalRequest, lang: str) -> str:
    w = (ar.summary or {}).get("what")
    return label(ar.action, lang) + (f" — {w}" if w else "")


async def owners(session: AsyncSession) -> list[User]:
    return list((await session.scalars(select(User).where(User.is_superadmin.is_(True), User.is_active.is_(True)))).all())


def _tg(session: AsyncSession, user: User, text: str, buttons: list | None = None) -> None:
    if not user.tg_id:
        return
    from app.modules.integrations.outbound import queue

    payload = {"tg_id": user.tg_id, "text": text}
    if buttons:
        payload["buttons"] = buttons
    queue(session, "staff", "staff_dm", payload, user.id)


async def needs_approval(session: AsyncSession, action: str, principal, data: dict) -> bool:
    """False when nothing needs the owner (a switched-off group, or a payment that moves no money yet)."""
    from app.modules.settings.service import get_value

    group = ACTIONS.get(action, "money")
    if group == "customers" and not await get_value(session, "approval_customers"):
        return False
    if action == "payment.create" and not data.get("confirm"):
        if (data.get("provider") or "manual") in GATEWAY_PROVIDERS:
            return False  # a pay link: the money comes later, by itself, through the gateway
        if principal.user.is_superadmin or principal.has("payments.confirm"):
            return False  # entered as waiting; confirming it later is what needs the owner
    return True


async def open_request(session: AsyncSession, requester: User, action: str, method: str, path: str,
                       query: str | None, data: dict | None, raw: str | None = None,
                       file_key: str | None = None) -> ApprovalRequest:
    """Keep the change for the owner and tell him. The same request asked twice is one request."""
    if data is not None and action == "payment.create":
        data = {**data, "confirm": True}  # the owner's yes is the confirmation
        raw = json.dumps(data, ensure_ascii=False, default=str)
    body = raw if raw is not None else (json.dumps(data, ensure_ascii=False, default=str) if data is not None else "")
    digest = hashlib.sha256(f"{method} {path}?{query or ''}\n{body}".encode()).hexdigest()
    same = await session.scalar(select(ApprovalRequest).where(
        ApprovalRequest.requester_id == requester.id, ApprovalRequest.body_hash == digest,
        ApprovalRequest.status == "pending", ApprovalRequest.created_at >= utcnow() - TTL))
    if same is not None:
        if file_key and not same.file_key:
            same.file_key = file_key
        return same
    ar = ApprovalRequest(requester_id=requester.id, action=action, method=method, path=path[:300],
                         query=(query or None) and query[:500], body=body or None, body_hash=digest,
                         summary=await describe(session, path, data or {}), file_key=file_key, status="pending")
    session.add(ar)
    await session.flush()
    record(session, actor_id=requester.id, action="approval.request", entity_type="approval", entity_id=ar.id,
           meta={"action": action, "path": path})
    from app.modules.notifications.service import notify

    for o in await owners(session):
        if o.id == requester.id:
            continue
        lang = lang_of(o)
        await notify(session, user_id=o.id, type="approval.request", title=f"{requester.full_name}: {what_of(ar, 'ru')}",
                     params={"name": requester.full_name, "what": what_of(ar, lang), "id": ar.id},
                     entity_type="approval", entity_id=ar.id)
        _tg(session, o, tg_text(ar, requester, lang),
            [[{"text": tr("ok_btn", lang), "data": f"ap:ok:{ar.id}"}, {"text": tr("no_btn", lang), "data": f"ap:no:{ar.id}"}]])
    return ar


async def consume(request, principal, header: str) -> None:
    """The replay of an approved request: let it through once, only for the owner who approved it."""
    ident, _, sig = header.partition(".")
    if not ident.isdigit() or not hmac.compare_digest(sig, sign(int(ident))):
        raise PermissionDenied("Bad approval", code="approval_invalid")
    async with SessionLocal() as s:
        row = await s.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == int(ident), ApprovalRequest.status == "approved",
                   ApprovalRequest.approver_id == principal.id, ApprovalRequest.method == request.method,
                   ApprovalRequest.path == request.url.path)
            .values(status="executing").returning(ApprovalRequest.id))
        if row.scalar() is None:
            raise PermissionDenied("Bad approval", code="approval_invalid")
        await s.commit()
    request.state.approved = int(ident)


async def get_locked(session: AsyncSession, ar_id: int) -> ApprovalRequest:
    ar = await session.get(ApprovalRequest, ar_id, with_for_update=True)
    if ar is None:
        raise NotFound("Request not found", code="not_found")
    if ar.status == "pending" and ar.created_at < utcnow() - TTL:
        ar.status = "expired"
    return ar


async def decide(session: AsyncSession, ar_id: int, owner: User, ok: bool) -> ApprovalRequest:
    """The owner's answer. A yes runs the change right away; the staff member hears back either way."""
    if not owner.is_superadmin:
        raise PermissionDenied("Only the owner decides", code="approval_owner_only")
    ar = await get_locked(session, ar_id)
    if ar.status != "pending":
        await session.commit()
        raise BusinessRuleError("Already decided", code="approval_decided", details={"status": ar.status})
    ar.status, ar.approver_id, ar.decided_at = ("approved" if ok else "rejected"), owner.id, utcnow()
    record(session, actor_id=owner.id, action="approval.approve" if ok else "approval.reject", entity_type="approval",
           entity_id=ar.id, meta={"action": ar.action, "requester_id": ar.requester_id})
    if not ok:
        await _tell_requester(session, ar)
    await session.commit()
    if ok:
        await execute(ar.id)
        await session.refresh(ar)
    return ar


async def _tell_requester(session: AsyncSession, ar: ApprovalRequest) -> None:
    from app.modules.notifications.service import notify

    u = await session.get(User, ar.requester_id)
    if u is None:
        return
    lang = lang_of(u)
    key = {"done": "you_ok", "rejected": "you_no"}.get(ar.status, "you_fail")
    text = tr(key, lang, id=ar.id, what=what_of(ar, lang), why=ar.error or "")
    await notify(session, user_id=u.id, type=f"approval.{ar.status}", title=text,
                 params={"id": ar.id, "what": what_of(ar, lang), "why": ar.error or ""},
                 entity_type="approval", entity_id=ar.id)
    _tg(session, u, text)


CREATED = {"payment.create": ("app.modules.customers.models", "Payment"),
           "expense.create": ("app.modules.expenses.models", "Expense"),
           "transfer.create": ("app.modules.accounts.models", "AccountTransfer"),
           "account.create": ("app.modules.accounts.models", "PaymentAccount"),
           "hr.entry.create": ("app.modules.hr.models", "PayrollEntry"),
           "hr.employee.create": ("app.modules.hr.models", "Employee")}


async def execute(ar_id: int) -> None:
    """Run the approved request exactly as it was sent, as the owner who approved it."""
    import importlib

    from httpx import ASGITransport, AsyncClient

    from app.core.security import create_access_token

    async with SessionLocal() as s:
        ar = await s.get(ApprovalRequest, ar_id)
        if ar is None or ar.status != "approved":
            return
        method, path, query, body, approver = ar.method, ar.path, ar.query, ar.body, ar.approver_id
    token, _ = create_access_token(approver)
    headers = {"Authorization": f"Bearer {token}", EXEC_HEADER: f"{ar_id}.{sign(ar_id)}"}
    if body:
        headers["Content-Type"] = "application/json"
    from app.main import app

    status, data = 0, None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://cora.internal") as c:
            r = await c.request(method, path + (f"?{query}" if query else ""), content=(body or "").encode(),
                                headers=headers, timeout=60)
        status = r.status_code
        try:
            data = r.json()
        except ValueError:
            data = None
    except Exception as exc:  # noqa: BLE001 — the request is marked failed, never left hanging
        data = {"error": {"code": "internal", "message": str(exc)[:200]}}
    async with SessionLocal() as s:
        ar = await s.get(ApprovalRequest, ar_id, with_for_update=True)
        ar.result_status, ar.done_at = status, utcnow()
        if 200 <= status < 300:
            ar.status, ar.error = "done", None
            new_id = data.get("id") if isinstance(data, dict) else None
            ar.result_id = new_id if isinstance(new_id, int) else None
            if ar.result_id and ar.action in CREATED:
                mod, name = CREATED[ar.action]
                model = getattr(importlib.import_module(mod), name)
                row = await s.get(model, ar.result_id)
                if row is not None and hasattr(row, "created_by_id"):
                    row.created_by_id = ar.requester_id  # it is still the staff member's entry
                if row is not None and ar.file_key and hasattr(row, "receipt_key"):
                    row.receipt_key = ar.file_key
                    from app.modules.integrations.models import BotFile

                    f = await s.scalar(select(BotFile).where(BotFile.key == ar.file_key))
                    if f is not None:
                        f.conversation_id = f"{name.lower()}:{ar.result_id}"
        else:
            err = (data or {}).get("error") if isinstance(data, dict) else None
            ar.status = "failed"
            ar.error = ((err or {}).get("code") or f"http_{status}")[:300] if err or status else "internal"
        await _tell_requester(s, ar)
        await s.commit()


async def decide_from_telegram(session: AsyncSession, user: User, button: str) -> str:
    """'ap:ok:12' / 'ap:no:12' pressed under the request in the owner's Telegram."""
    lang = lang_of(user)
    parts = button.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        return tr("gone", lang, status="?")
    if not user.is_superadmin:
        return tr("not_owner", lang)
    ok = parts[1] == "ok"
    ar_id = int(parts[2])
    try:
        ar = await decide(session, ar_id, user, ok)
    except BusinessRuleError as exc:
        status = (exc.details or {}).get("status", "?") if isinstance(exc.details, dict) else "?"
        return tr("expired", lang) if status == "expired" else tr("gone", lang, status=STATUS_WORD.get(status, status))
    except AppError as exc:
        return tr("failed", lang, why=exc.code)
    import html

    requester = await session.get(User, ar.requester_id)
    head = html.escape(tg_text(ar, requester, lang))
    if ar.status == "done":
        return f"{head}\n\n{tr('approved', lang)}"
    if ar.status == "rejected":
        return f"{head}\n\n{tr('rejected', lang)}"
    return f"{head}\n\n{tr('failed', lang, why=ar.error or '?')}"
