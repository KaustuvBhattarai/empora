import { describe, expect, it } from 'vitest';
import { caseQuery, ladderBody, nextStep, nextWrittenLevel, stepBody, stepForm, stepReady, tabData } from './disciplinaryLadder';

describe('disciplinary ladder', () => {
  it('shows the tabs with plain counts', () => {
    expect(tabData({ open: 2, written: 1 }).map((t) => t.label)).toEqual([
      'Open 2',
      'Counselling 0',
      'Verbal 0',
      'Written 1',
      'Take action 0',
      'Closed 0',
    ]);
  });

  it('suggests the next rung, staying on Written until its levels are used', () => {
    const levels = ['First', 'Second'];
    expect(nextStep('open', [], levels)).toBe('counselling');
    expect(nextStep('verbal', [], levels)).toBe('written');
    expect(nextStep('written', [{ kind: 'written', level: 1 }], levels)).toBe('written');
    expect(nextStep('written', [{ kind: 'written', level: 2 }], levels)).toBe('action');
    expect(nextStep('action', [], levels)).toBe('close');
    expect(nextWrittenLevel([{ kind: 'written', level: 1 }], levels)).toBe(2);
    expect(nextWrittenLevel([{ kind: 'written', level: 2 }], levels)).toBe(2);
  });

  it('asks each step for what it needs and sends only that', () => {
    const w = { ...stepForm('written', { today: '2026-11-30', steps: [], levels: ['First'] }), note: 'Late again' };
    expect(w.level).toBe(1);
    expect(stepReady(w)).toBe(false);
    expect(stepReady({ ...w, delivery: 'email' })).toBe(true);
    expect(stepBody({ ...w, delivery: 'email', by: ' Ram ' })).toEqual({
      kind: 'written',
      date: '2026-11-30',
      note: 'Late again',
      by: 'Ram',
      level: 1,
      delivery: 'email',
    });
    const a = { ...stepForm('action', { today: '2026-11-30' }), note: 'n', stageId: 's', effectiveFrom: '2026-12-01' };
    expect(stepReady({ ...a, effectiveTo: '2026-11-01' })).toBe(false);
    expect(stepBody({ ...a, effectiveTo: '2027-12-01', file: { id: 'f' } })).toMatchObject({ stageId: 's', fileId: 'f', force: false });
    expect(stepBody({ ...stepForm('close', { today: '2026-11-30' }), note: 'Done', by: 'x' })).toEqual({
      kind: 'close',
      date: '2026-11-30',
      note: 'Done',
    });
  });

  it('cleans the ladder settings and the list query', () => {
    expect(ladderBody({ names: { counselling: ' ', verbal: 'Oral warning' }, writtenLevels: ['First', ' ', 'Final '] })).toEqual({
      names: { counselling: 'Counselling', verbal: 'Oral warning', written: 'Written warning', action: 'Take action' },
      writtenLevels: ['First', 'Final'],
    });
    expect(caseQuery({ tab: 'nope', title: ' theft ', level: '' })).toEqual({ ladder: 'open', title: 'theft' });
  });
});
