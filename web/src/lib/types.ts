/**
 * API contract (.skills/HANDOVER_P1_BACKEND.md §6). snake_case on the wire.
 * Money: integer MINOR units of the named currency (`*_cents`). Decimals (quantity, weight, rate): strings.
 */
export type UUID = string
export type Minor = number
export type Dec = string

export type BillStatus = 'draft' | 'scanning' | 'review' | 'assigning' | 'complete'
export type BillSource = 'scan' | 'manual' | 'quick'
export type SplitMode = 'single' | 'equal' | 'weighted' | 'custom'
export type ChargeKind = 'tax' | 'service' | 'discount' | 'rounding' | 'other'
export type TaxScenario = 'tax_exclusive' | 'tax_inclusive' | 'no_taxes'
export type JobStatus = 'queued' | 'ocr' | 'llm' | 'validating' | 'succeeded' | 'needs_review' | 'failed' | 'cancelled'

export interface MeOut {
  id: UUID
  username: string
  display_name: string
  email: string | null
  role: 'admin' | 'member'
  must_change_password: boolean
  monthly_scan_quota: number
  default_currency: string
  /** "PayNow 9123 4567": shown on share links when this user paid. Optional until every API has it. */
  payment_note?: string | null
  self_person_id: UUID
  created_at: string
  /** friends' "I've paid" waiting for a Confirm (optional until every API has it) */
  open_claims_count?: number
  /** others can send a friend request to your exact email or user id */
  discoverable?: boolean
  /** requests waiting on you + unread updates (the Mailbox badge) */
  mailbox_count?: number
}

export interface UsageOut {
  month: string
  timezone: string
  pages_used: number
  pages_quota: number
  pages_remaining: number
  llm_calls: number
  cost_micros: number
  scans_paused: boolean
  pause_reason: null | 'scans_disabled' | 'user_quota' | 'global_page_cap' | 'llm_budget'
}

export interface CurrencyBalance {
  currency: string
  owed_to_me_cents: Minor
  i_owe_cents: Minor
}

export interface SummaryOut {
  home: CurrencyBalance
  currencies: CurrencyBalance[]
  people: Array<{
    person_id: UUID
    name: string
    currency: string
    they_owe_me_cents: Minor
    i_owe_them_cents: Minor
    bill_count: number
  }>
  bills: Array<{
    bill_id: UUID
    title: string | null
    bill_date: string | null
    currency: string
    owed_to_me_cents: Minor
    i_owe_cents: Minor
    unsettled_people: number
  }>
}

export interface SettlePerson {
  person_id: UUID
  name: string
  color_seed: number
  is_self: boolean
  /** people are matched by account across everyone's bills */
  account_id?: UUID | null
  /** someone else's placeholder ("Kim" on Ben's bill) */
  owner_name?: string | null
}

export interface SettlePayment {
  from_person: SettlePerson
  to_person: SettlePerson
  amount_cents: Minor
  bill_count: number
}

export interface SettleDebt {
  bill_id: UUID
  title: string | null
  bill_date: string | null
  from_person: SettlePerson
  to_person: SettlePerson
  amount_cents: Minor // the group's currency
  currency: string // the bill's own currency
  original_cents: Minor
}

export interface SettleGroup {
  currency: string
  original: SettlePayment[]
  simplified: SettlePayment[]
  cancel_out: SettlePerson[]
  /** group view: debts with a placeholder, as the bills say (never simplified into accounts) */
  separate?: SettlePayment[]
  debts: SettleDebt[] // newest bill first
}

export interface SettlePiece {
  bill_id: UUID
  person_id: UUID
  amount_cents: Minor // the bill's own currency
  /** sent to the bill's owner as an "I've paid" instead of settled */
  pending?: boolean
}

export interface SettleUpOut {
  combined_into: string | null
  currencies: string[]
  missing_rates: string[]
  groups: SettleGroup[]
  applied?: SettlePiece[] // after recording a row: what it marked paid (send back to undo)
}

