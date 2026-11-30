import { post } from './client';

export const FILE_MAX_BYTES = 4 * 1024 * 1024;
const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const DOC = 'application/msword';
// PDF, images and Word, as Rigo takes them (docs/rigo-parity CH-24). The server checks each file's real type.
export const FILE_ACCEPT = `application/pdf,image/jpeg,image/png,image/webp,image/gif,${DOC},${DOCX},.doc,.docx`;
export const FILE_TYPES_TEXT = 'PDF, JPG, PNG, WebP, GIF, DOC or DOCX, up to 4 MB';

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

/** Upload one PDF, image or Word file (max 4 MB); attach the returned id to the record that needs it. */
export async function uploadFile(file, purpose) {
  if (file.size > FILE_MAX_BYTES) throw new Error('The file is too large (max 4 MB).');
  const r = await post('/files', { purpose, filename: file.name, dataUrl: await fileToDataUrl(file) });
  return r.file;
}
