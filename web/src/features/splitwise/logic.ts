import type { SplitwisePick, SplitwisePlan, SplitwiseState, SwUser, UUID } from '@/lib/types'

/** Who one of the bill's people is on Splitwise, as chosen in the sheet. */
export type Choice =
  | { kind: 'user'; id: number }
  | { kind: 'invite'; email: string; first_name: string }
  | { kind: 'skip' } // owes nothing and didn't pay: can be left out
  | { kind: 'none' }

export const INVITE = 'invite'
export const SKIP = 'skip'

/** Start from the server's matches; nobody unmatched is guessed at. */
export function initialChoices(plan: SplitwisePlan): Record<UUID, Choice> {
  const out: Record<UUID, Choice> = {}
  for (const p of plan.people) {
    if (p.is_self) continue
    out[p.person_id] = p.match ? { kind: 'user', id: p.match.id } : p.owed_cents === 0 && !p.is_payer ? { kind: 'skip' } : { kind: 'none' }
  }
  return out
}

/** Everyone you could mean: your Splitwise friends, plus the chosen group's members (not you). */
export function candidates(plan: SplitwisePlan, groupId: number): SwUser[] {
  const meId = plan.me?.id
  const byId = new Map<number, SwUser>()
  const group = plan.groups.find((g) => g.id === groupId)
  for (const u of group?.members ?? []) if (u.id !== meId) byId.set(u.id, u)
  for (const u of plan.friends) if (u.id !== meId && !byId.has(u.id)) byId.set(u.id, u)
  for (const p of plan.people) if (p.match && p.match.id !== meId && !byId.has(p.match.id)) byId.set(p.match.id, p.match)
  return [...byId.values()].sort((a, b) => a.name.localeCompare(b.name))
}

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

/** The request body's people, and the names still needing a choice (empty = ready). */
export function picks(plan: SplitwisePlan, choices: Record<UUID, Choice>): { people: SplitwisePick[]; missing: string[] } {
  const people: SplitwisePick[] = []
  const missing: string[] = []
  for (const p of plan.people) {
    if (p.is_self) continue
    const c = choices[p.person_id] ?? { kind: 'none' }
    if (c.kind === 'user') people.push({ person_id: p.person_id, sw_user_id: c.id })
    else if (c.kind === 'invite' && EMAIL.test(c.email.trim()) && c.first_name.trim())
      people.push({ person_id: p.person_id, invite: { email: c.email.trim(), first_name: c.first_name.trim() } })
    else if (c.kind === 'skip' && p.owed_cents === 0 && !p.is_payer) continue
    else missing.push(p.name)
  }
  return { people, missing }
}

/** People who aren't in the chosen group yet (Splitwise needs them in it; we can add them). */
export function outsideGroup(plan: SplitwisePlan, choices: Record<UUID, Choice>, groupId: number): string[] {
  if (!groupId) return []
  const group = plan.groups.find((g) => g.id === groupId)
  const inside = new Set((group?.members ?? []).map((m) => m.id))
  return plan.people
    .filter((p) => !p.is_self)
    .filter((p) => {
      const c = choices[p.person_id]
      return (c?.kind === 'user' && !inside.has(c.id)) || c?.kind === 'invite'
    })
    .map((p) => p.name)
}

/** The group that fits best: the server's suggestion, else none. */
export const startGroup = (plan: SplitwisePlan): number =>
  plan.groups.some((g) => g.id === plan.suggested_group_id) ? plan.suggested_group_id : 0

export function splitwiseUrl(groupId: number | null | undefined): string {
  return groupId ? `https://secure.splitwise.com/#/groups/${groupId}` : 'https://secure.splitwise.com/#/all'
}

/** The bill's one line under "In Splitwise". Payments only go from even to Splitwise. */
export function splitwiseLine(sw: SplitwiseState, owner: boolean): string {
  if (!owner) return 'Settle up there. even keeps the receipt and who had what.'
  if (sw.stale) return 'Changed since you sent it'
  if (sw.payments_pending > 0)
    return sw.payments_pending === 1 ? 'One payment here isn’t in Splitwise yet' : `${sw.payments_pending} payments here aren’t in Splitwise yet`
  return 'Mark people paid here and Splitwise gets it too. If they pay in Splitwise, leave it unmarked here.'
}
