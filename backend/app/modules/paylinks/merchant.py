"""The calls Payme and Click make to us while a customer pays: is this order real, take the money, cancel.

When the money is taken the payment is confirmed in Cora at once (the subscription moves, the
payment lands on its card / cash desk). The addresses to give the payment systems are shown in
Settings > Payment systems:

- Payme Merchant API (JSON-RPC 2.0):  POST /api/v1/paylinks/payme        (Basic auth "Paycom:<key>")
- Click SHOP API:                      POST /api/v1/paylinks/click/prepare and /click/complete  (md5 sign_string)

A payment that is already confirmed is never cancelled from outside: that needs a person and their password.
"""

import base64
import binascii
import hashlib
import hmac
import time
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import AppError
from app.modules.audit.service import record
from app.modules.customers import service as customers
from app.modules.customers.models import Customer, Payment
from app.modules.notifications.service import notify
from app.modules.integrations import channels
from app.modules.paylinks.models import GatewayTransaction
from app.modules.paylinks.service import tiyin

router = APIRouter(tags=["paylinks-merchant"])

PAYME_TIMEOUT_MS = 12 * 60 * 60 * 1000  # Payme: a created transaction lives 12 hours
GATEWAY_ACTOR = SimpleNamespace(id=None)  # confirmed by the payment system, not by a person


def now_ms() -> int:
    return int(time.time() * 1000)


async def _confirm(session: AsyncSession, payment: Payment, provider: str, ext_id: str) -> None:
    """The money is in: confirm the payment the way a person would, and say who did it."""
    if payment.status != "pending":
        return
    payment.provider = provider
    await customers.confirm_payment(session, GATEWAY_ACTOR, payment)  # type: ignore[arg-type]
    record(session, actor_id=None, action="payment.gateway_paid", entity=payment,
           meta={"provider": provider, "transaction": ext_id})
    customer = await session.get(Customer, payment.customer_id)
    name = customer.business_name if customer else ""
    who = {payment.created_by_id, customer.attached_user_id if customer else None} - {None}
    for uid in who:
        await notify(session, user_id=uid, type="payment.gateway_paid",
                     title=f"Оплачено через {provider}: {name}",
                     params={"name": name, "provider": provider.capitalize(), "amount": f"{payment.amount:,.0f}".replace(",", " ")},
                     entity_type="customer", entity_id=payment.customer_id, dedupe_key=f"gw:{payment.id}:{uid}")


# ======================================================================= Payme


class PaymeError(Exception):
    def __init__(self, code: int, uz: str, ru: str, en: str, data: str | None = None):
        self.code, self.message, self.data = code, {"uz": uz, "ru": ru, "en": en}, data


def _payme_auth(request: Request, key: str | None) -> bool:
    header = request.headers.get("authorization", "")
    if not key or not header.lower().startswith("basic "):
        return False
    try:
        login, _, password = base64.b64decode(header[6:].strip()).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    return login == "Paycom" and hmac.compare_digest(password.encode(), key.encode())


NOT_FOUND = (-31050, "Buyurtma topilmadi", "Заказ не найден", "Order not found")
BAD_AMOUNT = (-31001, "Summa noto'g'ri", "Неверная сумма", "Wrong amount")
NO_TX = (-31003, "Tranzaksiya topilmadi", "Транзакция не найдена", "Transaction not found")
CANT = (-31008, "Bu amalni bajarib bo'lmaydi", "Невозможно выполнить операцию", "Unable to perform the operation")


async def _payme_payment(session: AsyncSession, field: str, params: dict, lock: bool = False) -> Payment:
    account = params.get("account") or {}
    raw = account.get(field)
    try:
        pid = int(str(raw))
    except (TypeError, ValueError):
        raise PaymeError(*NOT_FOUND, data=field) from None
    payment = await session.get(Payment, pid, with_for_update=lock)
    if payment is None or payment.currency != "UZS":
        raise PaymeError(*NOT_FOUND, data=field)
    if payment.status != "pending":
        raise PaymeError(-31051, "Buyurtma to'langan yoki bekor qilingan", "Заказ уже оплачен или отменён",
                         "Order already paid or cancelled", data=field)
    try:
        amount = int(params.get("amount"))
    except (TypeError, ValueError):
        raise PaymeError(*BAD_AMOUNT) from None
    if amount != tiyin(payment.amount):
        raise PaymeError(*BAD_AMOUNT)
    return payment


def _tx_view(tx: GatewayTransaction) -> dict:
    return {"create_time": tx.create_time, "perform_time": tx.perform_time, "cancel_time": tx.cancel_time,
            "transaction": str(tx.id), "state": tx.state, "reason": tx.reason}


async def _payme_tx(session: AsyncSession, params: dict, lock: bool = True) -> GatewayTransaction:
    stmt = select(GatewayTransaction).where(GatewayTransaction.provider == "payme",
                                            GatewayTransaction.ext_id == str(params.get("id") or ""))
    tx = await session.scalar(stmt.with_for_update() if lock else stmt)
    if tx is None:
        raise PaymeError(*NO_TX)
    return tx