export type SettleView = 'original' | 'simplified'
export type RecordView = SettleView | 'cancel_out' | 'separate'

export interface FxRateOut {
  base: string
  quote: string
  rate: Dec
  derived: boolean
  updated_at: string
}

export interface PersonOut {
  id: UUID
  name: string
  color_seed: number
  is_self: boolean
  last_used_at: string | null
  archived_at: string | null
  created_at: string
  /** a friend's account; null for a placeholder (and for Me) */
  account_id?: UUID | null
  username?: string | null
  /** a placeholder waiting for this friend to accept being linked */
  pending_link_to?: string | null
}

export interface ShareOut {
  person_id: UUID
  weight: Dec | null
  amount_cents: Minor | null
}

export interface ItemOut {
  id: UUID
  position: number
  name: string
  /** unpriced component lines folded into this item ("Fries, Cola") — display only */
  details?: string | null
  quantity: Dec
  unit_price_cents: Minor
  total_price_cents: Minor
  split_mode: SplitMode | null
  shares: ShareOut[]
}

export interface ChargeOut {
  id: UUID
  position: number
  name: string
  kind: ChargeKind
  amount_cents: Minor
  percent: Dec | null
}

export interface ParticipantOut {
  person_id: UUID
  name: string
  color_seed: number
  is_self: boolean
  position: number
  settled_at: string | null
  settled_amount_cents: Minor | null
  /** the account this person is; null for a placeholder */
  account_id?: UUID | null
  username?: string | null
  /** the bill owner's own entry */
  is_owner?: boolean
}

export type ValidationErrorCode =
  | 'no_items'
  | 'grand_total_missing'
  | 'items_subtotal_mismatch'
  | 'grand_total_mismatch'
  | 'items_grand_mismatch'
  | 'no_scenario_matches'

export interface ValidationOut {
  ok: boolean
  tax_scenario: TaxScenario | null
  items_total_cents: Minor
  charges_total_cents: Minor
  grand_total_cents: Minor
  provided_subtotal_cents: Minor | null
  final_subtotal_cents: Minor | null
  message: string | null
  errors: Array<{ code: ValidationErrorCode; message: string; technical: string }>
  warnings: Array<{
    code: 'item_math_mismatch'
    item_index: number
    item_id: UUID | null
    message: string
    expected_cents: Minor
    actual_cents: Minor
  }>
}

export interface SplitPersonOut {
  person_id: UUID
  name: string
  color_seed: number
  is_self: boolean
  is_payer: boolean
  items_cents: Minor
  adjustment_cents: Minor
  total_cents: Minor
  settle_total_cents: Minor | null
  effective_total_cents: Minor
  items: Array<{ item_id: UUID; name: string; share_cents: Minor }>
  settled_at: string | null
  settled_amount_cents: Minor | null
  outstanding_cents: Minor
}

export type SplitIssueCode =
  | 'unassigned_item'
  | 'custom_amounts_mismatch'
  | 'zero_weights'
  | 'zero_items_subtotal'
  | 'no_participants'
  | 'share_not_participant'
  | 'single_has_many_shares'

export interface SplitOut {
  currency: string
  settle_currency: string | null
  fx_rate: Dec | null
  effective_currency: string
  grand_total_cents: Minor
  settle_grand_total_cents: Minor | null
  all_items_cents: Minor
  assigned_items_cents: Minor
  payer_person_id: UUID | null
  people: SplitPersonOut[]
  unassigned_item_ids: UUID[]
  issues: Array<{
    code: SplitIssueCode
    message: string
    item_id?: UUID | null
    person_id?: UUID | null
    expected_cents?: Minor | null
    actual_cents?: Minor | null
  }>
  is_complete: boolean
  outstanding_total_cents: Minor
}

export interface FileOut {
  id: UUID
  job_id: UUID | null
  mime: string
  bytes: number
  pages: number | null
  position: number
  created_at: string
  expires_at: string
  available: boolean
}

