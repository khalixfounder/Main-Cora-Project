export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export type User = {
  id: number;
  full_name: string;
  email: string | null;
  phone: string | null;
  is_active: boolean;
  is_superadmin: boolean;
  team_id: number | null;
  region: string | null;
  tg_id: number | null;
  language: string;
  last_login_at: string | null;
  created_at: string;
  role_ids?: number[];
};

export type Me = { user: User; permissions: Record<string, string[]>; session_id?: string | null; security_warning?: string | null };

export type Grant = { code: string; scope: string; conditions?: Record<string, unknown> };
export type Role = {
  id: number;
  code: string;
  name: string;
  description: string | null;
  permissions: Grant[];
  user_count: number;
};
export type Permission = { code: string; module: string; description: string };

export type Tariff = {
  id: number;
  name: string;
  product: string | null;
  months: number;
  bonus_months: number;
  price: string;
  currency: string;
  prices: Record<string, string>;
  is_trial: boolean;
  trial_days: number | null;
  is_active: boolean;
  position: number;
};

export type SubStatus = "trial" | "active" | "overdue" | "blocked";
export type CustStatus = "new" | "active" | "suspended" | "blocked";

export type Customer = {
  id: number;
  business_name: string;
  owner_name: string | null;
  phone: string | null;
  email: string | null;
  region: string | null;
  address: string | null;
  business_type: string | null;
  product: string | null;
  tariff_id: number | null;
  currency: string;
  attached_user_id: number | null;
  status: CustStatus;
  subscription_status: SubStatus;
  next_payment_at: string | null;
  blocked_at: string | null;
  notes: string | null;
  tg_id: number | null;
  bito_id: string | null;
  installed_at: string | null;
  installed_by_id: number | null;
  devices_count: number | null;
  users_count?: number | null;
  branches_count: number | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  install_fee: string | null;
  install_fee_currency: string | null;
};

export type Subscription = {
  id: number;
  customer_id: number;
  tariff_id: number | null;
  payment_id: number | null;
  starts_at: string;
  ends_at: string;
  months: number;
  bonus_months?: number;
  amount: string;
  currency: string;
  is_trial: boolean;
};

export type Payment = {
  id: number;
  customer_id: number;
  tariff_id: number | null;
  months: number | null;
  bonus_months?: number;
  amount: string;
  currency: string;
  provider: string;
  account_id?: number | null;
  receipt?: string | null;
  status: "pending" | "confirmed" | "cancelled";
  payment_url: string | null;
  paid_at: string | null;
  confirmed_by_id: number | null;
  confirmed_at: string | null;
  note: string | null;
  created_by_id: number | null;
  created_at: string;
  customer_name?: string | null;
  kind?: "subscription" | "installation";
};

export type Debtor = {
  customer: Customer;
  /** Days past the due date; in the "soon" view negative = days left. */
  days_overdue: number;
  expected_amount: string | null;
  currency: string | null;
  tariff_name: string | null;
  last_payment: { amount: string; currency: string; paid_at: string | null } | null;
  pending: { count: number; amount: string; currency: string } | null;
};

export type Stage = { id: number; pipeline_id: number; name: string; position: number; kind: "open" | "won" | "lost"; color: string | null };
export type Pipeline = { id: number; name: string; position: number; is_default: boolean; archived_at: string | null; stages: Stage[] };

export type Lead = {
  id: number;
  title: string;
  contact_name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  source: string;
  region: string | null;
  product_interest: string | null;
  pipeline_id: number;
  stage_id: number;
  status: "open" | "won" | "lost";
  lost_reason: string | null;
  responsible_id: number;
  customer_id: number | null;
  last_touch_at: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  origin_tag?: string | null;
  external_source?: string | null;
  extra?: { bot?: BotInfo } & Record<string, unknown>;
};

