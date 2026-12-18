import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <div className="rounded-2xl border border-border bg-surface p-8 text-center max-w-md mx-auto my-12 space-y-4">
      <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
        404
      </p>
      <h1 className="font-display text-2xl font-bold text-text">
        Page not found
      </h1>
      <p className="text-sm text-text-muted">
        That route does not exist in AceOS. Head back to add your study material or inspect the sample session.
      </p>
      <Link
        to="/sources"
        className="inline-flex min-h-[44px] items-center justify-center rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover transition"
      >
        Go to Add sources
      </Link>
    </div>
  )
}
