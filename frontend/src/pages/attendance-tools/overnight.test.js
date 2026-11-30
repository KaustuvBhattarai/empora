import { describe, expect, it } from 'vitest';
import { changedMoves, choiceOf, moveBody, punchText } from './overnight';

const MORNING = '2026-09-22';

describe('night shifts', () => {
  it('reads where a punch is now', () => {
    expect(choiceOf({ direction: 'out', movedTo: '2026-09-21' }, MORNING)).toBe('prev_out');
    expect(choiceOf({ direction: 'in', movedTo: null }, MORNING)).toBe('in');
    expect(choiceOf({ direction: 'unknown', movedTo: null }, MORNING)).toBeNull();
  });

  it('turns a RigoHR place into a move', () => {
    expect(moveBody('prev_out', MORNING, 'night duty')).toEqual({ localDate: '2026-09-21', direction: 'out', reason: 'night duty' });
    expect(moveBody('in', MORNING, 'x')).toEqual({ localDate: MORNING, direction: 'in', reason: 'x' });
  });

  it('sends only the punches whose place changed', () => {
    const groups = [
      {
        day: MORNING,
        punches: [
          { id: 'a', direction: 'unknown' },
          { id: 'b', direction: 'in' },
        ],
      },
    ];
    expect(changedMoves(groups, { a: 'prev_out', b: 'in' })).toEqual([{ id: 'a', day: MORNING, choice: 'prev_out' }]);
    expect(punchText({ time: '06:10', direction: 'out', movedTo: '2026-09-21' }, MORNING)).toBe('06:10 out (previous day)');
  });
});
