import { createPortal } from 'react-dom';
import { useCompanies } from '../../auth/CompaniesProvider';
import { fmtAd } from '../../lib/format';
import { npr } from './shared';

const UNIT = { day: 'days', hour: 'hours', job: 'jobs' };

/**
 * One wage slip per worker of a wage sheet, for printing (styles.css `.hj-print-area`: shown only when printing, and
 * then alone on the page). Rendered at the end of the document so no page layout around it is printed.
 */
export function WageSlips({ p }) {
  const { active } = useCompanies() ?? {};
  return createPortal(
    <div className="hj-print-area" aria-hidden>
      {p.lines.map((l) => (
        <section key={l.id} className="hj-slip">
          <header>
            <strong>{active?.name ?? 'Wage slip'}</strong>
            <span>
              Wage slip · {fmtAd(p.from)} – {fmtAd(p.to)}
            </span>
          </header>
          <dl>
            <dt>Worker</dt>
            <dd>
              {l.employee ?? l.description}
              {l.employeeCode ? ` (${l.employeeCode})` : ''}
            </dd>
            <dt>Worked</dt>
            <dd>{l.quantity != null ? `${Number(l.quantity)} ${UNIT[l.unit] ?? l.unit ?? ''} × ${npr(l.rate)}` : '—'}</dd>
            <dt>Overtime</dt>
            <dd>{Number(l.otHours) ? `${Number(l.otHours)} hours × ${npr(l.otRate)}` : '—'}</dd>
            <dt>Earned</dt>
            <dd>{npr(l.amount)}</dd>
            <dt>TDS withheld</dt>
            <dd>{npr(l.tds)}</dd>
            <dt>To pay</dt>
            <dd>
              <strong>{npr(l.net)}</strong>
            </dd>
            {l.adjustReason ? (
              <>
                <dt>Note</dt>
                <dd>{l.adjustReason}</dd>
              </>
            ) : null}
            <dt>Status</dt>
            <dd>
              {p.status === 'paid' ? `Paid on ${fmtAd(p.paidOn)}` : p.status === 'approved' ? 'Approved, to pay' : 'Not approved yet'}
            </dd>
          </dl>
          <footer>
            <span>Received by</span>
            <span>Paid by</span>
          </footer>
        </section>
      ))}
    </div>,
    document.body,
  );
}
