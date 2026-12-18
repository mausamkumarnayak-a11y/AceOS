export function ApprovalCard({ approval, onApprove, onReject, busy = false }) {
  if (!approval) return null

  const isResolved = approval.status === 'approved' || approval.status === 'rejected'

  return (
    <section className="rounded-2xl border border-accent bg-surface p-5 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-base font-semibold text-text">
          Needs your approval
        </h2>
        {isResolved && (
          <span
            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${
              approval.status === 'approved'
                ? 'bg-success-tint text-success-text'
                : 'bg-neutral-tint text-neutral-text'
            }`}
          >
            {approval.status === 'approved' ? 'Approved' : 'Rejected'}
          </span>
        )}
      </div>

      <div className="space-y-1">
        <p className="text-sm font-medium text-text break-all">{approval.action}</p>
        <p className="text-xs text-text-muted">
          Risk: {approval.risk}. {approval.reason}
        </p>
      </div>

      {!isResolved && (
        <div className="grid grid-cols-2 gap-2.5 pt-1">
          <button
            type="button"
            disabled={busy}
            onClick={onApprove}
            className="min-h-[44px] rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 transition cursor-pointer"
          >
            {busy ? 'Working...' : 'Approve'}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onReject}
            className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 disabled:opacity-50 transition cursor-pointer"
          >
            Reject
          </button>
        </div>
      )}
    </section>
  )
}
