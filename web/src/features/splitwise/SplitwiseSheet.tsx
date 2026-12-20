import { useMemo, useState } from 'react'
import { EqualsMark } from '@/components/Brand'
import { Button } from '@/components/Button'
import { Avatar, Money, Notice } from '@/components/Display'
import { Dialog, useToast } from '@/components/Feedback'
import { SelectField, TextField } from '@/components/Field'
import { useConnectSplitwise, useSendToSplitwise, useSplitwisePlan } from '@/data/queries'
import { ApiError } from '@/lib/api'
import type { BillOut, SplitwisePlan, UUID } from '@/lib/types'
import { candidates, initialChoices, INVITE, outsideGroup, picks, SKIP, startGroup, type Choice } from './logic'

/**
 * Add a finished bill to Splitwise as one exact expense: where (a group, or between friends),
 * who's who (matched already wherever we could), and a last look at the amounts. Anything that
 * goes wrong leaves the bill in even, unchanged.
 */
export function SplitwiseSheet({ bill, open, onClose }: { bill: BillOut; open: boolean; onClose: () => void }) {
  const plan = useSplitwisePlan(bill.id, open)
  const connect = useConnectSplitwise()
  const updating = Boolean(bill.splitwise)
  const title = updating ? 'Update Splitwise' : 'Add to Splitwise'
  const back = `/bills/${bill.id}?splitwise=1`

  let body
  if (plan.isPending) {
    body = <div className="flex min-h-32 items-center justify-center" aria-label="Loading Splitwise"><EqualsMark moving /></div>
  } else if (plan.isError || !plan.data) {
    body = (
      <Notice tone="danger" action={<Button variant="quiet" className="-my-2.5" onClick={() => void plan.refetch()}>Retry</Button>}>
        {plan.error instanceof ApiError && plan.error.code !== 'network' ? plan.error.message : 'Couldn’t reach Splitwise. The bill is safe here in even.'}
      </Notice>
    )
  } else if (!plan.data.status.connected || plan.data.status.needs_reconnect) {
    body = (
      <div className="flex flex-col gap-4">
        <p className="text-[16px]">
          {plan.data.status.needs_reconnect
            ? 'Splitwise signed even out. Connect again; nothing else changes.'
            : 'Connect your Splitwise once. Splitwise asks which account to use, then brings you right back here.'}
        </p>
        <p className="text-[15px] text-ink-2">even only reads your Splitwise friends and groups, and adds the bills you send.</p>
        <Button className="self-start" loading={connect.isPending} onClick={() => connect.mutate(back)}>
          {plan.data.status.needs_reconnect ? 'Reconnect Splitwise' : 'Connect Splitwise'}
        </Button>
      </div>
    )
  } else if (!plan.data.ready) {
    body = <Notice tone="warn">{plan.data.problem}</Notice>
  } else {
    body = <Ready bill={bill} plan={plan.data} onDone={onClose} onReconnect={() => connect.mutate(back)} />
  }

  return (
    <Dialog open={open} onClose={onClose} title={title}>
      {body}
    </Dialog>
  )
}

