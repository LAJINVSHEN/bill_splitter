import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { Button } from '@/components/Button'
import { Meter, PageTitle, SectionTitle } from '@/components/Display'
import { useToast } from '@/components/Feedback'
import { Icon } from '@/components/Icon'
import { useFxRates, useMe, useUpdateMe, useUsage } from '@/data/queries'
import { PasswordDialog, RateDialog, TextDialog, type RateDraft } from '@/features/account/AccountDialogs'
import { rateRows } from '@/features/account/rates'
import { FriendLinkCard } from '@/features/people/FriendLink'
import { SplitwiseAccount } from '@/features/splitwise/SplitwiseAccount'
import { LoadError } from '@/features/home/BillList'
import { dayOf } from '@/features/home/format'
import { scanPauseText } from '@/features/home/scanPause'
import { ApiError } from '@/lib/api'
import { authClient } from '@/lib/auth'
import { cn } from '@/lib/cn'
import { env } from '@/lib/env'
import { CURRENCIES } from '@/lib/money'

type Open = null | 'name' | 'note' | 'password' | { rate: RateDraft }

function Row({ label, children, htmlFor }: { label: ReactNode; children?: ReactNode; htmlFor?: string }) {
  return (
    <li className="flex min-h-[52px] items-center justify-between gap-3 border-b border-rule py-1">
      {htmlFor ? (
        <label htmlFor={htmlFor} className="shrink-0 text-base font-medium">
          {label}
        </label>
      ) : (
        <span className="shrink-0 text-base font-medium">{label}</span>
      )}
      {children}
    </li>
  )
}

function Section({ id, title, action, children }: { id: string; title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={id}>
      <SectionTitle id={id} action={action}>
        {title}
      </SectionTitle>
      <ul className="border-t-[1.5px] border-ink">{children}</ul>
    </section>
  )
}

