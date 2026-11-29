import { Skeleton } from '@mantine/core';

/** Requests on their way: placeholders shaped like the cards, announced once to screen readers. */
export function CardSkeleton({ count = 3, label = 'Loading your approvals' }) {
  return (
    <div className="hj-ap-list" aria-busy="true" aria-live="polite">
      <span className="hj-visually-hidden">{label}…</span>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="hj-ap-skeleton" aria-hidden="true">
          <div className="hj-ap-skeleton-head">
            <Skeleton circle height={40} />
            <div style={{ flex: 1 }}>
              <Skeleton height={12} width="32%" radius="xl" />
              <Skeleton height={10} width="22%" radius="xl" mt={8} />
            </div>
          </div>
          <div className="hj-ap-skeleton-body">
            <div style={{ flex: 1 }}>
              <Skeleton height={14} width="46%" radius="xl" />
              <Skeleton height={10} width="64%" radius="xl" mt={10} />
              <Skeleton height={10} width="38%" radius="xl" mt={8} />
            </div>
            <Skeleton className="hj-ap-skeleton-cal" height={96} radius={16} />
          </div>
        </div>
      ))}
    </div>
  );
}
