import qrcode from 'qrcode-generator'
import { useMemo, useState } from 'react'
import { Button } from '@/components/Button'
import { Notice } from '@/components/Display'
import { useToast } from '@/components/Feedback'
import { Icon } from '@/components/Icon'
import { useFriendLink, useResetFriendLink } from '@/data/queries'

export const friendLinkUrl = (token: string) => `${window.location.origin}/f/${token}`

/** The QR code as one SVG path (crisp at any size, ink on paper, no canvas). */
function QrCode({ text, size = 176 }: { text: string; size?: number }) {
  const { d, n } = useMemo(() => {
    const qr = qrcode(0, 'M')
    qr.addData(text)
    qr.make()
    const count = qr.getModuleCount()
    let path = ''
    for (let r = 0; r < count; r++) for (let c = 0; c < count; c++) if (qr.isDark(r, c)) path += `M${c + 2} ${r + 2}h1v1h-1z`
    return { d: path, n: count + 4 }
  }, [text])
  return (
    <svg role="img" aria-label="QR code of your friend link" width={size} height={size} viewBox={`0 0 ${n} ${n}`}
      shapeRendering="crispEdges" className="rounded-[var(--radius-control)] border border-rule bg-white text-ink">
      <path d={d} fill="currentColor" />
    </svg>
  )
}

/**
 * Your friend link: whoever opens it while signed in becomes your friend at once (sharing it is
 * your yes). For "we're at the table": they scan, tap Add, done. Reset kills the old link.
 */
export function FriendLinkCard({ resettable = false }: { resettable?: boolean }) {
  const link = useFriendLink()
  const reset = useResetFriendLink()
  const toast = useToast()
  const [confirming, setConfirming] = useState(false)

  if (link.isError) return <Notice tone="danger">Couldn’t load your friend link. Try again in a moment.</Notice>
  if (!link.data) return <div className="h-[176px] w-[176px] rounded-[var(--radius-control)] bg-mist" aria-label="Loading your friend link" />
  const url = friendLinkUrl(link.data.token)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast('Link copied')
    } catch {
      toast('Couldn’t copy. Long-press the link instead.', 'danger')
    }
  }
  const share = async () => {
    try {
      await navigator.share({ title: 'Add me on even', url })
    } catch {
      /* closed the share sheet */
    }
  }

  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:gap-5">
      <QrCode text={url} />
      <div className="flex min-w-0 flex-col gap-2.5">
        <p className="text-[15px]">They scan it or open the link, tap <span className="font-semibold">Add</span>, and you’re friends. No waiting.</p>
        <p className="num break-all text-[14px] font-semibold text-ink-2">{url}</p>
        <div className="flex flex-wrap gap-x-5">
          <Button variant="quiet" icon={<Icon name="link" size={18} />} onClick={() => void copy()}>Copy link</Button>
          {typeof navigator.share === 'function' && (
            <Button variant="quiet" icon={<Icon name="share" size={18} />} onClick={() => void share()}>Share</Button>
          )}
          {resettable && !confirming && (
            <Button variant="quiet" onClick={() => setConfirming(true)}>Reset link</Button>
          )}
        </div>
        {confirming && (
          <Notice
            tone="warn"
            action={
              <span className="-my-2.5 flex shrink-0 gap-3">
                <Button variant="quiet" onClick={() => setConfirming(false)}>Keep</Button>
                <Button variant="quiet" loading={reset.isPending}
                  onClick={() => reset.mutate(undefined, { onSuccess: () => { setConfirming(false); toast('New link made. The old one no longer works') } })}>
                  Reset
                </Button>
              </span>
            }
          >
            The old link and QR stop working. Friends you have stay.
          </Notice>
        )}
      </div>
    </div>
  )
}
