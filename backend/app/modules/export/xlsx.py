"""Excel workbooks for admins: every list in Cora as a styled, filterable sheet, plus a summary.

Headers and statuses follow the downloader's language (uz / tg / ru / en). Ids are turned into
names (people, plans, installations), dates into the company's time zone, money keeps its currency.
"""

import io
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import Principal, scope_filter
from app.modules.audit.models import AuditLog
from app.modules.auth.models import Role, User, UserRole
from app.modules.crm.models import Lead, PipelineStage, Task
from app.modules.customers.models import Customer, CustomerContract, Payment, Tariff
from app.modules.support.models import SupportTicket

LANGS = ("uz", "tg", "ru", "en")
NAVY, BLUE, ZEBRA, LINE = "0D2347", "1D6FD1", "F5F8FC", "E3E8F0"

# (uz, tg, ru, en)
L: dict[str, tuple[str, str, str, str]] = {
    "summary": ("Xulosa", "Хулоса", "Сводка", "Summary"),
    "customers": ("Ustanovkalar", "Насбҳо", "Установки", "Installations"),
    "leads": ("Lidlar", "Лидҳо", "Лиды", "Leads"),
    "payments": ("To'lovlar", "Пардохтҳо", "Платежи", "Payments"),
    "tasks": ("Vazifalar", "Вазифаҳо", "Задачи", "Tasks"),
    "support": ("Muammolar", "Мушкилот", "Обращения", "Support"),
    "debtors": ("Qarzdorlar", "Қарздорон", "Должники", "Debtors"),
    "contracts": ("Shartnomalar", "Шартномаҳо", "Договоры", "Contracts"),
    "team": ("Xodimlar", "Кормандон", "Сотрудники", "Team"),
    "audit": ("Audit", "Аудит", "Аудит", "Audit"),
    "made": ("Yuklab olindi", "Боргирӣ шуд", "Выгружено", "Downloaded"),
    "by": ("Kim", "Кӣ", "Кем", "By"),
    "rows": ("qator", "сатр", "строк", "rows"),
    "total": ("Jami", "Ҳамагӣ", "Итого", "Total"),
    "sheet": ("Varaq", "Варақ", "Лист", "Sheet"),
    "count": ("Soni", "Шумора", "Количество", "Count"),
    "money": ("Tushum (tasdiqlangan)", "Даромад (тасдиқшуда)", "Поступления (подтверждённые)", "Income (confirmed)"),
    "inst_income": ("Ustanovka to'lovlari", "Пардохтҳои насб", "Оплата за установку", "Installation fees"),
    "sub_income": ("Obuna to'lovlari", "Пардохтҳои обуна", "Оплата подписки", "Subscription payments"),
    "by_status": ("Holat bo'yicha", "Аз рӯи ҳолат", "По статусу", "By status"),
    "confidential": ("Maxfiy — faqat ichki foydalanish uchun", "Махфӣ — танҳо барои истифодаи дохилӣ",
                     "Конфиденциально — только для внутреннего использования", "Confidential — internal use only"),
    # columns
    "id": ("ID", "ID", "ID", "ID"),
    "name": ("Nomi", "Ном", "Название", "Name"),
    "business": ("Biznes", "Бизнес", "Бизнес", "Business"),
    "owner": ("Egasi", "Соҳиб", "Владелец", "Owner"),
    "contact": ("Kontakt", "Тамос", "Контакт", "Contact"),
    "phone": ("Telefon", "Телефон", "Телефон", "Phone"),
    "email": ("Email", "Email", "Email", "Email"),
    "region": ("Viloyat", "Минтақа", "Регион", "Region"),
    "address": ("Manzil", "Суроға", "Адрес", "Address"),
    "product": ("Mahsulot", "Маҳсулот", "Продукт", "Product"),
    "tariff": ("Tarif", "Тариф", "Тариф", "Plan"),
    "status": ("Holat", "Ҳолат", "Статус", "Status"),
    "sub_status": ("Obuna holati", "Ҳолати обуна", "Статус подписки", "Subscription"),
    "next_pay": ("Keyingi to'lov", "Пардохти навбатӣ", "Следующий платёж", "Next payment"),
    "installed": ("O'rnatilgan", "Насб шуд", "Установлено", "Installed"),
    "installer": ("O'rnatgan", "Насбкунанда", "Установил", "Installed by"),
    "attached": ("Mas'ul", "Масъул", "Ответственный", "Responsible"),
    "install_fee": ("Ustanovka to'lovi", "Пардохти насб", "Оплата за установку", "Installation fee"),
    "currency": ("Valyuta", "Асъор", "Валюта", "Currency"),
    "contract_no": ("Shartnoma №", "Шартнома №", "Договор №", "Contract #"),
    "contract_sum": ("Shartnoma summasi", "Маблағи шартнома", "Сумма договора", "Contract amount"),
    "services": ("Xizmatlar", "Хизматҳо", "Услуги", "Services"),
    "devices": ("Qurilmalar", "Дастгоҳҳо", "Устройства", "Devices"),
    "branches": ("Filiallar", "Филиалҳо", "Филиалы", "Branches"),
    "archived": ("Arxivlangan", "Бойгонӣ", "В архиве", "Archived"),
    "created": ("Yaratilgan", "Сохта шуд", "Создано", "Created"),
    "title": ("Sarlavha", "Сарлавҳа", "Заголовок", "Title"),
    "company": ("Kompaniya", "Ширкат", "Компания", "Company"),
    "source": ("Manba", "Манбаъ", "Источник", "Source"),
    "stage": ("Bosqich", "Марҳила", "Этап", "Stage"),
    "lost": ("Rad sababi", "Сабаби рад", "Причина отказа", "Lost reason"),
    "last_touch": ("Oxirgi aloqa", "Тамоси охирин", "Последний контакт", "Last touch"),
    "installation": ("Ustanovka", "Насб", "Установка", "Installation"),
    "kind": ("Turi", "Навъ", "Тип", "Type"),
    "amount": ("Summa", "Маблағ", "Сумма", "Amount"),
    "provider": ("Usul", "Усул", "Способ", "Method"),
    "months": ("Oy", "Моҳ", "Мес.", "Months"),
    "bonus": ("Bonus oy", "Моҳи бонус", "Бонус мес.", "Bonus months"),
    "paid_at": ("To'langan", "Пардохт шуд", "Оплачено", "Paid"),
    "confirmed_by": ("Tasdiqlagan", "Тасдиқкунанда", "Подтвердил", "Confirmed by"),
    "note": ("Izoh", "Шарҳ", "Комментарий", "Note"),
    "due": ("Muddat", "Мӯҳлат", "Срок", "Due"),
    "set_by": ("Kim berdi", "Кӣ дод", "Поставил", "Set by"),
    "done_by": ("Kim bajardi", "Кӣ иҷро кард", "Выполнил", "Done by"),
    "done_at": ("Bajarilgan", "Иҷро шуд", "Выполнено", "Done"),
    "result": ("Natija", "Натиҷа", "Результат", "Result"),
    "lead": ("Lid", "Лид", "Лид", "Lead"),
    "problem": ("Muammo", "Мушкилот", "Проблема", "Problem"),
    "channel": ("Kanal", "Канал", "Канал", "Channel"),
    "resolved": ("Hal qilingan", "Ҳал шуд", "Решено", "Resolved"),
    "days_over": ("Kechikish, kun", "Таъхир, рӯз", "Просрочка, дн.", "Days overdue"),
    "expected": ("Kutilgan summa", "Маблағи интизорӣ", "Ожидаемая сумма", "Expected"),
    "signed": ("Imzolangan", "Имзо шуд", "Подписан", "Signed"),
    "file": ("Fayl", "Файл", "Файл", "File"),
    "roles": ("Rollar", "Нақшҳо", "Роли", "Roles"),
    "active": ("Faol", "Фаъол", "Активен", "Active"),
    "superadmin": ("Superadmin", "Суперадмин", "Суперадмин", "Superadmin"),
    "tg": ("Telegram ulangan", "Telegram пайваст", "Telegram привязан", "Telegram linked"),
    "twofa": ("Telegram kodi", "Рамзи Telegram", "Код Telegram", "Telegram code"),
    "last_login": ("Oxirgi kirish", "Воридшавии охирин", "Последний вход", "Last sign-in"),
    "time": ("Vaqt", "Вақт", "Время", "Time"),
    "actor": ("Xodim", "Корманд", "Сотрудник", "User"),
    "action": ("Amal", "Амал", "Действие", "Action"),
    "object": ("Obyekt", "Объект", "Объект", "Object"),
    "details": ("Tafsilot", "Тафсилот", "Подробности", "Details"),
    "yes": ("Ha", "Ҳа", "Да", "Yes"),
    "no": ("Yo'q", "Не", "Нет", "No"),
}

