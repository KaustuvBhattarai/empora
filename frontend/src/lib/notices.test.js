import { describe, expect, it } from 'vitest';
import { inlineParts, mediumText, noticeBlocks, noticeMissing, noticeRequest, popupImageUrl } from './notices';

const form = {
  title: ' Dashain ',
  body: ' Office closed ',
  audienceKind: 'department',
  audienceIds: ['d1', 'd2'],
  channels: ['email'],
  file: { id: 'f1' },
  pinned: false,
  requiresAck: true,
  expiresOn: '',
  popup: false,
};

describe('notices (EV-12)', () => {
  it('sends the targets, mediums, file and state for HR', () => {
    expect(noticeRequest(form, { isHr: true, status: 'draft' })).toEqual({
      title: 'Dashain',
      body: 'Office closed',
      audienceKind: 'department',
      audienceIds: ['d1', 'd2'],
      channels: ['email'],
      fileId: 'f1',
      pinned: false,
      requiresAck: true,
      expiresOn: null,
      popup: false,
      status: 'draft',
    });
    // A manager's notice goes to the team, published at once.
    const mgr = noticeRequest(form, { isHr: false, status: 'published' });
    expect(mgr.audienceKind).toBe('reports');
    expect(mgr).not.toHaveProperty('status');
    expect(mgr).not.toHaveProperty('channels');
  });

  it('sends the pop-up images only with a pop-up (EV-19)', () => {
    const popup = { ...form, popup: true, popupImageWeb: { id: 'w1' }, popupImageMobile: null };
    const b = noticeRequest(popup, { isHr: true, status: 'published' });
    expect([b.popupImageWebId, b.popupImageMobileId]).toEqual(['w1', null]);
    expect(noticeRequest({ ...popup, popup: false }, { isHr: true, status: 'draft' })).not.toHaveProperty('popupImageWebId');
    expect(popupImageUrl('n1', 'mobile')).toBe('/api/v1/engage/announcements/n1/popup-image/mobile');
  });

  it('says what is missing', () => {
    expect(noticeMissing({ ...form, audienceIds: [] }, true)).toBe('Choose who it is for');
    expect(noticeMissing({ ...form, title: ' ' }, true)).toBe('Add a subject');
    expect(noticeMissing(form, true)).toBeNull();
  });

  it('names the mediums, in-app first', () => {
    expect(mediumText(['email', 'sms'])).toBe('In-app, Office e-mail, SMS');
    expect(mediumText([])).toBe('In-app');
  });

  it('reads bold, italic, http links and lists, and nothing else', () => {
    expect(inlineParts('Read **this** and *that* at [the site](https://example.org)')).toEqual([
      { t: 'text', v: 'Read ' },
      { t: 'b', v: 'this' },
      { t: 'text', v: ' and ' },
      { t: 'i', v: 'that' },
      { t: 'text', v: ' at ' },
      { t: 'a', v: 'the site', href: 'https://example.org' },
    ]);
    expect(inlineParts('[x](javascript:alert(1))')).toEqual([{ t: 'text', v: '[x](javascript:alert(1))' }]);
    const blocks = noticeBlocks('Dear all,\nPlease note:\n\n- one\n- two\n\n1. first');
    expect(blocks.map((b) => b.type)).toEqual(['p', 'ul', 'ol']);
    expect(blocks[0].lines).toHaveLength(2);
    expect(blocks[1].items).toHaveLength(2);
  });
});
