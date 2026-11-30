import { describe, expect, it } from 'vitest';
import { FILE_ACCEPT, fileType, withType } from './files';

describe('file uploads', () => {
  it('takes Word files and GIFs as Rigo does', () => {
    expect(FILE_ACCEPT).toContain('.docx');
    expect(FILE_ACCEPT).toContain('application/msword');
    expect(FILE_ACCEPT).toContain('image/gif');
  });

  it('names the type from the extension when the browser does not', () => {
    expect(fileType('Appointment letter.DOCX', '')).toBe('application/vnd.openxmlformats-officedocument.wordprocessingml.document');
    expect(fileType('letter.doc', 'application/octet-stream')).toBe('application/msword');
    expect(fileType('scan.pdf', 'application/pdf')).toBe('application/pdf');
    expect(fileType('setup.exe', '')).toBe('');
  });

  it('puts that type in the data URL', () => {
    expect(withType('data:application/octet-stream;base64,UEsDBA==', 'application/msword')).toBe('data:application/msword;base64,UEsDBA==');
    expect(withType('data:;base64,UEsDBA==', 'application/msword')).toBe('data:application/msword;base64,UEsDBA==');
    expect(withType('data:image/png;base64,iVBO', '')).toBe('data:image/png;base64,iVBO');
  });
});
