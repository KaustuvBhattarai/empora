import { describe, expect, it } from 'vitest';
import { axisOf, follow, swipeDecision, threshold } from './swipe';

describe('axisOf', () => {
  it('waits until the finger has moved far enough to tell', () => {
    expect(axisOf(4, 3)).toBeNull();
    expect(axisOf(-9, 9)).toBeNull();
  });

  it('calls a clearly sideways move a swipe and anything else a scroll', () => {
    expect(axisOf(30, 5)).toBe('x');
    expect(axisOf(-30, 10)).toBe('x');
    expect(axisOf(12, 11)).toBe('y');
    expect(axisOf(2, -40)).toBe('y');
  });
});

describe('threshold', () => {
  it('is about a third of the card, within 88 and 140 px', () => {
    expect(threshold(358)).toBe(125);
    expect(threshold(200)).toBe(88);
    expect(threshold(1000)).toBe(140);
    expect(threshold(undefined)).toBe(88);
  });
});

describe('follow', () => {
  it('moves with the finger up to the threshold and pulls firmer after it', () => {
    expect(follow(50, 100)).toBe(50);
    expect(follow(-100, 100)).toBe(-100);
    expect(follow(200, 100)).toBe(130);
    expect(follow(-200, 100)).toBe(-130);
  });
});

describe('swipeDecision', () => {
  it('asks to approve on a long swipe right and to reject on a long swipe left', () => {
    expect(swipeDecision(130, 358)).toBe('approve');
    expect(swipeDecision(-125, 358)).toBe('reject');
  });

  it('asks for nothing on a short swipe', () => {
    expect(swipeDecision(124, 358)).toBeNull();
    expect(swipeDecision(-60, 358)).toBeNull();
    expect(swipeDecision(0, 358)).toBeNull();
  });
});