export type BotInfo = {
  conversation_id?: number | string;
  conversation_url?: string | null;
  tier?: string | null;
  score?: number | null;
  package?: string | null;
  budget_usd?: string | null;
  budget_exact_usd?: number | null;
  modules?: string[];
  tags?: string[];
  pains?: string[];
  goal?: string | null;
  urgency?: string | null;
  branches?: number | null;
  employees?: number | null;
  current_system?: string | null;
  annual_loss?: string | null;
  demo?: string | null;
  language?: string | null;
  channel?: string | null;
  manager?: string | null;
  warehouses?: number | null;
  sku_count?: number | string | null;
  decision_maker?: string | null;
  maturity?: number | null;
  psycho?: string | null;
  rating?: number | null;
  rating_reason?: string | null;
  rated_staff?: string | null;
  base_gain?: string | null;
  sector?: string | null;
  city?: string | null;
  instagram?: string | null;
  lead_status?: string | null;
  kind?: string | null;
};

export type BotFile = { url: string; kind: string; name: string | null; mime: string; size: number };
export type BotMessage = {
  id: number; role: string; text: string; sent_at: string; author?: string | null; file?: BotFile | null;
  /** team chat: who wrote it from the reader's side, and whether the colleague opened it */
  who?: "client" | "staff"; seen?: boolean;
};

export type ChatItem = {
  conversation_id: string;
  customer_id?: number | null;
  avatar?: string | null;
  name: string;
  phone: string | null;
  channel: string | null;
  language: string | null;
  last_text: string;
  last_role: string;
  last_at: string;
  last_file: boolean;
  first_at: string;
  count: number;
  media: number;
  responsible_id: number | null;
  ticket: { id: number; status: TicketStatus; problem: string | null } | null;
  problems?: { id: number; status: TicketStatus; title: string; problem: string | null; created_at: string; resolved_at: string | null; same_chat: boolean }[];
  lead: { id: number; status: string; stage: string | null } | null;
  rating: number | null;
  staff: string[];
  can_write?: boolean;
};

export type TicketStatus = "open" | "in_progress" | "resolved" | "closed";

export type SupportTicket = {
  id: number;
  conversation_id: string;
  title: string;
  contact_name: string | null;
  phone: string | null;
  channel: string | null;
  problem: string | null;
  status: TicketStatus;
  responsible_id: number | null;
  customer_id: number | null;
  customer_name: string | null;
  manager_name: string | null;
  conversation_url: string | null;
  extra: { bot?: BotInfo };
  resolved_at: string | null;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
};

export type LeadEvent = { id: number; lead_id: number; type: string; actor_id: number | null; payload: Record<string, any>; created_at: string };

export type Board = { pipeline: Pipeline; columns: { stage: Stage; total: number; leads: Lead[] }[] };

export type Task = {
  id: number;
  title: string;
  description: string | null;
  due_at: string | null;
  responsible_id: number;
  lead_id: number | null;
  customer_id: number | null;
  status: "open" | "done" | "cancelled";
  recurrence: "none" | "daily" | "weekly" | "monthly";
  completed_at: string | null;
  created_at: string;
  created_by_id?: number | null;
  completed_by_id?: number | null;
  result?: string | null;
  lead_title?: string | null;
  customer_name?: string | null;
};

export type Notification = {
  id: number;
  type: string;
  title: string;
  body: string | null;
  entity_type: string | null;
  entity_id: number | null;
  params?: Record<string, string | number | null> | null;
  read_at: string | null;
  created_at: string;
};

export type AuditRow = {
  id: number;
  actor_id: number | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  meta: Record<string, unknown>;
  created_at: string;
};

export type Settings = {
  trial_days: number;
  payment_reminder_days: number;
  attach_days: number;
  default_currency: string;
  currencies: string[];
  bot_responsible_id: number;
  bot_notify_customer?: boolean;
  partners_enabled: boolean;
  amo_sync_mode: string;
  regions: string[];
  products: string[];
  lead_sources: string[];
  users_included?: number;
  approval_customers?: boolean;
  extra_user_prices?: Record<string, string>;
};

export type Listing = { total: number; items: Customer[] };
export type Dashboard = {
  by_status: Partial<Record<SubStatus, number>>;
  total: number;
  installed_this_month: number;
  trial_ending: Listing;
  expiring: Listing;
  overdue: Listing;
  revenue_this_month?: Record<string, string>;
  pending_payments?: number;
  mrr?: Record<string, string>;
};
