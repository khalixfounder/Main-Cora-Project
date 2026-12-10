"""Import every model so Base.metadata knows all tables (Alembic, tests)."""

from app.core.db import Base
from app.modules.audit.models import AuditLog
from app.modules.auth.models import (
    LoginAttempt, LoginChallenge, Permission, RefreshToken, Role, RolePermission, Team, User, UserRole, UserSession,
)
from app.modules.chats.models import Avatar, StaffMessage
from app.modules.expenses.models import Expense, ExpenseCategory
from app.modules.hr.models import Absence, Employee, PayrollEntry
from app.modules.crm.models import Lead, LeadEvent, Pipeline, PipelineStage, Task
from app.modules.customers.models import Customer, CustomerContract, Payment, Subscription, Tariff, PaymentDraft
from app.modules.paylinks.models import GatewayTransaction
from app.modules.integrations.models import BotCommand, BotFile, BotMessage, IntegrationAccount, IntegrationEvent
from app.modules.notifications.models import Notification
from app.modules.settings.models import SystemSetting
from app.modules.support.models import SupportTicket
from app.modules.accounts.models import AccountTransfer, PaymentAccount
from app.modules.approvals.models import ApprovalRequest

__all__ = [
    "Base", "AuditLog", "Permission", "RefreshToken", "Role", "RolePermission", "Team", "User", "UserRole",
    "Lead", "LeadEvent", "Pipeline", "PipelineStage", "Task", "Customer", "CustomerContract", "Payment", "Subscription", "Tariff",
    "Notification", "SystemSetting", "IntegrationEvent", "BotMessage", "BotCommand", "BotFile", "SupportTicket", "IntegrationAccount", "UserSession", "LoginAttempt", "LoginChallenge",
    "StaffMessage", "Avatar", "Expense", "ExpenseCategory", "Employee", "PayrollEntry", "Absence", "PaymentAccount", "AccountTransfer", "PaymentDraft", "GatewayTransaction",
    "ApprovalRequest",
]