VALUES: dict[str, tuple[str, str, str, str]] = {
    "trial": ("Demo", "Демо", "Демо", "Trial"), "active": ("Faol", "Фаъол", "Активна", "Active"),
    "overdue": ("Muddati o'tgan", "Мӯҳлат гузашт", "Просрочена", "Overdue"),
    "blocked": ("Bloklangan", "Баста", "Заблокирована", "Blocked"), "new": ("Yangi", "Нав", "Новая", "New"),
    "suspended": ("To'xtatilgan", "Боздошта", "Приостановлена", "Suspended"),
    "pending": ("Kutilmoqda", "Дар интизор", "Ожидает", "Pending"),
    "confirmed": ("Tasdiqlangan", "Тасдиқ шуд", "Подтверждён", "Confirmed"),
    "cancelled": ("Bekor qilingan", "Бекор шуд", "Отменён", "Cancelled"),
    "subscription": ("Obuna", "Обуна", "Подписка", "Subscription"),
    "installation": ("Ustanovka", "Насб", "Установка", "Installation"),
    "open": ("Ochiq", "Кушода", "Открыта", "Open"), "done": ("Bajarilgan", "Иҷро шуд", "Выполнена", "Done"),
    "in_progress": ("Jarayonda", "Дар ҷараён", "В работе", "In progress"),
    "resolved": ("Hal qilingan", "Ҳал шуд", "Решено", "Resolved"),
    "won": ("Sotildi", "Фурӯхта шуд", "Продано", "Won"), "lost": ("Rad", "Рад", "Отказ", "Lost"),
    "manual": ("Qo'lda", "Дастӣ", "Вручную", "Manual"),
}
# service codes that are not products: a product called "Support" stays as typed
SERVICE_ONLY = {"setup", "training", "migration", "hardware", "support", "integration"}
STATUS_FILL = {"active": "E7F8F0", "confirmed": "E7F8F0", "done": "E7F8F0", "resolved": "E7F8F0", "won": "E7F8F0",
               "trial": "EEF4FD", "pending": "FFF5E0", "overdue": "FFF1E6", "in_progress": "FFF5E0",
               "blocked": "FDECEC", "cancelled": "F1F3F6", "lost": "FDECEC", "suspended": "F1F3F6"}