export interface BillOut {
  id: UUID
  title: string | null
  merchant: string | null
  bill_date: string | null
  currency: string
  settle_currency: string | null
  fx_rate: Dec | null
  effective_currency: string
  currency_locked: boolean
  /** not sent by the API: read latest_job.detected_currency. Kept optional for compatibility. */
  detected_currency?: string | null
  status: BillStatus
  source: BillSource
  payer_person_id: UUID | null
  subtotal_cents: Minor | null
  grand_total_cents: Minor | null
  tax_scenario: TaxScenario | null
  receipt_meta: Partial<
    Record<'receipt_number' | 'time' | 'store_address' | 'store_phone' | 'payment_method' | 'transaction_id' | 'notes', string>
  >
  created_at: string
  updated_at: string
  items: ItemOut[]
  charges: ChargeOut[]
  participants: ParticipantOut[]
  validation: ValidationOut | null
  split: SplitOut
  latest_job: {
    id: UUID
    status: JobStatus
    error_code: string | null
    retryable: boolean
    /** receipt currency when it differs from the bill's: offer a one-tap switch */
    detected_currency?: string | null
  } | null
  files: FileOut[]
  /** open "I've paid" claims waiting for the owner (a member sees only their own) */
  claims?: ClaimOut[]
  /** send back as X-Bill-Version so a stale save is caught */
  version?: number
  /** members edit the receipt and who-had-what; the owner does everything */
  role?: 'owner' | 'member'
  owner_name?: string
  /** another account can see and edit this bill */
  shared?: boolean
  my_person_id?: UUID | null
  /** who saved last, when it wasn't you */
  updated_by_name?: string | null
  /** in Splitwise: Splitwise owns its balance from then on */
  splitwise?: SplitwiseState | null
}

export interface SplitwiseState {
  expense_id: number
  /** null = between friends (no group) */
  group_id: number | null
  sent_at: string
  /** edited since it was sent */
  stale: boolean
  /** "Paid" marks here that Splitwise hasn't been told about yet */
  payments_pending: number
}

export interface LiveOut {
  version: number
  updated_at: string
  updated_by: string | null
  viewers: Array<{ name: string; color_seed: number; is_self: boolean }>
  bill: BillOut | null
}

/** A friend said they paid through a share link; the owner confirms or says not yet. */
export interface ClaimOut {
  id: UUID
  person_id: UUID
  /** effective currency, frozen when they claimed */
  amount_cents: Minor
  currency: string
  /** their total when they claimed; the bill may have changed since */
  expected_total_cents: Minor
  via: 'person_link' | 'group_link' | 'app'
  created_at: string
}

export interface InboxClaim {
  id: UUID
  bill_id: UUID
  bill_title: string
  bill_date: string | null
  person_id: UUID
  person_name: string
  color_seed: number
  amount_cents: Minor
  currency: string
  expected_total_cents: Minor
  created_at: string
}

export interface EnsuredLink {
  link_id: UUID
  person_id: UUID | null
  token: string
  path: string
  url: string | null
}

export interface BillSummaryOut {
  id: UUID
  title: string | null
  merchant: string | null
  bill_date: string | null
  currency: string
  status: BillStatus
  source: BillSource
  grand_total_cents: Minor | null
  settle_currency?: string | null
  participant_count: number
  unsettled_count: number
  participant_names?: string[]
  unassigned_item_count?: number
  price_issue_count?: number
  validation_issue_count?: number
  role?: 'owner' | 'member'
  /** set when someone else's bill is shared with you */
  owner_name?: string | null
  shared?: boolean
  /** Splitwise owns its balance (unsettled_count is then 0) */
  in_splitwise?: boolean
  created_at: string
  updated_at: string
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}

