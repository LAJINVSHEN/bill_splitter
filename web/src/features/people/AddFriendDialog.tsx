import { useState, type FormEvent } from 'react'
import { Button } from '@/components/Button'
import { Avatar, EvenBadge } from '@/components/Display'
import { Dialog, useToast } from '@/components/Feedback'
import { TextField } from '@/components/Field'
import { Icon } from '@/components/Icon'
import { useAskFriend, useCreatePerson, useFriends, usePeople } from '@/data/queries'
import { freshHue, nameError } from '@/features/home/people'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/cn'
import type { AccountBrief, UUID } from '@/lib/types'
import { likelyPlaceholders, parseAdd } from './addSomeone'
import { FriendLinkCard } from './FriendLink'

const plural = (n: number) => (n === 1 ? '1 shared bill' : `${n} shared bills`)

/**
 * Add anyone from one box. A name saves someone to split with. An email or @id asks them to be
 * friends; when one of your people is probably them, that rides along, so their one "yes" also
 * gives them those bills. The answer is the same whether or not an account matched (nobody can
 * probe who's on even). At the table, your friend link skips the waiting altogether.
 */
export function AddFriendDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ask = useAskFriend()
  const create = useCreatePerson()
  const friends = useFriends(open)
  const people = usePeople()
  const toast = useToast()
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sentTo, setSentTo] = useState<string | null>(null)
  const [asked, setAsked] = useState<Set<string>>(new Set())
  // who the asked person is among your people: a placeholder id, or 'new'
  const [whoIs, setWhoIs] = useState<UUID | 'new' | null>(null)
  const [showLink, setShowLink] = useState(false)

  const intent = parseAdd(value)
  const list = people.data ?? []
  const likely = intent.kind === 'ask' ? likelyPlaceholders(list, intent.name) : []
  const chosen = whoIs ?? likely[0]?.id ?? 'new'

  const close = () => {
    setValue('')
    setError(null)
    setSentTo(null)
    setWhoIs(null)
    setShowLink(false)
    onClose()
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (intent.kind === 'empty') return setError('Type a name, or their email or @id.')
    try {
      if (intent.kind === 'name') {
        const problem = nameError(intent.name)
        if (problem) return setError(problem)
        await create.mutateAsync({ name: intent.name, color_seed: freshHue(list) })
        toast(`${intent.name} added`)
        setValue('')
        return
      }
      const placeholder = chosen !== 'new' ? chosen : undefined
      const out = await ask.mutateAsync({ identifier: intent.identifier, ...(placeholder ? { person_id: placeholder } : {}) })
      if (out.status === 'accepted') {
        toast('They’d already asked you: you’re friends now')
        close()
      } else setSentTo(intent.identifier)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Couldn’t do that. Try again.')
    }
  }

  async function askAccount(a: AccountBrief) {
    try {
      const out = await ask.mutateAsync({ account_id: a.id })
      setAsked((s) => new Set(s).add(a.id))
      toast(out.status === 'accepted' ? `You and ${a.name} are friends` : `Asked ${a.name}`)
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Couldn’t send. Try again.', 'danger')
    }
  }

  const suggestions = friends.data?.suggestions ?? []
  const busy = create.isPending || (ask.isPending && Boolean(ask.variables && 'identifier' in ask.variables))
  const carried = chosen !== 'new' ? list.find((p) => p.id === chosen) : undefined
  return (
    <Dialog open={open} onClose={close} title="Add someone">
      <div className="flex flex-col gap-6">
        {sentTo ? (
          <div className="flex flex-col items-start gap-3">
            <EvenBadge label="Request sent" />
            <p className="break-words text-[16px]">
              If <span className="font-semibold">{sentTo}</span> is on even, they’ll find it in their Mailbox.
              {carried ? <> When they say yes, your bills with {carried.name} become theirs too.</> : ' You’ll hear back there.'}
            </p>
            <div className="flex gap-2.5">
              <Button variant="secondary" onClick={() => { setSentTo(null); setValue(''); setWhoIs(null) }}>
                Add someone else
              </Button>
              <Button onClick={close}>Done</Button>
            </div>
          </div>
        ) : (
          <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-3">
            <TextField
              label="Name, email or @id"
              hint="A name saves someone to split with. An email or @id asks them to be friends on even."
              placeholder="Ben, or maya@gmail.com"
              value={value}
              autoComplete="off"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              maxLength={254}
              onChange={(e) => {
                setValue(e.target.value)
                setError(null)
                setWhoIs(null)
              }}
              error={error}
            />

            {intent.kind === 'ask' && likely.length > 0 && (
              <fieldset className="flex flex-col">
                <legend className="mb-1.5 text-[15px] font-semibold">Is this one of your people?</legend>
                <ul className="border-t border-rule">
                  {[...likely.map((p) => ({ id: p.id as UUID | 'new', label: p.name, seed: p.color_seed })), { id: 'new' as const, label: 'Someone new', seed: -1 }].map((o) => (
                    <li key={o.id} className="border-b border-rule">
                      <label className="flex min-h-[52px] cursor-pointer items-center gap-3">
                        <input type="radio" name="who-is" className="h-5 w-5 shrink-0 accent-cobalt" checked={chosen === o.id} onChange={() => setWhoIs(o.id)} />
                        {o.seed >= 0 ? <Avatar name={o.label} seed={o.seed} /> : <span className="grid h-8 w-8 place-items-center rounded-full bg-mist"><Icon name="plus" size={18} /></span>}
                        <span className={cn('min-w-0 flex-1 truncate text-[16px]', chosen === o.id ? 'font-semibold' : 'font-medium')}>{o.label}</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-[15px] text-ink-2">
                  {carried ? `One yes from them, and your bills with ${carried.name} are theirs too.` : 'They’ll be added as someone new.'}
                </p>
              </fieldset>
            )}

            <Button type="submit" className="self-start" loading={busy} disabled={intent.kind === 'empty'}>
              {intent.kind === 'ask' ? 'Send request' : intent.kind === 'name' ? `Add ${intent.name}` : 'Add'}
            </Button>
          </form>
        )}

        {suggestions.length > 0 && (
          <section aria-labelledby="af-suggest">
            <h3 id="af-suggest" className="display-sm mb-1.5 text-lg">On your bills</h3>
            <ul className="border-t-[1.5px] border-ink">
              {suggestions.map(({ account, shared_bills }) => (
                <li key={account.id} className="flex min-h-[56px] items-center gap-3 border-b border-rule py-1.5">
                  <Avatar name={account.name} seed={account.color_seed} />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-[16px] font-semibold">{account.name}</span>
                    <span className="truncate text-[14px] text-ink-2">@{account.username} · {plural(shared_bills)}</span>
                  </span>
                  {asked.has(account.id) ? (
                    <span className="text-[15px] font-semibold text-ink-2">Asked</span>
                  ) : (
                    <Button variant="quiet" className="shrink-0" onClick={() => void askAccount(account)}>
                      Ask
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}

        <section aria-labelledby="af-link" className="border-t border-rule pt-3">
          {showLink ? (
            <>
              <h3 id="af-link" className="display-sm mb-3 text-lg">Your friend link</h3>
              <FriendLinkCard />
            </>
          ) : (
            <Button id="af-link" variant="quiet" icon={<Icon name="link" size={18} />} onClick={() => setShowLink(true)}>
              Together now? Show your friend link
            </Button>
          )}
        </section>
      </div>
    </Dialog>
  )
}
