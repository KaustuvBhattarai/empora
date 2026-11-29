import { Skeleton } from '@mantine/core';
import './pay.css';

/*
 * Placeholders in the shape of what is coming, so the page does not jump when the payslips arrive. They shimmer
 * (styles.css) and are announced once to screen readers.
 */

function Rows({ n }) {
  return Array.from({ length: n }, (_, i) => (
    <div key={i} style={{ display: 'flex', justifyContent: 'space-between', gap: 16, padding: '16px 24px' }}>
      <Skeleton height={14} width="34%" radius="sm" />
      <Skeleton height={14} width="22%" radius="sm" />
    </div>
  ));
}

/** The list page: the hero card, the year's totals and a few earlier months. */
export function PayslipsSkeleton() {
  return (
    <div aria-busy="true" aria-live="polite">
      <span className="hj-visually-hidden">Loading payslips…</span>
      <div className="hj-pay-overview">
        <div className="hj-pay-overview-grid">
          <Skeleton height={340} radius="lg" />
          <Skeleton height={340} radius="lg" />
        </div>
      </div>
      <Skeleton height={16} width={140} radius="sm" mt={32} mb={16} />
      <div className="hj-pay-card">
        <Rows n={3} />
      </div>
    </div>
  );
}

/** One payslip: the net pay card and the two lists. */
export function PayslipSkeleton() {
  return (
    <div aria-busy="true" aria-live="polite" style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <span className="hj-visually-hidden">Loading the payslip…</span>
      <Skeleton height={300} radius="lg" />
      <div className="hj-pay-pair">
        <div className="hj-pay-card">
          <Rows n={4} />
        </div>
        <div className="hj-pay-card">
          <Rows n={4} />
        </div>
      </div>
    </div>
  );
}
