"""The first message every new employee finds in the team chat: a welcome from the founder."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import Role, User
from app.modules.chats.models import StaffMessage

# Seeded roles, named in the employee's language (custom roles keep the name they were given).
ROLE_NAMES = {
    "admin": {"uz": "Admin", "tg": "Админ", "ru": "Админ", "en": "Admin"},
    "manager": {"uz": "Rahbar", "tg": "Роҳбар", "ru": "Руководитель", "en": "Manager"},
    "sales": {"uz": "Sotuv menejeri", "tg": "Менеҷери фурӯш", "ru": "Менеджер продаж", "en": "Sales manager"},
    "call_operator": {"uz": "Call-operator", "tg": "Колл-оператор", "ru": "Колл-оператор", "en": "Call operator"},
    "support": {"uz": "Qo'llab-quvvatlash", "tg": "Дастгирӣ", "ru": "Поддержка", "en": "Support"},
    "finance": {"uz": "Moliyachi / kassir", "tg": "Молиячӣ / кассир", "ru": "Финансист / кассир", "en": "Finance / cashier"},
    "viewer": {"uz": "Kuzatuvchi", "tg": "Нозир", "ru": "Наблюдатель", "en": "Viewer"},
}
EMPLOYEE = {"uz": "xodim", "tg": "корманд", "ru": "сотрудник", "en": "employee"}

WELCOME = {
    "uz": ("Assalomu alaykum, {name}! 👋\n\nSiz CORA kompaniyasiga «{role}» lavozimiga qabul qilindingiz. "
           "Jamoamizga xush kelibsiz!\n\nCORA asoschisi — {founder}. Qandaydir savollaringiz yoki "
           "takliflaringiz bo'lsa, shu yerga yozishingiz mumkin."),
    "tg": ("Ассалому алайкум, {name}! 👋\n\nШумо ба ширкати CORA ба вазифаи «{role}» қабул шудед. "
           "Ба дастаи мо хуш омадед!\n\nАсосгузори CORA — {founder}. Агар савол ё пешниҳод дошта бошед, "
           "метавонед ҳамин ҷо нависед."),
    "ru": ("Ассаламу алейкум, {name}! 👋\n\nВы приняты в компанию CORA на должность «{role}». "
           "Добро пожаловать в команду!\n\nОснователь CORA — {founder}. Если у вас есть вопросы или "
           "предложения, пишите сюда."),
    "en": ("Assalamu alaykum, {name}! 👋\n\nYou have joined CORA as «{role}». Welcome to the team!\n\n"
           "CORA's founder is {founder}. If you have any questions or ideas, you can write here."),
}


async def welcome_new_employee(session: AsyncSession, user: User, role_ids: list[int]) -> StaffMessage | None:
    """Sent from the founder (the first superadmin) to the new person's team chat."""
    founder = await session.scalar(
        select(User).where(User.is_superadmin.is_(True), User.is_active.is_(True), User.id != user.id)
        .order_by(User.id).limit(1))
    if founder is None:
        return None
    lang = user.language if user.language in WELCOME else "uz"
    roles = (await session.scalars(select(Role).where(Role.id.in_(role_ids or [0])).order_by(Role.id))).all()
    names = [ROLE_NAMES.get(r.code, {}).get(lang, r.name) for r in roles]
    role = ", ".join(names) if names else EMPLOYEE[lang]
    text = WELCOME[lang].format(name=user.full_name, role=role, founder=founder.full_name)
    msg = StaffMessage(sender_id=founder.id, recipient_id=user.id, text=text)
    session.add(msg)
    return msg