SERVICE_NAMES = {
    "erp": ("ERP (to'liq)", "ERP (пурра)", "ERP (полный)", "ERP (full)"),
    "pos": ("POS (to'liq)", "POS (пурра)", "POS (полный)", "POS (full)"), "bione": "BiOne", "crm": "CRM",
    "production": ("Ishlab chiqarish", "Истеҳсолот", "Производство", "Production"),
    "distribution": ("Distribyutsiya", "Дистрибютсия", "Дистрибуция", "Distribution"),
    "logistics": ("Logistika", "Логистика", "Логистика", "Logistics"),
    "warehouse": ("Ombor", "Анбор", "Склад", "Warehouse"), "hr": ("HR (xodimlar)", "HR (кадрҳо)", "HR (кадры)", "HR"),
    "setup": ("O'rnatish va sozlash", "Насб ва танзим", "Установка и настройка", "Installation & setup"),
    "training": ("Xodimlarni o'qitish", "Омӯзиши кормандон", "Обучение сотрудников", "Staff training"),
    "migration": ("Ma'lumot ko'chirish", "Интиқоли маълумот", "Перенос данных", "Data migration"),
    "hardware": ("Uskunalar", "Таҷҳизот", "Оборудование", "Hardware"),
    "support": ("Texnik yordam", "Дастгирии техникӣ", "Техподдержка", "Tech support"),
    "integration": ("Integratsiya", "Интегратсия", "Интеграция", "Integration"),
}


