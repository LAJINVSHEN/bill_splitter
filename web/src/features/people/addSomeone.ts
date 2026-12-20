import type { PersonOut } from '@/lib/types'

/**
 * One box adds anyone: a name makes a placeholder; an email or @id asks them to be friends
 * (and, carrying a placeholder, one accept links its bills to them).
 */
export type AddIntent =
  | { kind: 'empty' }
  | { kind: 'name'; name: string }
  | { kind: 'ask'; identifier: string; name: string }

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const USER_ID = /^@[a-z0-9][a-z0-9._-]{1,40}$/i

const cap = (w: string) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()

/** "maya.tan@gmail.com" → "Maya Tan", "@maya" → "Maya". Only a first guess: it takes their account name on accept. */
export function nameFrom(identifier: string): string {
  const local = identifier.startsWith('@') ? identifier.slice(1) : (identifier.split('@')[0] ?? '')
  const words = local.split(/[._\-+\d]+/).filter(Boolean).slice(0, 3).map(cap)
  return (words.join(' ') || local || identifier).slice(0, 60)
}

export function parseAdd(raw: string): AddIntent {
  const text = raw.trim().replace(/\s+/g, ' ')
  if (!text) return { kind: 'empty' }
  if (EMAIL.test(text) || USER_ID.test(text)) return { kind: 'ask', identifier: text.toLowerCase(), name: nameFrom(text) }
  return { kind: 'name', name: text.slice(0, 60) }
}

const norm = (s: string) => s.trim().replace(/\s+/g, ' ').toLowerCase()

/** Surely the same person: equal names, or one is just the other's first name ("Ben" / "Ben Lim").
 * "Maya Lim" and "Maya Tan" are not (the server uses the same rule). */
export function samePerson(a: string, b: string): boolean {
  const x = norm(a)
  const y = norm(b)
  if (!x || !y) return false
  if (x === y) return true
  const xs = x.split(' ')
  const ys = y.split(' ')
  return (xs.length === 1 || ys.length === 1) && xs[0] === ys[0]
}

/** Your placeholders that are probably this person (exact name first). */
export function likelyPlaceholders(people: PersonOut[], guessName: string): PersonOut[] {
  const open = people.filter((p) => !p.is_self && !p.account_id && !p.pending_link_to)
  const exact = open.filter((p) => norm(p.name) === norm(guessName))
  return exact.length ? exact : open.filter((p) => samePerson(p.name, guessName))
}
