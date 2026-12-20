import { useState } from 'react'
import { useParams } from 'react-router'
import { Button, ButtonLink } from '@/components/Button'
import { Avatar, EmptyState, EvenBadge, Notice, PageTitle } from '@/components/Display'
import { useToast } from '@/components/Feedback'
import { SelectField } from '@/components/Field'
import { useAcceptFriendLink, useFriendLinkPreview, usePeople } from '@/data/queries'
import { SectionLoader } from '@/features/home/BillList'
import { ApiError } from '@/lib/api'

const bills = (n: number) => (n === 1 ? '1 bill' : `${n} bills`)

/**
 * Someone's friend link (/f/<token>): one tap and you're friends, no waiting. If one of your
 * people is them, say so here and your bills with that person are shared with them at once.
 */
export default function FriendLinkPage() {
  const { token = '' } = useParams()
  const view = useFriendLinkPreview(token)
  const people = usePeople()
  const accept = useAcceptFriendLink(token)
  const toast = useToast()
  const [pick, setPick] = useState<string | null>(null)

  if (view.isPending) return <SectionLoader label="Opening the link" />
  if (view.isError || !view.data) {
    const gone = view.error instanceof ApiError && view.error.status === 404
    return (
      <div className="flex flex-col gap-6">
        <PageTitle>Friend link</PageTitle>
        <EmptyState title={gone ? 'This link doesn’t work' : 'Couldn’t open the link'}
          action={gone ? <ButtonLink to="/people">Go to People</ButtonLink> : <Button onClick={() => void view.refetch()}>Try again</Button>}>
          {gone ? 'It may have been reset. Ask them for their new link, or add them by email.' : 'Check your connection and try again.'}
        </EmptyState>
      </div>
    )
  }

  const { account, status, guess } = view.data
  const firstName = account.name.split(' ')[0] ?? account.name
  const placeholders = (people.data ?? []).filter((p) => !p.is_self && !p.account_id && !p.pending_link_to)
  const chosen = pick ?? guess?.person_id ?? ''
  const chosenName = placeholders.find((p) => p.id === chosen)?.name

  return (
    <div className="flex flex-col gap-6 md:max-w-[560px]">
      <PageTitle>Friend link</PageTitle>
      <div className="flex items-center gap-3 border-y border-rule py-4">
        <Avatar name={account.name} seed={account.color_seed} size={48} />
        <div className="min-w-0">
          <p className="break-words text-[19px] font-semibold">{account.name}</p>
          <p className="text-[15px] text-ink-2">@{account.username}</p>
        </div>
      </div>

      {status === 'self' ? (
        <>
          <p className="text-[16px]">This is your own friend link. Show it to someone and they can add you in one tap.</p>
          <ButtonLink to="/account" variant="secondary" className="self-start">Your account</ButtonLink>
        </>
      ) : status === 'friends' ? (
        <>
          <EvenBadge label={`You and ${firstName} are friends`} />
          <p className="text-[16px]">Put {firstName} on a bill and it’s shared with them.</p>
          <div className="flex gap-2.5">
            <ButtonLink to="/bills/new">New bill</ButtonLink>
            <ButtonLink to="/people" variant="secondary">People</ButtonLink>
          </div>
        </>
      ) : (
        <>
          <p className="text-[16px]">Add {firstName} as a friend? You can put each other on bills, and see who owes what.</p>
          {placeholders.length > 0 && (
            <SelectField label={`Is ${firstName} one of your people?`} value={chosen} onChange={(e) => setPick(e.target.value)}>
              <option value="">No, someone new</option>
              {placeholders.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}{guess?.person_id === p.id && guess.bill_count ? ` (on ${bills(guess.bill_count)})` : ''}
                </option>
              ))}
            </SelectField>
          )}
          {chosenName && <p className="-mt-3 text-[15px] text-ink-2">Your bills with {chosenName} will be shared with {firstName}.</p>}
          {accept.error && <Notice tone="danger">{accept.error.message}</Notice>}
          <Button size="lg" className="self-start" loading={accept.isPending}
            onClick={() => accept.mutate(chosen || null, { onSuccess: () => toast(`You and ${firstName} are friends`) })}>
            Add {firstName}
          </Button>
        </>
      )}
    </div>
  )
}
