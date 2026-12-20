import { useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { EqualsMark } from '@/components/Brand'
import { Button, ButtonLink } from '@/components/Button'
import { EmptyState, PageTitle } from '@/components/Display'
import { useToast } from '@/components/Feedback'
import { useConnectSplitwise, useFinishSplitwise } from '@/data/queries'

/**
 * Splitwise sends the browser back here (?code&state) after the person picks their account.
 * We hand both to the API (which may be waking up, hence a calm wait), then go where they were.
 */
export default function ConnectSplitwisePage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const finish = useFinishSplitwise()
  const retry = useConnectSplitwise()
  const code = params.get('code')
  const state = params.get('state')
  const denied = params.get('error')
  const sent = useRef(false)

  useEffect(() => {
    if (sent.current || !code || !state) return
    sent.current = true
    finish.mutate({ code, state }, {
      onSuccess: (out) => {
        toast(`Connected to Splitwise as ${out.status.name ?? 'you'}`)
        navigate(out.next, { replace: true })
      },
    })
  }, [code, state, finish, navigate, toast])

  if (denied || !code || !state || finish.isError) {
    return (
      <div className="flex flex-col gap-6">
        <PageTitle>Splitwise</PageTitle>
        <EmptyState
          title={denied ? 'Not connected' : 'Couldn’t connect Splitwise'}
          action={
            <span className="flex flex-wrap gap-2.5">
              <Button loading={retry.isPending} onClick={() => retry.mutate('/account')}>Try again</Button>
              <ButtonLink to="/account" variant="secondary">Back to account</ButtonLink>
            </span>
          }
        >
          {denied
            ? 'Splitwise wasn’t given access, so nothing changed. Your bills are all still here.'
            : finish.error?.message ?? 'The sign-in link was incomplete. Nothing changed.'}
        </EmptyState>
      </div>
    )
  }

  return (
    <div className="flex min-h-[40vh] flex-col items-center justify-center gap-4 text-center" aria-live="polite">
      <EqualsMark size="lg" moving />
      <p className="text-[17px] font-semibold">Connecting to Splitwise…</p>
      <p className="text-[15px] text-ink-2">This can take a few seconds the first time.</p>
    </div>
  )
}
