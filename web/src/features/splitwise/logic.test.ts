import { describe, expect, it } from 'vitest'
import type { SplitwisePlan } from '@/lib/types'
import { candidates, initialChoices, outsideGroup, picks, splitwiseLine, startGroup } from './logic'

const me = { id: 1, name: 'George P', email: 'g@x.com' }
const maya = { id: 2, name: 'Maya Tan', email: null }
const ben = { id: 3, name: 'Ben', email: null }
const lena = { id: 4, name: 'Lena', email: null }

const plan = (over: Partial<SplitwisePlan> = {}): SplitwisePlan => ({
  status: { enabled: true, connected: true, name: 'George P', email: 'g@x.com', needs_reconnect: false },
  ready: true, problem: null, cost_cents: 3000, currency: 'SGD', me,
  friends: [maya, ben],
  groups: [{ id: 50, name: 'Ski trip', members: [me, maya, lena] }],
  suggested_group_id: 50,
  people: [
    { person_id: 'g', name: 'George', color_seed: 1, is_self: true, is_payer: true, owed_cents: 1000, match: me, how: 'you', settled: false },
    { person_id: 'm', name: 'Maya', color_seed: 2, is_self: false, is_payer: false, owed_cents: 1200, match: maya, how: 'saved', settled: false },
    { person_id: 'b', name: 'Ben', color_seed: 3, is_self: false, is_payer: false, owed_cents: 800, match: null, how: null, settled: false },
    { person_id: 'z', name: 'Zed', color_seed: 4, is_self: false, is_payer: false, owed_cents: 0, match: null, how: null, settled: false },
  ],
  ...over,
})

describe('Splitwise sheet', () => {
  it('starts from the matches, leaves nobody guessed, and lets a zero share be skipped', () => {
    const c = initialChoices(plan())
    expect(c).toEqual({ m: { kind: 'user', id: 2 }, b: { kind: 'none' }, z: { kind: 'skip' } })
    expect(picks(plan(), c)).toEqual({ people: [{ person_id: 'm', sw_user_id: 2 }], missing: ['Ben'] })
    const done = { ...c, b: { kind: 'invite' as const, email: ' ben@x.com ', first_name: 'Ben' } }
    expect(picks(plan(), done).missing).toEqual([])
    expect(picks(plan(), { ...c, b: { kind: 'invite', email: 'nope', first_name: 'Ben' } }).missing).toEqual(['Ben'])
  })

  it('offers friends and the group’s members, never you', () => {
    expect(candidates(plan(), 50).map((u) => u.name)).toEqual(['Ben', 'Lena', 'Maya Tan'])
    expect(candidates(plan(), 0).map((u) => u.name)).toEqual(['Ben', 'Maya Tan'])
  })

  it('names who is not in the group yet', () => {
    const c = { m: { kind: 'user' as const, id: 2 }, b: { kind: 'user' as const, id: 3 }, z: { kind: 'skip' as const } }
    expect(outsideGroup(plan(), c, 50)).toEqual(['Ben'])
    expect(outsideGroup(plan(), c, 0)).toEqual([])
  })

  it('says when Splitwise is behind, to the owner only', () => {
    const sw = { expense_id: 1, group_id: null, sent_at: '', stale: false, payments_pending: 0 }
    expect(splitwiseLine(sw, true)).toMatch(/Mark people paid here/)
    expect(splitwiseLine({ ...sw, payments_pending: 1 }, true)).toMatch(/One payment here/)
    expect(splitwiseLine({ ...sw, payments_pending: 2 }, true)).toMatch(/2 payments here/)
    expect(splitwiseLine({ ...sw, payments_pending: 2, stale: true }, true)).toBe('Changed since you sent it')
    expect(splitwiseLine({ ...sw, payments_pending: 2 }, false)).toMatch(/Settle up there/)
  })

  it('only starts in a group that still exists', () => {
    expect(startGroup(plan())).toBe(50)
    expect(startGroup(plan({ suggested_group_id: 99 }))).toBe(0)
  })
})