class Book:
    def __init__(self, lang: str, who: str):
        self.i = LANGS.index(lang) if lang in LANGS else 2
        self.who = who
        self.tz = ZoneInfo(get_settings().timezone)
        self.now = datetime.now(self.tz)
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.counts: list[tuple[str, int]] = []
        self.wb.properties.creator = "CORA"
        self.wb.properties.title = "CORA export"

    def t(self, key: str) -> str:
        return L[key][self.i] if key in L else key

    def v(self, value: str | None) -> str:
        if value is None:
            return ""
        return VALUES[value][self.i] if value in VALUES else value

    def service(self, code: str) -> str:
        n = SERVICE_NAMES.get(code)
        if n is None:
            return code
        return n if isinstance(n, str) else n[self.i]

    def product(self, name: str | None) -> str:
        """A product from settings in the book's language ("Production" -> "Ishlab chiqarish")."""
        if not name:
            return ""
        n = SERVICE_NAMES.get(name.strip().lower())
        if n is None or name.strip().lower() in SERVICE_ONLY:
            return name
        return n if isinstance(n, str) else n[self.i]

    def dt(self, value: datetime | None):
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(self.tz)
        return value.replace(tzinfo=None)

    def sheet(self, key: str, columns: list[tuple[str, str, int]], rows: list[list], money_totals: tuple[int, int] | None = None):
        """columns: (label key, kind, width) where kind is text | money | date | datetime | int | status | bool."""
        ws = self.wb.create_sheet(self.t(key)[:31])
        n = len(columns)
        last = get_column_letter(n)
        ws.sheet_view.showGridLines = False
        ws.merge_cells(f"A1:{last}1")
        ws["A1"] = f"CORA · {self.t(key)}"
        ws["A1"].font = Font(size=16, bold=True, color="FFFFFF")
        ws["A1"].fill = PatternFill("solid", fgColor=NAVY)
        ws["A1"].alignment = Alignment(vertical="center", indent=1)
        ws.row_dimensions[1].height = 34
        ws.merge_cells(f"A2:{last}2")
        ws["A2"] = (f"{self.t('made')}: {self.now:%d.%m.%Y %H:%M} · {self.t('by')}: {self.who} · "
                    f"{len(rows)} {self.t('rows')} · {self.t('confidential')}")
        ws["A2"].font = Font(size=10, italic=True, color="5B6B82")
        ws["A2"].alignment = Alignment(indent=1)
        ws.row_dimensions[2].height = 20
        head = 4
        thin = Side(style="thin", color=LINE)
        for c, (label, kind, width) in enumerate(columns, 1):
            cell = ws.cell(row=head, column=c, value=self.t(label))
            cell.font = Font(bold=True, color="FFFFFF", size=11)
            cell.fill = PatternFill("solid", fgColor=BLUE)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(bottom=thin, right=Side(style="thin", color="3B82E0"))
            ws.column_dimensions[get_column_letter(c)].width = width
        ws.row_dimensions[head].height = 30
        for r, row in enumerate(rows, head + 1):
            zebra = PatternFill("solid", fgColor=ZEBRA) if (r - head) % 2 == 0 else None
            for c, (value, (_, kind, _w)) in enumerate(zip(row, columns), 1):
                if kind == "status":
                    raw = value
                    value = self.v(value)
                elif kind == "bool":
                    value = self.t("yes") if value else (self.t("no") if value is not None else "")
                elif kind in ("date", "datetime") and isinstance(value, datetime):
                    value = self.dt(value)
                elif kind == "money" and value is not None:
                    value = float(value) if isinstance(value, Decimal) else value
                cell = ws.cell(row=r, column=c, value=value)
                cell.border = Border(bottom=thin)
                cell.alignment = Alignment(vertical="top", wrap_text=kind == "text")
                if zebra:
                    cell.fill = zebra
                if kind == "money":
                    cell.number_format = '#,##0.00'
                elif kind == "datetime":
                    cell.number_format = "dd.mm.yyyy hh:mm"
                elif kind == "date":
                    cell.number_format = "dd.mm.yyyy"
                elif kind == "int":
                    cell.number_format = "0"
                    cell.alignment = Alignment(horizontal="center", vertical="top")
                elif kind == "status" and raw in STATUS_FILL:
                    cell.fill = PatternFill("solid", fgColor=STATUS_FILL[raw])
                    cell.font = Font(bold=True, color="1F2A3D")
                    cell.alignment = Alignment(horizontal="center", vertical="top")
        end = head + len(rows)
        ws.freeze_panes = ws.cell(row=head + 1, column=2)
        ws.auto_filter.ref = f"A{head}:{last}{max(end, head)}"
        if money_totals and rows:
            # totals per currency under the table: (amount column, currency column), 1-based
            mc, cc = money_totals
            sums: dict[str, float] = {}
            for row in rows:
                if row[mc - 1] is not None and row[cc - 1]:
                    sums[row[cc - 1]] = sums.get(row[cc - 1], 0) + float(row[mc - 1])
            r = end + 2
            for cur, total in sorted(sums.items()):
                ws.cell(row=r, column=mc - 1 if mc > 1 else mc, value=f"{self.t('total')} · {cur}").font = Font(bold=True)
                cell = ws.cell(row=r, column=mc, value=total)
                cell.number_format = '#,##0.00'
                cell.font = Font(bold=True, color=NAVY)
                cell.fill = PatternFill("solid", fgColor="EEF4FD")
                r += 1
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = f"{head}:{head}"
        self.counts.append((self.t(key), len(rows)))
        return ws

    def summary(self, blocks: list[tuple[str, list[tuple[str, object]]]]):
        ws = self.wb.create_sheet(self.t("summary"), 0)
        ws.sheet_view.showGridLines = False
        ws.column_dimensions["A"].width = 38
        ws.column_dimensions["B"].width = 22
        ws.column_dimensions["C"].width = 14
        ws.merge_cells("A1:C1")
        ws["A1"] = "CORA"
        ws["A1"].font = Font(size=22, bold=True, color="FFFFFF")
        ws["A1"].fill = PatternFill("solid", fgColor=NAVY)
        ws["A1"].alignment = Alignment(vertical="center", indent=1)
        ws.row_dimensions[1].height = 44
        ws.merge_cells("A2:C2")
        ws["A2"] = f"{self.t('made')}: {self.now:%d.%m.%Y %H:%M} · {self.t('by')}: {self.who}"
        ws["A2"].font = Font(size=10, italic=True, color="5B6B82")
        ws.merge_cells("A3:C3")
        ws["A3"] = self.t("confidential")
        ws["A3"].font = Font(size=10, bold=True, color="B42318")
        r = 5
        blocks = [(self.t("sheet"), [(name, n) for name, n in self.counts])] + blocks
        for title, items in blocks:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
            c = ws.cell(row=r, column=1, value=title)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=BLUE)
            c.alignment = Alignment(indent=1)
            r += 1
            for i, (label, value) in enumerate(items):
                a = ws.cell(row=r, column=1, value=label)
                b = ws.cell(row=r, column=2, value=float(value) if isinstance(value, Decimal) else value)
                a.alignment = Alignment(indent=1)
                b.font = Font(bold=True, color=NAVY)
                if isinstance(value, (float, Decimal)):
                    b.number_format = '#,##0.00'
                if i % 2:
                    a.fill = b.fill = PatternFill("solid", fgColor=ZEBRA)
                r += 1
            r += 1
        return ws

    def bytes(self) -> bytes:
        buf = io.BytesIO()
        self.wb.save(buf)
        return buf.getvalue()


