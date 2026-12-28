import { useState } from 'react'
import { Button } from '@/components/Button'
import { Notice } from '@/components/Display'
import { Dialog, useToast } from '@/components/Feedback'
import { useSendSplitwisePayments, useUnlinkSplitwise } from '@/data/queries'
import { ApiError } from '@/lib/api'
import type { BillOut } from '@/lib/types'
import { splitwiseLine, splitwiseUrl } from './logic'

/**
 * The bill's one line about money, once it's in Splitwise: Splitwise owns the balance. The owner
 * can update it after an edit, or bring the bill back to even (with or without the Splitwise copy),
 * which always works, even when Splitwise is down.
 */
export function InSplitwise({ bill, onUpdate }: { bill: BillOut; onUpdate: () => void }) {
  const sw = bill.splitwise
  const [back, setBack] = useState(false)
  const payments = useSendSplitwisePayments(bill.id)
  const toast = useToast()
  if (!sw) return null
  const owner = bill.role !== 'member'
  return (
    <>
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-[var(--radius-control)] bg-cobalt-soft px-4 py-1.5">
        <span className="flex flex-col">
          <span className="text-base font-semibold text-cobalt-ink">In Splitwise</span>
          <span className="text-[14px] text-ink-2">
            {splitwiseLine(sw, owner)}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-x-4">
          {owner && sw.stale && <Button variant="quiet" onClick={onUpdate}>Update Splitwise</Button>}
          {owner && !sw.stale && sw.payments_pending > 0 && (
            <Button
              variant="quiet"
              loading={payments.isPending}
              onClick={() => payments.mutate(undefined, { onSuccess: () => toast('Splitwise is up to date'), onError: (err) => toast(err.message, 'danger') })}
            >
              Send to Splitwise
            </Button>
          )}
          <a href={splitwiseUrl(sw.group_id)} target="_blank" rel="noreferrer" className="inline-flex h-11 items-center text-[15px] font-bold text-cobalt hover:text-cobalt-ink">
            Open Splitwise
          </a>
          {owner && <Button variant="quiet" onClick={() => setBack(true)}>Track in even</Button>}
        </span>
      </div>
      {back && <TrackHere bill={bill} onClose={() => setBack(false)} />}
    </>
  )
}

function TrackHere({ bill, onClose }: { bill: BillOut; onClose: () => void }) {
  const unlink = useUnlinkSplitwise(bill.id)
  const toast = useToast()
  const [alsoDelete, setAlsoDelete] = useState(true)
  const err = unlink.error instanceof ApiError ? unlink.error : null
  const go = (remote: boolean) =>
    unlink.mutate(remote, { onSuccess: () => { toast(remote ? 'Deleted in Splitwise. Tracking it in even again' : 'Tracking it in even again'); onClose() } })
  return (
    <Dialog open onClose={onClose} title="Track this bill in even again?"
      footer={<>
        <Button variant="secondary" onClick={onClose}>Keep in Splitwise</Button>
        <Button loading={unlink.isPending} onClick={() => go(alsoDelete)}>Track in even</Button>
      </>}>
      <div className="flex flex-col gap-4 text-[16px]">
        <p>Who owes what comes back to even, with Paid toggles and share links.</p>
        <label className="flex min-h-11 cursor-pointer items-start gap-2.5 text-[15px]">
          <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0 accent-cobalt" checked={alsoDelete} onChange={(e) => setAlsoDelete(e.target.checked)} />
          <span>Also delete it in Splitwise, so nobody is asked twice</span>
        </label>
        {err && (
          <Notice tone="warn" action={alsoDelete ? <Button variant="quiet" className="-my-2.5" loading={unlink.isPending} onClick={() => go(false)}>Track in even only</Button> : undefined}>
            {err.message}{alsoDelete ? ' You can still bring it back here and delete it in Splitwise yourself.' : ''}
          </Notice>
        )}
      </div>
    </Dialog>
  )
}