export interface JobOut {
  id: UUID
  bill_id: UUID
  status: JobStatus
  attempts: number
  error_code: string | null
  error_message: string | null
  retryable: boolean
  model_used: string | null
  pages_billed: number
  detected_currency: string | null
  validation: ValidationOut | null
  timings: { ocr_ms?: number; llm_ms?: number; total_ms?: number }
  heartbeat_at: string | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface ShareLinkOut {
  id: UUID
  person_id: UUID | null
  created_at: string
  expires_at: string | null
  revoked_at: string | null
  last_viewed_at: string | null
}

export interface ShareLinkCreated extends ShareLinkOut {
  token: string
  path: string
  url: string
}

export interface PublicClaim {
  status: 'claimed' | 'confirmed' | 'rejected'
  amount_cents: Minor
  created_at: string
}

export interface PublicPerson {
  /** opaque per-link handle used to claim on a group link */
  key: string
  name: string
  color_seed: number
  is_payer: boolean
  items: Array<{ name: string; share_cents: Minor }>
  items_cents: Minor
  adjustment_cents: Minor
  total_cents: Minor
  settle_total_cents: Minor | null
  settled: boolean
  outstanding_cents: Minor
  effective_total_cents: Minor
  claim: PublicClaim | null
  /** has an even account: saying "I've paid" needs them signed in */
  has_account?: boolean
  /** the signed-in viewer is this person */
  is_you?: boolean
}

export interface PublicShareOut {
  title: string | null
  merchant: string | null
  bill_date: string | null
  currency: string
  settle_currency: string | null
  fx_rate: Dec | null
  effective_currency: string
  grand_total_cents: Minor
  settle_grand_total_cents: Minor | null
  payer_name: string | null
  /** the bill owner's note, only when the owner paid; optional until every API has it */
  payer_payment_note?: string | null
  scope: 'person' | 'bill'
  person: PublicPerson | null
  people: PublicPerson[]
  /** who keeps the bill; claims go to them */
  host_name: string
  payer_is_host: boolean
  /** "I've paid" is possible (bill finished, someone still owes) */
  claims_open: boolean
  /** false for a quick split, whose one item is just the total */
  itemised?: boolean
  /** set when the signed-in viewer is on the bill: open it in the app */
  bill_id?: UUID | null
}

export interface AdminUserOut {
  id: UUID
  username: string
  email: string | null
  display_name: string
  role: 'admin' | 'member'
  must_change_password: boolean
  monthly_scan_quota: number
  disabled_at: string | null
  created_at: string
  pages_used_this_month: number
}

export interface AdminUsageOut {
  month: string
  timezone: string
  totals: {
    ocr_pages: number
    ocr_calls: number
    llm_calls: number
    input_tokens: number
    output_tokens: number
    cost_micros: number
    failed_calls: number
  }
  global_monthly_page_cap: number
  global_monthly_llm_budget_micros: number
  /** user_id/username are null for usage not tied to an account (e.g. a deleted user) */
  by_user: Array<{ user_id: UUID | null; username: string | null; ocr_pages: number; llm_calls: number; cost_micros: number; quota: number | null }>
  by_model: Array<{
    model: string
    calls: number
    failed_calls: number
    input_tokens: number
    output_tokens: number
    cost_micros: number
    avg_latency_ms: number
  }>
}

export interface AdminSettingsOut {
  global_monthly_page_cap: number
  global_monthly_llm_budget_micros: number
  default_user_quota: number
  scans_enabled: boolean
  /** hard OCR provider limits (Azure F0); optional until every API has them */
  provider?: {
    azure_di_monthly_page_limit: number
    azure_di_calls_per_minute_limit: number
    azure_di_calls_per_minute: number
    /** min(global_monthly_page_cap, azure_di_monthly_page_limit) */
    effective_monthly_page_cap: number
    /** "YYYY-MM" when Azure reported its quota exhausted */
    provider_paused_month: string | null
  }
  llm: {
    primary_model: string
    primary_reasoning_effort: string
    fallback_model: string | null
    fallback_reasoning_effort: string | null
    timeout_seconds: number
    max_retries: number
    backend: string
  }
  ocr_backend: string
  ocr_max_pdf_pages: number
  scan_max_files: number
  scan_max_file_bytes: number
  receipt_retention_days: number
  app_timezone: string
  updated_at: string
}

// ---- accounts together ------------------------------------------------------------------------
export interface AccountBrief {
  id: UUID
  /** your name for them when they're in your people, else their display name */
  name: string
  username: string
  color_seed: number
}

export interface FriendsOut {
  friends: Array<{ account: AccountBrief; person_id: UUID | null; since: string }>
  /** what you typed: whether it matched an account is never shown */
  outgoing: Array<{ id: UUID; identifier: string; created_at: string }>
  blocked: Array<{ account: AccountBrief; at: string }>
  /** people you share bills with */
  suggestions: Array<{ account: AccountBrief; shared_bills: number }>
}

export interface MailRequest {
  kind: 'friend_request' | 'link_invite' | 'payment_claim'
  id: UUID
  created_at: string
  actor: AccountBrief | null
  person_id: UUID | null
  person_name: string | null
  color_seed: number | null
  bill_id: UUID | null
  bill_title: string | null
  bill_date: string | null
  bill_count: number | null
  amount_cents: Minor | null
  currency: string | null
  expected_total_cents: Minor | null
  /** friend_request: your placeholder that is probably them */
  guess?: PlaceholderGuess | null
}

export interface PlaceholderGuess {
  person_id: UUID
  name: string
  bill_count: number
}

export interface FriendLinkPreview {
  account: AccountBrief
  status: 'self' | 'friends' | 'can_add'
  person_id: UUID | null
  guess: PlaceholderGuess | null
}

// ---- Splitwise -----------------------------------------------------------------------------------
export interface SplitwiseStatus {
  /** false: not set up on this server (the app shows nothing) */
  enabled: boolean
  connected: boolean
  name: string | null
  email: string | null
  needs_reconnect: boolean
}

export interface SwUser {
  id: number
  name: string
  email: string | null
}

export interface SwGroup {
  id: number
  name: string
  /** you included */
  members: SwUser[]
}

export interface SplitwisePersonPlan {
  person_id: UUID
  name: string
  color_seed: number
  is_self: boolean
  is_payer: boolean
  owed_cents: Minor
  match: SwUser | null
  how: 'you' | 'saved' | 'account' | 'name' | null
  settled: boolean
}

export interface SplitwisePlan {
  status: SplitwiseStatus
  ready: boolean
  problem: string | null
  cost_cents: Minor
  currency: string
  me: SwUser | null
  friends: SwUser[]
  groups: SwGroup[]
  /** 0 = between friends */
  suggested_group_id: number
  people: SplitwisePersonPlan[]
}

export interface SplitwisePick {
  person_id: UUID
  sw_user_id?: number
  invite?: { email: string; first_name: string; last_name?: string }
}

export type MailUpdateKind =
  | 'friend_accepted'
  | 'friend_declined'
  | 'link_accepted'
  | 'link_declined'
  | 'bill_added'
  | 'bill_edited'
  | 'claim_confirmed'
  | 'claim_rejected'
  | 'plan_sent'

export interface PlanRow {
  from: string
  to: string
  amount_cents: Minor
  you_pay: boolean
  you_get: boolean
}

export interface MailUpdate {
  id: UUID
  kind: MailUpdateKind
  actor: AccountBrief | null
  bill_id: UUID | null
  bill_title: string | null
  count: number
  data: { person_name?: string; group?: string; currency?: string; rows?: PlanRow[]; via?: 'link' }
  unread: boolean
  at: string
}

export interface MailboxOut {
  requests: MailRequest[]
  updates: MailUpdate[]
  sent: Array<{ kind: 'friend_request' | 'link_invite'; id: UUID; label: string; person_name: string | null; person_id: UUID | null; created_at: string }>
  unread_count: number
}

export interface GroupOut {
  id: UUID
  name: string
  person_ids: UUID[]
  created_at: string
}

export interface AccessRequestOut {
  id: UUID
  email: string
  name: string | null
  note: string | null
  status: 'pending' | 'approved' | 'rejected'
  created_at: string
  decided_at: string | null
}