async def _payme(session: AsyncSession, method: str, params: dict, field: str) -> dict:
    if method == "CheckPerformTransaction":
        await _payme_payment(session, field, params)
        return {"allow": True}

    if method == "CreateTransaction":
        ext_id = str(params.get("id") or "")[:64]
        if not ext_id:
            raise PaymeError(-32600, "So'rov noto'g'ri", "Неверный запрос", "Bad request")
        tx = await session.scalar(select(GatewayTransaction).where(
            GatewayTransaction.provider == "payme", GatewayTransaction.ext_id == ext_id).with_for_update())
        if tx is not None:
            if tx.state != 1:
                raise PaymeError(*CANT)
            if now_ms() - tx.create_time > PAYME_TIMEOUT_MS:
                tx.state, tx.reason, tx.cancel_time = -1, 4, now_ms()
                await session.commit()
                raise PaymeError(*CANT)
            return {"create_time": tx.create_time, "transaction": str(tx.id), "state": tx.state}
        payment = await _payme_payment(session, field, params, lock=True)
        busy = await session.scalar(select(GatewayTransaction.id).where(
            GatewayTransaction.provider == "payme", GatewayTransaction.payment_id == payment.id,
            GatewayTransaction.state == 1))
        if busy:
            raise PaymeError(-31099, "Bu buyurtma bo'yicha boshqa to'lov kutilmoqda", "По заказу уже ожидается оплата",
                             "Another payment for this order is waiting", data=field)
        tx = GatewayTransaction(provider="payme", ext_id=ext_id, payment_id=payment.id, amount=tiyin(payment.amount),
                                state=1, ext_time=int(params.get("time") or 0) or None, create_time=now_ms())
        session.add(tx)
        await session.flush()
        return {"create_time": tx.create_time, "transaction": str(tx.id), "state": 1}

    if method == "PerformTransaction":
        tx = await _payme_tx(session, params)
        if tx.state == 2:
            return {"transaction": str(tx.id), "perform_time": tx.perform_time, "state": 2}
        if tx.state != 1:
            raise PaymeError(*CANT)
        if now_ms() - tx.create_time > PAYME_TIMEOUT_MS:
            tx.state, tx.reason, tx.cancel_time = -1, 4, now_ms()
            await session.commit()
            raise PaymeError(*CANT)
        payment = await session.get(Payment, tx.payment_id, with_for_update=True) if tx.payment_id else None
        if payment is None or payment.status != "pending":
            raise PaymeError(*CANT)
        await _confirm(session, payment, "payme", tx.ext_id)
        tx.state, tx.perform_time = 2, now_ms()
        return {"transaction": str(tx.id), "perform_time": tx.perform_time, "state": 2}

    if method == "CancelTransaction":
        tx = await _payme_tx(session, params)
        if tx.state == 1:
            tx.state, tx.cancel_time = -1, now_ms()
            try:
                tx.reason = int(params.get("reason"))
            except (TypeError, ValueError):
                tx.reason = None
        elif tx.state == 2:
            # money already counted in Cora: only a person, with their password, may take it back
            raise PaymeError(-31007, "Buyurtma bajarilgan, bekor qilib bo'lmaydi",
                             "Заказ выполнен, отмена невозможна", "Order completed, cannot cancel")
        return {"transaction": str(tx.id), "cancel_time": tx.cancel_time, "state": tx.state}

    if method == "CheckTransaction":
        return _tx_view(await _payme_tx(session, params, lock=False))

    if method == "GetStatement":
        try:
            frm, to = int(params.get("from")), int(params.get("to"))
        except (TypeError, ValueError):
            raise PaymeError(-32600, "So'rov noto'g'ri", "Неверный запрос", "Bad request") from None
        rows = (await session.scalars(select(GatewayTransaction).where(
            GatewayTransaction.provider == "payme", GatewayTransaction.create_time >= frm,
            GatewayTransaction.create_time <= to).order_by(GatewayTransaction.create_time))).all()
        return {"transactions": [{"id": t.ext_id, "time": t.ext_time or t.create_time, "amount": t.amount,
                                  "account": {field: str(t.payment_id)}, **_tx_view(t)} for t in rows]}

    if method == "ChangePassword":
        raise PaymeError(-32504, "Ruxsat yo'q", "Недостаточно привилегий", "Not allowed")

    raise PaymeError(-32601, "Usul topilmadi", "Метод не найден", "Method not found", data=method)


