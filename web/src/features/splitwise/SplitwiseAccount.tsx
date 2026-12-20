import { useState } from 'react'
import { Button } from '@/components/Button'
import { Notice } from '@/components/Display'
import { useToast } from '@/components/Feedback'
import { useConnectSplitwise, useDisconnectSplitwise, useSplitwise } from '@/data/queries'

/**
 * Account → Connected apps → Splitwise. Connecting is once: Splitwise's own page asks which
 * account, then sends you back. If the server has no Splitwise set up (or it can't be reached),
 * this shows nothing: even works the same without it.
 */
export function SplitwiseAccount() {
  const status = useSplitwise()
  const connect = useConnectSplitwise()
  const disconnect = useDisconnectSplitwise()
  const toast = useToast()
  const [confirming, setConfirming] = useState(false)
  const s = status.data
  if (!s?.enabled) return null

  const go = () => connect.mutate('/account', { onError: (e) => toast(e.message, 'danger') })
  return (
    <section aria-labelledby="apps-title" className="flex flex-col gap-2">
      <h2 id="apps-title" className="display-sm text-lg">Connected apps</h2>
      <ul className="border-t-[1.5px] border-ink">
        <li className="flex min-h-[60px] flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-rule py-2">
          <span className="flex min-w-0 flex-col">
            <span className="text-base font-semibold">Splitwise</span>
            <span className="truncate text-[14px] text-ink-2">
              {s.connected ? `${s.name ?? 'Connected'}${s.email ? ` · ${s.email}` : ''}` : 'Add finished bills to Splitwise in one tap'}
            </span>
          </span>
          {!s.connected ? (
            <Button variant="secondary" loading={connect.isPending} onClick={go}>Connect</Button>
          ) : s.needs_reconnect ? (
            <Button loading={connect.isPending} onClick={go}>Reconnect</Button>
          ) : !confirming ? (
            <Button variant="quiet" onClick={() => setConfirming(true)}>Disconnect</Button>
          ) : null}
        </li>
      </ul>
      {s.connected && s.needs_reconnect && (
        <Notice tone="warn">Splitwise signed even out. Reconnect to send bills again. Nothing else changed.</Notice>
      )}
      {confirming && (
        <Notice
          tone="warn"
          action={
            <span className="-my-2.5 flex shrink-0 gap-3">
              <Button variant="quiet" onClick={() => setConfirming(false)}>Keep</Button>
              <Button variant="quiet" className="text-danger" loading={disconnect.isPending}
                onClick={() => disconnect.mutate(undefined, { onSuccess: () => { setConfirming(false); toast('Splitwise disconnected') } })}>
                Disconnect
              </Button>
            </span>
          }
        >
          even forgets your Splitwise sign-in and who’s who. Bills you sent stay in Splitwise.
        </Notice>
      )}
    </section>
  )
}
