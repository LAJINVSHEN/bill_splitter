import { describe, expect, it } from 'vitest'
import type { PersonOut } from '@/lib/types'
import { likelyPlaceholders, nameFrom, parseAdd } from './addSomeone'

const p = (name: string, extra: Partial<PersonOut> = {}): PersonOut => ({
  id: name, name, color_seed: 0, is_self: false, last_used_at: null, archived_at: null, created_at: '', ...extra,
})

describe('parseAdd', () => {
  it('reads a name, an email and an @id', () => {
    expect(parseAdd('  ')).toEqual({ kind: 'empty' })
    expect(parseAdd(' Ben  Lim ')).toEqual({ kind: 'name', name: 'Ben Lim' })
    expect(parseAdd('Maya.Tan@Gmail.com')).toEqual({ kind: 'ask', identifier: 'maya.tan@gmail.com', name: 'Maya Tan' })
    expect(parseAdd('@maya')).toEqual({ kind: 'ask', identifier: '@maya', name: 'Maya' })
    // a plain word is a name (user ids need the @), and "a@b" without a dot isn't an email
    expect(parseAdd('maya').kind).toBe('name')
    expect(parseAdd('a@b').kind).toBe('name')
  })

  it('guesses a readable name from what was typed', () => {
    expect(nameFrom('g.prince725020@gmail.com')).toBe('G Prince')
    expect(nameFrom('12345@x.com')).toBe('12345')
    expect(nameFrom('@jo_ann')).toBe('Jo Ann')
  })
})

describe('likelyPlaceholders', () => {
  const people = [
    p('Me', { is_self: true }), p('Maya'), p('Maya Tan'), p('Ben'), p('Maya Lee', { account_id: 'acc' }),
    p('Mayadevi'), p('Jo', { pending_link_to: 'x' }),
  ]
  it('prefers the full name, never mixes up surnames, and skips accounts and asked ones', () => {
    expect(likelyPlaceholders(people, 'Maya Tan').map((x) => x.name)).toEqual(['Maya Tan'])
    expect(likelyPlaceholders(people, 'Maya Wong').map((x) => x.name)).toEqual(['Maya']) // not "Maya Tan"
    expect(likelyPlaceholders(people, 'Maya').map((x) => x.name)).toEqual(['Maya'])
    expect(likelyPlaceholders(people, 'Ben Lim').map((x) => x.name)).toEqual(['Ben'])
    expect(likelyPlaceholders(people, 'Jo')).toEqual([])
    expect(likelyPlaceholders(people, 'Zed')).toEqual([])
  })
})