@router.post("/paylinks/payme", include_in_schema=False)
async def payme_endpoint(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "payme")
    cfg, keys = acc.config or {}, channels.keys(acc)
    field = (cfg.get("account_field") or "order_id").strip()
    rid = None
    try:
        body = await request.json()
        rid = body.get("id") if isinstance(body, dict) else None
    except ValueError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": {"uz": "JSON xato", "ru": "Ошибка JSON", "en": "Parse error"}}}
    if not _payme_auth(request, keys.get("key")) or not acc.enabled:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32504, "message": {
            "uz": "Ruxsat yo'q", "ru": "Недостаточно привилегий", "en": "Insufficient privileges"}}}
    method = str(body.get("method") or "")
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    try:
        result = await _payme(session, method, params, field)
        await session.commit()
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    except PaymeError as exc:
        await session.rollback()
        err = {"code": exc.code, "message": exc.message}
        if exc.data:
            err["data"] = exc.data
        return {"jsonrpc": "2.0", "id": rid, "error": err}
    except AppError as exc:
        await session.rollback()
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -31008, "message": {"uz": exc.message, "ru": exc.message, "en": exc.message}}}


# ======================================================================= Click


def _click_sign(form: dict, secret: str, complete: bool) -> str:
    parts = [form.get("click_trans_id", ""), form.get("service_id", ""), secret, form.get("merchant_trans_id", "")]
    if complete:
        parts.append(form.get("merchant_prepare_id", ""))
    parts += [form.get("amount", ""), form.get("action", ""), form.get("sign_time", "")]
    return hashlib.md5("".join(str(p) for p in parts).encode()).hexdigest()  # noqa: S324 (Click's own scheme)


def _click_out(form: dict, error: int, note: str, **extra) -> dict:
    return {"click_trans_id": form.get("click_trans_id"), "merchant_trans_id": form.get("merchant_trans_id"),
            "error": error, "error_note": note, **extra}


async def _click(request: Request, session: AsyncSession, complete: bool) -> dict:
    form = {k: str(v) for k, v in (await request.form()).items()}
    acc = await channels.account(session, "click")
    cfg, keys = acc.config or {}, channels.keys(acc)
    secret = keys.get("secret_key")
    if not acc.enabled or not secret:
        return _click_out(form, -8, "Click is not set up")
    if not hmac.compare_digest(_click_sign(form, secret, complete), form.get("sign_string", "").lower()):
        return _click_out(form, -1, "SIGN CHECK FAILED!")
    if str(cfg.get("service_id") or "") != form.get("service_id"):
        return _click_out(form, -8, "Wrong service_id")
    if form.get("action") != ("1" if complete else "0"):
        return _click_out(form, -3, "Action not found")
    try:
        pid = int(form.get("merchant_trans_id", ""))
        amount = Decimal(form.get("amount", ""))
    except (ValueError, InvalidOperation):
        return _click_out(form, -8, "Error in request from click")
    payment = await session.get(Payment, pid, with_for_update=True)
    if payment is None or payment.currency != "UZS":
        return _click_out(form, -5, "Order does not exist")
    ext_id = form.get("click_trans_id", "")[:64]

    if not complete:
        if payment.status == "confirmed":
            return _click_out(form, -4, "Already paid")
        if payment.status == "cancelled":
            return _click_out(form, -9, "Transaction cancelled")
        if amount.quantize(Decimal("0.01")) != Decimal(payment.amount).quantize(Decimal("0.01")):
            return _click_out(form, -2, "Incorrect parameter amount")
        tx = await session.scalar(select(GatewayTransaction).where(
            GatewayTransaction.provider == "click", GatewayTransaction.ext_id == ext_id))
        if tx is None:
            tx = GatewayTransaction(provider="click", ext_id=ext_id, payment_id=payment.id, amount=tiyin(payment.amount),
                                    state=1, create_time=now_ms())
            session.add(tx)
            await session.flush()
        await session.commit()
        return _click_out(form, 0, "Success", merchant_prepare_id=tx.id)

    tx = await session.scalar(select(GatewayTransaction).where(
        GatewayTransaction.provider == "click", GatewayTransaction.ext_id == ext_id).with_for_update())
    if tx is None or str(tx.id) != form.get("merchant_prepare_id") or tx.payment_id != payment.id:
        return _click_out(form, -6, "Transaction does not exist")
    if tx.state == 2:
        return _click_out(form, -4, "Already paid", merchant_confirm_id=tx.id)
    if tx.state < 0:
        return _click_out(form, -9, "Transaction cancelled")
    try:
        click_error = int(form.get("error", "0"))
    except ValueError:
        click_error = 0
    if click_error < 0:
        tx.state, tx.cancel_time, tx.reason = -1, now_ms(), click_error
        await session.commit()
        return _click_out(form, -9, "Transaction cancelled")
    if amount.quantize(Decimal("0.01")) != Decimal(payment.amount).quantize(Decimal("0.01")):
        return _click_out(form, -2, "Incorrect parameter amount")
    if payment.status != "pending":
        return _click_out(form, -4 if payment.status == "confirmed" else -9, "Order is not waiting for payment")
    await _confirm(session, payment, "click", ext_id)
    tx.state, tx.perform_time = 2, now_ms()
    await session.commit()
    return _click_out(form, 0, "Success", merchant_confirm_id=tx.id)


@router.post("/paylinks/click/prepare", include_in_schema=False)
async def click_prepare(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    return await _click(request, session, complete=False)


@router.post("/paylinks/click/complete", include_in_schema=False)
async def click_complete(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    return await _click(request, session, complete=True)