function Ready({ bill, plan, onDone, onReconnect }: { bill: BillOut; plan: SplitwisePlan; onDone: () => void; onReconnect: () => void }) {
  const send = useSendToSplitwise(bill.id)
  const toast = useToast()
  const [groupId, setGroupId] = useState(() => bill.splitwise?.group_id ?? startGroup(plan))
  const [choices, setChoices] = useState<Record<UUID, Choice>>(() => initialChoices(plan))
  const [addToGroup, setAddToGroup] = useState(true)
  const people = useMemo(() => candidates(plan, groupId), [plan, groupId])
  const { people: chosen, missing } = picks(plan, choices)
  const outside = outsideGroup(plan, choices, groupId)
  const group = plan.groups.find((g) => g.id === groupId)
  const settled = plan.people.filter((p) => p.settled).map((p) => p.name)
  const payer = plan.people.find((p) => p.is_payer)
  const err = send.error instanceof ApiError ? send.error : null

  const set = (id: UUID, c: Choice) => {
    send.reset()
    setChoices((all) => ({ ...all, [id]: c }))
  }
  const go = () =>
    send.mutate(
      { group_id: groupId, people: chosen, add_to_group: addToGroup && outside.length > 0 },
      { onSuccess: () => { toast(bill.splitwise ? 'Splitwise updated' : 'Added to Splitwise'); onDone() } },
    )

  return (
    <div className="flex flex-col gap-5">
      <SelectField label="Where in Splitwise" value={String(groupId)} onChange={(e) => { send.reset(); setGroupId(Number(e.target.value)) }}>
        <option value="0">Between friends (no group)</option>
        {plan.groups.map((g) => (
          <option key={g.id} value={g.id}>{g.name}</option>
        ))}
      </SelectField>

      <fieldset>
        <legend className="mb-1.5 text-[15px] font-semibold">Who’s who</legend>
        <ul className="border-t-[1.5px] border-ink">
          {plan.people.map((p) => {
            const c = choices[p.person_id]
            return (
              <li key={p.person_id} className="flex flex-col gap-2 border-b border-rule py-2.5">
                <div className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-2">
                  <Avatar name={p.name} seed={p.color_seed} />
                  <span className="flex min-w-[7rem] flex-1 flex-col">
                    <span className="truncate text-[16px] font-semibold">{p.is_self ? 'You' : p.name}</span>
                    <span className="text-[14px] text-ink-2">
                      {p.is_payer ? (p.is_self ? 'you paid · your share ' : 'paid · share ') : 'owes '}
                      <Money minor={p.owed_cents} currency={plan.currency} />
                    </span>
                  </span>
                  {p.is_self ? (
                    <span className="text-[15px] font-semibold text-ink-2">{plan.me?.name} (you)</span>
                  ) : (
                    <select
                      aria-label={`${p.name} on Splitwise`}
                      value={c?.kind === 'user' ? String(c.id) : c?.kind === 'invite' ? INVITE : c?.kind === 'skip' ? SKIP : ''}
                      onChange={(e) => {
                        const v = e.target.value
                        if (v === INVITE) set(p.person_id, { kind: 'invite', email: '', first_name: p.name.split(' ')[0] ?? p.name })
                        else if (v === SKIP) set(p.person_id, { kind: 'skip' })
                        else if (v) set(p.person_id, { kind: 'user', id: Number(v) })
                        else set(p.person_id, { kind: 'none' })
                      }}
                      className="h-11 min-w-0 max-w-full flex-[1_1_12rem] rounded-[var(--radius-control)] border-[1.5px] border-ink bg-paper px-2.5 text-[15px] font-semibold"
                    >
                      <option value="">Choose…</option>
                      {people.map((u) => (
                        <option key={u.id} value={u.id}>{u.name}{u.email ? ` · ${u.email}` : ''}</option>
                      ))}
                      <option value={INVITE}>Not on Splitwise: invite by email</option>
                      {p.owed_cents === 0 && !p.is_payer && <option value={SKIP}>Leave out (owes nothing)</option>}
                    </select>
                  )}
                </div>
                {c?.kind === 'invite' && (
                  <div className="grid gap-2.5 pl-[42px] sm:grid-cols-2">
                    <TextField label="Their email" type="email" autoComplete="off" value={c.email}
                      onChange={(e) => set(p.person_id, { ...c, email: e.target.value })} />
                    <TextField label="First name" value={c.first_name} maxLength={60}
                      onChange={(e) => set(p.person_id, { ...c, first_name: e.target.value })} />
                    <p className="text-[14px] text-ink-2 sm:col-span-2">Splitwise will email them an invite.</p>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      </fieldset>

      {group && outside.length > 0 && (
        <label className="flex min-h-11 cursor-pointer items-start gap-2.5 text-[15px]">
          <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0 accent-cobalt" checked={addToGroup} onChange={(e) => setAddToGroup(e.target.checked)} />
          <span>{outside.join(', ')} {outside.length === 1 ? 'isn’t' : 'aren’t'} in {group.name} yet. Add {outside.length === 1 ? 'them' : 'them all'} to the group on Splitwise.</span>
        </label>
      )}
      {settled.length > 0 && (
        <Notice tone="warn">
          {settled.join(', ')} already paid in even. Splitwise will still show {settled.length === 1 ? 'that share' : 'those shares'} as owed, so record it there too.
        </Notice>
      )}

      <p className="text-[15px]">
        {payer ? <>{payer.is_self ? 'You' : payer.name} paid <Money minor={plan.cost_cents} currency={plan.currency} code /></> : null}
        {' · '}every share exactly as even split it, items listed in the notes. From then on, settle up in Splitwise.
      </p>

      {err && (
        <Notice tone={err.status === 503 ? 'warn' : 'danger'}
          action={err.code === 'splitwise_reconnect'
            ? <Button variant="quiet" className="-my-2.5" onClick={onReconnect}>Reconnect</Button>
            : err.code === 'splitwise_rejected' && bill.splitwise
              ? <Button variant="quiet" className="-my-2.5" loading={send.isPending}
                  onClick={() => send.mutate({ group_id: groupId, people: chosen, add_to_group: addToGroup, as_new: true }, { onSuccess: () => { toast('Added to Splitwise'); onDone() } })}>
                  Send as new
                </Button>
              : undefined}>
          {err.message}
        </Notice>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2.5">
        {missing.length > 0 && <span className="mr-auto text-[15px] font-semibold text-warn">Choose who {missing.join(', ')} {missing.length === 1 ? 'is' : 'are'}</span>}
        <Button size="lg" disabled={missing.length > 0 || (outside.length > 0 && !addToGroup)} loading={send.isPending} onClick={go}>
          {bill.splitwise ? 'Update Splitwise' : 'Add to Splitwise'}
        </Button>
      </div>
    </div>
  )
}