# ------------------------------------------------------------------ data
async def _names(session: AsyncSession) -> dict[int, str]:
    return dict((await session.execute(select(User.id, User.full_name))).all())


def _scoped(p: Principal, perm: str, *cols):
    return scope_filter(p, perm, *cols)


async def build(session: AsyncSession, principal: Principal, entities: list[str]) -> tuple[bytes, dict[str, int]]:
    user = principal.user
    book = Book(user.language or "ru", user.full_name)
    people = await _names(session)
    name = lambda i: people.get(i, "") if i else ""  # noqa: E731
    tariffs = dict((await session.execute(select(Tariff.id, Tariff.name))).all())
    customers_all = dict((await session.execute(select(Customer.id, Customer.business_name))).all())
    stats: dict[str, int] = {}
    blocks: list[tuple[str, list[tuple[str, object]]]] = []
    allowed = lambda perm: principal.has(perm)  # noqa: E731

    if "customers" in entities and allowed("customers.view"):
        rows = (await session.scalars(select(Customer).where(
            _scoped(principal, "customers.view", Customer.attached_user_id, Customer.region)).order_by(Customer.id))).all()
        contracts = {}
        for c in (await session.scalars(select(CustomerContract).order_by(CustomerContract.id))).all():
            contracts[c.customer_id] = c  # the latest one wins
        data = []
        by_status: dict[str, int] = {}
        for c in rows:
            k = contracts.get(c.id)
            by_status[c.subscription_status] = by_status.get(c.subscription_status, 0) + 1
            data.append([c.id, c.business_name, c.owner_name, c.phone, c.region, c.address, book.product(c.product),
                         tariffs.get(c.tariff_id, ""), c.subscription_status, c.next_payment_at, c.installed_at,
                         name(c.installed_by_id), name(c.attached_user_id), c.install_fee, c.install_fee_currency,
                         k.number if k else None, k.amount if k else None, k.currency if k else None,
                         ", ".join(book.service(x) for x in (k.services if k else [])), c.devices_count,
                         c.branches_count, c.archived_at, c.created_at])
        book.sheet("customers", [
            ("id", "int", 7), ("business", "text", 28), ("owner", "text", 20), ("phone", "text", 16),
            ("region", "text", 14), ("address", "text", 24), ("product", "text", 12), ("tariff", "text", 16),
            ("sub_status", "status", 15), ("next_pay", "date", 14), ("installed", "date", 13),
            ("installer", "text", 18), ("attached", "text", 18), ("install_fee", "money", 15), ("currency", "text", 9),
            ("contract_no", "text", 14), ("contract_sum", "money", 15), ("currency", "text", 9),
            ("services", "text", 30), ("devices", "int", 10), ("branches", "int", 10), ("archived", "date", 13),
            ("created", "datetime", 16)], data, money_totals=(14, 15))
        stats["customers"] = len(data)
        blocks.append((f"{book.t('customers')} · {book.t('by_status')}",
                       [(book.v(k), n) for k, n in sorted(by_status.items())]))

    if "leads" in entities and allowed("leads.view"):
        stages = dict((await session.execute(select(PipelineStage.id, PipelineStage.name))).all())
        rows = (await session.scalars(select(Lead).where(
            _scoped(principal, "leads.view", Lead.responsible_id, Lead.region)).order_by(Lead.id))).all()
        data = [[x.id, x.title, x.contact_name, x.phone, x.email, x.company, x.source, x.region, book.product(x.product_interest),
                 stages.get(x.stage_id, ""), x.status, x.lost_reason, name(x.responsible_id), name(x.created_by_id),
                 customers_all.get(x.customer_id, "") if x.customer_id else "", x.last_touch_at, x.archived_at,
                 x.created_at] for x in rows]
        book.sheet("leads", [
            ("id", "int", 7), ("title", "text", 26), ("contact", "text", 18), ("phone", "text", 16), ("email", "text", 20),
            ("company", "text", 18), ("source", "text", 12), ("region", "text", 14), ("product", "text", 12),
            ("stage", "text", 16), ("status", "status", 12), ("lost", "text", 18), ("attached", "text", 18),
            ("created", "text", 16), ("installation", "text", 22), ("last_touch", "datetime", 16),
            ("archived", "date", 13), ("created", "datetime", 16)], data)
        stats["leads"] = len(data)
        by: dict[str, int] = {}
        for x in rows:
            by[x.status] = by.get(x.status, 0) + 1
        blocks.append((f"{book.t('leads')} · {book.t('by_status')}", [(book.v(k), n) for k, n in sorted(by.items())]))

    if "payments" in entities and allowed("payments.view"):
        q = (select(Payment).join(Customer, Customer.id == Payment.customer_id)
             .where(_scoped(principal, "payments.view", Customer.attached_user_id, Customer.region)).order_by(Payment.id))
        rows = (await session.scalars(q)).all()
        data = [[p.id, p.paid_at or p.created_at, customers_all.get(p.customer_id, ""), p.kind, p.amount, p.currency,
                 p.status, p.provider, p.months, p.bonus_months or None, tariffs.get(p.tariff_id, ""), name(p.confirmed_by_id),
                 name(p.created_by_id), p.note] for p in rows]
        book.sheet("payments", [
            ("id", "int", 7), ("paid_at", "datetime", 16), ("installation", "text", 26), ("kind", "status", 13),
            ("amount", "money", 15), ("currency", "text", 9), ("status", "status", 14), ("provider", "status", 11),
            ("months", "int", 8), ("bonus", "int", 9), ("tariff", "text", 16), ("confirmed_by", "text", 18), ("created", "text", 18),
            ("note", "text", 28)], data, money_totals=(5, 6))
        stats["payments"] = len(data)
        inst: dict[str, Decimal] = {}
        sub: dict[str, Decimal] = {}
        for p in rows:
            if p.status == "confirmed":
                bucket = inst if p.kind == "installation" else sub
                bucket[p.currency] = bucket.get(p.currency, Decimal(0)) + p.amount
        blocks.append((book.t("money"), [(f"{book.t('sub_income')} · {c}", v) for c, v in sorted(sub.items())]
                       + [(f"{book.t('inst_income')} · {c}", v) for c, v in sorted(inst.items())]))

    if "debtors" in entities and allowed("customers.view"):
        rows = (await session.scalars(select(Customer).where(
            _scoped(principal, "customers.view", Customer.attached_user_id, Customer.region),
            Customer.archived_at.is_(None), Customer.subscription_status.in_(("overdue", "blocked")))
            .order_by(Customer.next_payment_at))).all()
        today = book.now
        data = [[c.id, c.business_name, c.owner_name, c.phone, tariffs.get(c.tariff_id, ""), c.subscription_status,
                 c.next_payment_at, max(0, (today - c.next_payment_at.astimezone(book.tz)).days) if c.next_payment_at else None,
                 name(c.attached_user_id)] for c in rows]
        book.sheet("debtors", [
            ("id", "int", 7), ("business", "text", 28), ("owner", "text", 20), ("phone", "text", 16),
            ("tariff", "text", 16), ("sub_status", "status", 15), ("next_pay", "date", 14), ("days_over", "int", 12),
            ("attached", "text", 18)], data)
        stats["debtors"] = len(data)

    if "contracts" in entities and allowed("customers.view"):
        ids = set((await session.scalars(select(Customer.id).where(
            _scoped(principal, "customers.view", Customer.attached_user_id, Customer.region)))).all())
        rows = [c for c in (await session.scalars(select(CustomerContract).order_by(CustomerContract.id))).all()
                if c.customer_id in ids]
        data = [[c.id, customers_all.get(c.customer_id, ""), c.number, c.signed_at, c.amount, c.currency,
                 ", ".join(book.service(x) for x in c.services or []), c.notes, c.file_name, name(c.created_by_id),
                 c.created_at] for c in rows]
        book.sheet("contracts", [
            ("id", "int", 7), ("installation", "text", 26), ("contract_no", "text", 14), ("signed", "date", 13),
            ("contract_sum", "money", 16), ("currency", "text", 9), ("services", "text", 34), ("note", "text", 28),
            ("file", "text", 22), ("created", "text", 18), ("created", "datetime", 16)], data, money_totals=(5, 6))
        stats["contracts"] = len(data)

    if "tasks" in entities and allowed("tasks.view"):
        leads_all = dict((await session.execute(select(Lead.id, Lead.title))).all())
        rows = (await session.scalars(select(Task).where(
            _scoped(principal, "tasks.view", Task.responsible_id)).order_by(Task.id))).all()
        data = [[x.id, x.title, x.description, x.status, x.due_at, name(x.responsible_id), name(x.created_by_id),
                 name(x.completed_by_id), x.completed_at, x.result, leads_all.get(x.lead_id, "") if x.lead_id else "",
                 customers_all.get(x.customer_id, "") if x.customer_id else "", x.created_at] for x in rows]
        book.sheet("tasks", [
            ("id", "int", 7), ("title", "text", 28), ("details", "text", 30), ("status", "status", 13),
            ("due", "datetime", 16), ("attached", "text", 18), ("set_by", "text", 18), ("done_by", "text", 18),
            ("done_at", "datetime", 16), ("result", "text", 28), ("lead", "text", 20), ("installation", "text", 20),
            ("created", "datetime", 16)], data)
        stats["tasks"] = len(data)

    if "support" in entities and allowed("support.view"):
        rows = (await session.scalars(select(SupportTicket).where(
            _scoped(principal, "support.view", SupportTicket.responsible_id)).order_by(SupportTicket.id))).all()
        data = [[x.id, x.title, x.contact_name, x.phone, x.channel or x.source, x.problem, x.status,
                 name(x.responsible_id), customers_all.get(x.customer_id, "") if x.customer_id else "",
                 x.created_at, x.resolved_at] for x in rows]
        book.sheet("support", [
            ("id", "int", 7), ("title", "text", 24), ("contact", "text", 18), ("phone", "text", 16),
            ("channel", "text", 12), ("problem", "text", 40), ("status", "status", 13), ("attached", "text", 18),
            ("installation", "text", 20), ("created", "datetime", 16), ("resolved", "datetime", 16)], data)
        stats["support"] = len(data)

    if "team" in entities and allowed("users.view"):
        role_names = {}
        for uid, rname in (await session.execute(select(UserRole.user_id, Role.name).join(Role, Role.id == UserRole.role_id))).all():
            role_names.setdefault(uid, []).append(rname)
        rows = (await session.scalars(select(User).order_by(User.id))).all()
        data = [[u.id, u.full_name, u.email, u.phone, ", ".join(role_names.get(u.id, [])), u.is_superadmin,
                 u.is_active, bool(u.tg_id), u.twofa_enabled, u.last_login_at, u.created_at] for u in rows]
        book.sheet("team", [
            ("id", "int", 7), ("name", "text", 24), ("email", "text", 24), ("phone", "text", 16), ("roles", "text", 24),
            ("superadmin", "bool", 12), ("active", "bool", 9), ("tg", "bool", 12), ("twofa", "bool", 12),
            ("last_login", "datetime", 16), ("created", "datetime", 16)], data)
        stats["team"] = len(data)

    if "audit" in entities and allowed("audit.view"):
        rows = (await session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(20000))).all()

        def details(a: AuditLog) -> str:
            parts = []
            for k, v in (a.meta or {}).items():
                if v not in (None, "", [], {}):
                    parts.append(f"{k}: {v}")
            if a.after and a.before:
                for k in a.after:
                    if a.before.get(k) != a.after.get(k):
                        parts.append(f"{k}: {a.before.get(k)} → {a.after.get(k)}")
            return "; ".join(parts)[:1000]

        data = [[a.id, a.created_at, name(a.actor_id), a.action,
                 f"{a.entity_type or ''} #{a.entity_id}" if a.entity_id else (a.entity_type or ""), details(a)] for a in rows]
        book.sheet("audit", [("id", "int", 8), ("time", "datetime", 17), ("actor", "text", 20), ("action", "text", 24),
                             ("object", "text", 20), ("details", "text", 70)], data)
        stats["audit"] = len(data)

    book.summary(blocks)
    return book.bytes(), stats