export default function AccountPage() {
  const me = useMe()
  const usage = useUsage()
  const rates = useFxRates()
  const update = useUpdateMe()
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const user = me.data
  const home = user?.default_currency ?? 'SGD'
  // "Add JPY rate" on Home lands here with ?rate=JPY: start with that dialog open (me is cached by the guard).
  const [open, setOpen] = useState<Open>(() => {
    const asked = params.get('rate')?.toUpperCase()
    return asked ? { rate: { base: asked, quote: asked === home ? 'USD' : home, rate: '', existing: false } } : null
  })
  const [signingOut, setSigningOut] = useState(false)
  const close = () => {
    setOpen(null)
    if (params.has('rate')) setParams({}, { replace: true })
  }

  if (!user) return null
  const paused = scanPauseText(usage.data)
  const legacy = !user.email || user.email.endsWith(`@${env.authEmailDomain}`)
  const hasNote = user.payment_note !== undefined

  async function setCurrency(code: string) {
    try {
      await update.mutateAsync({ default_currency: code })
      toast(`Home currency is now ${code}`)
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Couldn’t change the currency. Try again.', 'danger')
    }
  }

  async function signOut() {
    setSigningOut(true)
    try {
      await authClient.signOut()
    } finally {
      navigate('/login', { replace: true })
    }
  }

  return (
    <div className="flex flex-col gap-7 md:gap-9">
      <PageTitle sub={`@${user.username}${user.role === 'admin' ? ' · admin' : ''}`}>{user.display_name}</PageTitle>

      {/* Desktop: two settings columns side by side instead of one narrow column and a void. */}
      <div className="grid gap-7 md:gap-9 xl:grid-cols-2 xl:items-start xl:gap-x-[var(--app-gutter)]">
        <div className="flex min-w-0 flex-col gap-7 md:gap-9">
          {usage.data && (
            <section aria-labelledby="scans-title" className="flex flex-col gap-2">
              <div className="flex items-baseline justify-between gap-3">
                <h2 id="scans-title" className="text-[15px] font-semibold">
                  Scans this month
                </h2>
                <span className="num text-[15px] font-semibold">
                  {usage.data.pages_used} of {usage.data.pages_quota}
                </span>
              </div>
              <Meter
                value={usage.data.pages_used}
                max={usage.data.pages_quota}
                label="Scans used this month"
                tone={usage.data.scans_paused || usage.data.pages_used >= usage.data.pages_quota ? 'warn' : 'cobalt'}
              />
              {paused && <p className="text-[15px] font-semibold text-warn">{paused}</p>}
            </section>
          )}

          <Section id="money-title" title="Money">
            <Row label="Home currency" htmlFor="home-currency">
              {/* Shows just the code; the open list has full names. A native select under a label-sized face. */}
              <span className="relative inline-flex h-11 shrink-0 items-center gap-1.5 rounded-[var(--radius-control)] border-[1.5px] border-ink px-3 text-[15px] font-semibold focus-within:border-cobalt focus-within:ring-2 focus-within:ring-cobalt-soft">
                <span aria-hidden="true" className="num">{home}</span>
                <Icon name="next" size={16} className="rotate-90 text-ink-2" />
                <select
                  id="home-currency"
                  value={home}
                  disabled={update.isPending}
                  onChange={(e) => void setCurrency(e.target.value)}
                  className="absolute inset-0 h-full w-full cursor-pointer appearance-none opacity-0 disabled:cursor-default"
                >
                  {CURRENCIES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.code} — {c.name}
                    </option>
                  ))}
                </select>
              </span>
            </Row>
            {hasNote && (
              <Row label="How friends pay you">
                <Button variant="quiet" className="min-w-0 max-w-[55%] justify-end" onClick={() => setOpen('note')}>
                  <span className="truncate">{user.payment_note || 'Add'}</span>
                </Button>
              </Row>
            )}
          </Section>

          <section aria-labelledby="rates-title">
            <SectionTitle
              id="rates-title"
              action={
                <Button
                  variant="quiet"
                  onClick={() => setOpen({ rate: { base: home === 'USD' ? 'EUR' : 'USD', quote: home, rate: '', existing: false } })}
                >
                  Add rate
                </Button>
              }
            >
              Saved rates
            </SectionTitle>
            {rates.isError ? (
              <LoadError what="your rates" onRetry={() => void rates.refetch()} retrying={rates.isFetching} />
            ) : (
              <ul className="border-t-[1.5px] border-ink">
                {rates.data && rates.data.length === 0 && <li className="flex min-h-[52px] items-center border-b border-rule text-base text-ink-2">No saved rates</li>}
                {rateRows(rates.data ?? []).map((r) => (
                  <li key={`${r.base}-${r.quote}`} className="grid min-h-[52px] grid-cols-[minmax(0,1fr)_auto_44px] items-center gap-3 border-b border-rule">
                    <span className={cn('num truncate text-base', r.derived ? 'font-medium text-ink-2' : 'font-semibold')}>
                      1 {r.base} = {r.rate} {r.quote}
                    </span>
                    <span className="text-[14px] text-ink-2">{r.derived ? 'Inverse' : dayOf(r.updated_at)}</span>
                    {r.derived ? (
                      <span />
                    ) : (
                      <button
                        type="button"
                        aria-label={`Edit ${r.base} to ${r.quote} rate`}
                        onClick={() => setOpen({ rate: { base: r.base, quote: r.quote, rate: r.rate, existing: true } })}
                        className="grid h-11 w-11 place-items-center text-cobalt hover:text-cobalt-ink"
                      >
                        <Icon name="type" />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        {/* Who you are comes first (phones: on top; desktop: the left column). */}
        <div className="order-first flex min-w-0 flex-col gap-7 md:gap-9">
          {/* How friends find you: the exact email or user id (unless you'd rather not be found), or your link. */}
          <Section id="profile-title" title="Profile">
            <Row label="Name">
              <Button variant="quiet" className="min-w-0 max-w-[60%] justify-end" onClick={() => setOpen('name')}>
                <span className="truncate">{user.display_name}</span>
              </Button>
            </Row>
            <Row label="Your user id">
              <span className="num truncate text-base font-semibold">@{user.username}</span>
            </Row>
            {user.email && !user.email.endsWith(`@${env.authEmailDomain}`) && (
              <Row label="Email">
                <span className="min-w-0 truncate text-base font-semibold">{user.email}</span>
              </Row>
            )}
            <Row label="Friends can find me" htmlFor="discoverable">
              <input
                id="discoverable"
                type="checkbox"
                role="switch"
                checked={user.discoverable ?? true}
                disabled={update.isPending}
                onChange={(e) =>
                  update.mutate(
                    { discoverable: e.target.checked },
                    { onSuccess: (m) => toast(m.discoverable ? 'Friends can find you by email or user id' : 'Only people you ask can add you') },
                  )
                }
                className="peer h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-rule-2 transition-colors before:block before:h-5 before:w-5 before:translate-x-0.5 before:translate-y-0.5 before:rounded-full before:bg-white before:shadow before:transition-transform checked:bg-cobalt checked:before:translate-x-[22px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt"
              />
            </Row>
          </Section>

          <section aria-labelledby="flink-title" className="flex flex-col gap-3">
            <h2 id="flink-title" className="display-sm text-lg">Your friend link</h2>
            <FriendLinkCard resettable />
          </section>

          <SplitwiseAccount />

          <Section id="signin-title" title="Sign-in">
            {/* Google accounts have no password here; only the older username accounts do. */}
            {legacy && (
              <Row label="Password">
                <Button variant="quiet" onClick={() => setOpen('password')}>
                  Change
                </Button>
              </Row>
            )}
            {user.role === 'admin' && (
              <li className="flex min-h-[52px] items-center justify-between gap-3 border-b border-rule md:hidden">
                <span className="text-base font-medium">Accounts and limits</span>
                <Link to="/admin" className="inline-flex h-11 items-center text-[15px] font-bold text-cobalt">
                  Admin
                </Link>
              </li>
            )}
            <Row label="This device">
              <Button variant="danger" loading={signingOut} onClick={() => void signOut()}>
                Sign out
              </Button>
            </Row>
          </Section>
        </div>
      </div>

      {me.isError && <LoadError what="your account" onRetry={() => void me.refetch()} retrying={me.isFetching} />}
      <p className="text-[15px] text-ink-2">
        <Link to="/privacy" className="font-semibold text-cobalt hover:text-cobalt-ink">Privacy</Link>: what even keeps, and what it shares with Splitwise if you connect it.
      </p>

      {open === 'name' && (
        <TextDialog
          title="Your name"
          label="Name"
          initial={user.display_name}
          maxLength={60}
          onSave={(display_name) => update.mutateAsync({ display_name })}
          onClose={close}
        />
      )}
      {open === 'note' && (
        <TextDialog
          title="How friends pay you"
          label="Shown on your share links"
          placeholder="PayNow 9123 4567"
          initial={user.payment_note ?? ''}
          maxLength={200}
          optional
          onSave={(note) => update.mutateAsync({ payment_note: note || null })}
          onClose={close}
        />
      )}
      {open === 'password' && <PasswordDialog onClose={close} />}
      {open !== null && typeof open === 'object' && <RateDialog draft={open.rate} onClose={close} />}
    </div>
  )
}
