import { Link } from 'react-router'
import { Wordmark } from '@/components/Brand'

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2 border-t border-rule pt-4">
      <h2 className="display-sm text-lg">{title}</h2>
      <div className="flex flex-col gap-2 text-[16px] leading-relaxed">{children}</div>
    </section>
  )
}

/** Plain-words privacy notice (public). Splitwise's API terms ask apps that connect to say what's below. */
export default function PrivacyPage() {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-[680px] flex-col gap-6 px-6 pb-12 pt-10">
      <Link to="/" aria-label="even, home" className="self-start"><Wordmark /></Link>
      <h1 className="display text-[32px] leading-tight">Privacy</h1>
      <p className="text-[16px] text-ink-2">Last updated 20 December 2026. even is a small, free, invite-only app for splitting bills.</p>

      <Part title="What we keep">
        <p>Your name, email and user id; the people you split with (names only, unless they have an account); your bills, their items and who had what; and what’s been paid. Receipt photos are kept for 90 days, then deleted.</p>
        <p>Scans are read by Azure Document Intelligence and an AI model to find the items. Nothing is sold, and there are no ads or trackers.</p>
      </Part>

      <Part title="Who sees it">
        <p>Your bills are yours. A bill is shared with the accounts on it, and a share link shows what that link is for. Friends can find you by your exact email or user id, unless you turn “Friends can find me” off.</p>
      </Part>

      <Part title="Splitwise (only if you connect it)">
        <p>Connecting Splitwise is optional and done by you, once. We then store an access token for your Splitwise account, encrypted, on our server only. We use it only when you ask: to list your Splitwise friends and groups so you can choose who’s who, and to add, update or delete the expense for a bill you send.</p>
        <p>We remember which of your people is which Splitwise friend, so the next bill needs no matching. What you send to Splitwise is then covered by Splitwise’s own privacy statement. Splitwise may collect data about how even uses its API, and may use it for its own purposes.</p>
        <p>Disconnect any time in Account. That deletes the token and every match at once. Bills you sent stay in Splitwise until you delete them there, or from the bill in even.</p>
      </Part>

      <Part title="Deleting things">
        <p>You can delete bills and people from the app. To close your account and erase everything, ask the person who invited you (the admin), and it’s done within 30 days.</p>
      </Part>

      <p className="border-t border-rule pt-4 text-[15px] text-ink-2">even isn’t made by, or endorsed by, Splitwise.</p>
    </main>
  )
}
