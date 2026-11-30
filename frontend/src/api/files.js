import { post } from './client';

export const FILE_MAX_BYTES = 4 * 1024 * 1024;
/** A leave request takes up to 5 MB, as in Rigo (LV-9); every other purpose keeps 4 MB. */
export const LEAVE_FILE_MAX_BYTES = 5 * 1024 * 1024;
const LARGER = { leave_certificate: LEAVE_FILE_MAX_BYTES };
/** The most bytes a file for this purpose may have. */
export const maxBytesFor = (purpose) => LARGER[purpose] ?? FILE_MAX_BYTES;
const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const DOC = 'application/msword';
// PDF, images and Word, as Rigo takes them (docs/rigo-parity CH-24). The server checks each file's real type.
export const FILE_ACCEPT = `application/pdf,image/jpeg,image/png,image/webp,image/gif,${DOC},${DOCX},.doc,.docx`;
export const FILE_TYPES_TEXT = 'PDF, JPG, PNG, WebP, GIF, DOC or DOCX, up to 4 MB';
export const LEAVE_FILE_TYPES_TEXT = 'PNG, JPG, GIF, WebP, PDF, DOC or DOCX, up to 5 MB';

const BY_EXTENSION = {
  pdf: 'application/pdf',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  gif: 'image/gif',
  doc: DOC,
  docx: DOCX,
};

/** The type to send for a file: what the browser says, or (when it says nothing useful, as some do for Word) its extension's. */
export function fileType(name, browserType) {
  if (browserType && browserType !== 'application/octet-stream') return browserType;
  const ext = String(name ?? '')
    .toLowerCase()
    .split('.')
    .pop();
  return BY_EXTENSION[ext] ?? browserType ?? '';
}

/** A data: URL whose type is `fileType`, so the server can match it against the file's own bytes. */
export function withType(dataUrl, type) {
  if (!type) return dataUrl;
  return dataUrl.replace(/^data:[^;,]*(;base64,)/, `data:${type}$1`);
}

export function fileToDataUrl(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(withType(String(r.result), fileType(file.name, file.type)));
    r.onerror = () => reject(new Error('The file could not be read.'));
    r.readAsDataURL(file);
  });
}

/** Upload one PDF, image or Word file (max 4 MB, 5 MB for a leave request); attach the returned id to the record that needs it. */
export async function uploadFile(file, purpose) {
  const max = maxBytesFor(purpose);
  if (file.size > max) throw new Error(`The file is too large (max ${max / 1024 / 1024} MB).`);
  const r = await post('/files', { purpose, filename: file.name, dataUrl: await fileToDataUrl(file) });
  return r.file;
}
