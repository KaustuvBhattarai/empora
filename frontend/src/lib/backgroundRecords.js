/*
 * Rigo's Education & Training records beyond education and experience (docs/rigo-parity CH-11): skills with a level,
 * languages with fluency, references, seminars, publications, extra activities and awards. Option lists keep Rigo's
 * words; the server stores the values (empora/people/serializers.py).
 */

const opts = (pairs) => pairs.map(([value, label]) => ({ value, label }));

export const SKILL_LEVELS = opts([
  ['beginner', 'Beginner'],
  ['intermediate', 'Intermediate'],
  ['advanced', 'Advanced'],
  ['expert', 'Expert'],
]);
export const SPEAKING = opts([
  ['fluent', 'Fluent'],
  ['excellent', 'Excellent'],
  ['good', 'Good'],
  ['understand', 'Understand'],
]);
export const WRITING = opts([
  ['excellent', 'Excellent'],
  ['very_good', 'Very good'],
  ['good', 'Good'],
  ['average', 'Average'],
  ['none', 'None'],
]);
export const PUBLICATION_TYPES = opts([
  ['book', 'Book'],
  ['magazine_article', 'Printed magazine article'],
  ['online_article', 'Online article'],
  ['research_paper', 'Research paper'],
]);
export const DURATION_UNITS = opts([
  ['year', 'Years'],
  ['month', 'Months'],
  ['week', 'Weeks'],
  ['day', 'Days'],
]);
export const GRADE_TYPES = opts([
  ['percent', '%'],
  ['gpa', 'GPA'],
]);
export const MONTHS = opts(
  ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'].map((m, i) => [
    String(i + 1),
    m,
  ]),
);
export const FACULTIES = [
  'Management',
  'Arts',
  'Science',
  'Civil',
  'Mechanical',
  'Electrical',
  'Information Technology',
  'Public Administration',
  'Education',
  'Humanities',
];
export const COUNTRIES = [
  'Nepal',
  'India',
  'China',
  'Bangladesh',
  'Bhutan',
  'Sri Lanka',
  'Pakistan',
  'Japan',
  'South Korea',
  'Malaysia',
  'Singapore',
  'Thailand',
  'Qatar',
  'United Arab Emirates',
  'Saudi Arabia',
  'Australia',
  'New Zealand',
  'United Kingdom',
  'Germany',
  'France',
  'United States',
  'Canada',
  'Russia',
];
export const LANGUAGES = [
  'Nepali',
  'English',
  'Hindi',
  'Maithili',
  'Bhojpuri',
  'Newari',
  'Tamang',
  'Tharu',
  'Magar',
  'Doteli',
  'Rai',
  'Limbu',
];

/** Sections kept as lists of records, in the order the profile shows them. */
export const BACKGROUND_SECTIONS = ['references', 'seminars', 'publications', 'activities', 'awards'];

export const BLANK = {
  references: { name: '', organisation: '', jobTitle: '', email: '', phone: '' },
  seminars: { organiser: '', country: 'Nepal', place: '', duration: null, durationUnit: 'day', fromDate: null, toDate: null, note: '' },
  publications: { type: 'book', name: '', publisher: '', country: 'Nepal', year: null },
  activities: { name: '', level: null, note: '' },
  awards: { name: '', givenBy: '', month: null, year: null, cashPrize: null, note: '', fileId: null },
};
export const ADD_LABEL = {
  references: 'Add a reference',
  seminars: 'Add a seminar',
  publications: 'Add a publication',
  activities: 'Add an activity',
  awards: 'Add an award',
};
export const EMPTY_TEXT = {
  references: 'No references recorded.',
  seminars: 'No seminars recorded.',
  publications: 'No publications recorded.',
  activities: 'No extra activities recorded.',
  awards: 'No awards recorded.',
};

const label = (list, v) => list.find((o) => o.value === v)?.label ?? v ?? null;
const monthName = (m) => (m ? label(MONTHS, String(m)) : null);
const join = (parts, sep = ' · ') => parts.filter((x) => x !== null && x !== undefined && x !== '').join(sep);

/** One record as a title and a line of detail, for the profile and the CV. Dates go through `fmt` (BS). */
export function recordLine(section, x, fmt = (d) => d) {
  switch (section) {
    case 'references':
      return { title: join([x.name, x.jobTitle], ', '), detail: join([x.organisation, x.email, x.phone]) };
    case 'seminars': {
      const span = join([x.fromDate ? fmt(x.fromDate) : null, x.toDate ? fmt(x.toDate) : null], ' to ');
      const length = x.duration ? `${x.duration} ${(label(DURATION_UNITS, x.durationUnit) ?? '').toLowerCase()}`.trim() : null;
      return { title: x.organiser, detail: join([join([x.place, x.country], ', '), span, length, x.note]) };
    }
    case 'publications':
      return { title: x.name, detail: join([label(PUBLICATION_TYPES, x.type), x.publisher, x.country, x.year]) };
    case 'activities':
      return { title: x.name, detail: join([label(SKILL_LEVELS, x.level), x.note]) };
    case 'awards':
      return {
        title: x.name,
        detail: join([
          x.givenBy,
          join([monthName(x.month), x.year], ' '),
          x.cashPrize ? `Cash prize Rs ${Number(x.cashPrize).toLocaleString('en-IN')}` : null,
          x.note,
        ]),
      };
    default:
      return { title: '', detail: '' };
  }
}

/** A skill as "Communication (Advanced)"; a language as "Nepali (mother tongue) · speaks Fluent · writes Good". */
export const skillText = (s) => (typeof s === 'string' ? s : join([s.name, s.level ? `(${label(SKILL_LEVELS, s.level)})` : null], ' '));
export function languageText(l) {
  if (typeof l === 'string') return l;
  return join([
    join([l.language, l.motherTongue ? '(mother tongue)' : null], ' '),
    l.speaking ? `speaks ${label(SPEAKING, l.speaking)}` : null,
    l.writing ? `writes ${label(WRITING, l.writing)}` : null,
  ]);
}

/** The grade as recorded: "72%" or "GPA 3.6". */
export function educationGrade(e) {
  if (!e.result) return null;
  return e.gradeType === 'percent' ? `${e.result}%` : e.gradeType === 'gpa' ? `GPA ${e.result}` : e.result;
}
export const passedText = (e) => (e.endYear ? join(['Passed', monthName(e.passedMonth), e.endYear], ' ') : null);
