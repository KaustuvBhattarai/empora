/**
 * A synthetic, seeded company for tests and for the dev-only demo chart: nodes shaped like the org-chart API's, with
 * Nepali and English names, titles, departments and branches, a mix of wide teams and deep chains, a second small
 * reporting tree, a few people with no manager, department and branch heads (some acting) and acting or deputation roles.
 * The same (n, seed) always gives the same company.
 */

/** A small, fast seeded random number generator: a function returning floats in [0, 1). */
export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const NEPALI_FIRST = (
  'Aarati Aashish Anil Anjali Bibek Bimala Binita Bishnu Deepa Dipendra Gita Hari Ishwor Kabita Kamal ' +
  'Kiran Krishna Laxmi Manish Menuka Nabin Nirmala Pooja Prakash Pratima Rabin Rajesh Ram Rita Roshan ' +
  'Sabina Sagar Sanjay Sarita Shanti Sita Sujan Sunita Suresh Sushma Ujjwal Yamuna'
).split(' ');
const NEPALI_LAST = (
  'Acharya Adhikari Bajracharya Basnet Bhandari Bhattarai Chaudhary Dahal Ghimire Gurung Joshi Karki ' +
  'Khadka KC Koirala Lama Limbu Magar Maharjan Neupane Pandey Poudel Rai Regmi Sharma Shrestha Subedi ' +
  'Tamang Thapa Tuladhar'
).split(' ');
const ENGLISH_FIRST = 'Alice Daniel Emma George Hannah James Laura Michael Olivia Peter Sophie Thomas'.split(' ');
const ENGLISH_LAST = 'Baker Clarke Evans Green Hughes Mitchell Morgan Parker Turner Walker'.split(' ');

const DEPARTMENTS = [
  { unit: 'Finance', chief: 'Chief Financial Officer', ic: ['Accountant', 'Senior Accountant', 'Finance Officer', 'Accounts Assistant'] },
  { unit: 'Human Resources', chief: 'Head of Human Resources', ic: ['HR Officer', 'HR Assistant', 'Payroll Officer', 'Recruiter'] },
  { unit: 'Operations', chief: 'Chief Operating Officer', ic: ['Operations Officer', 'Supervisor', 'Store Keeper', 'Driver'] },
  { unit: 'Sales and Marketing', chief: 'Head of Sales', ic: ['Sales Executive', 'Sales Officer', 'Marketing Officer', 'Field Executive'] },
  { unit: 'Information Technology', chief: 'Head of IT', ic: ['Software Engineer', 'Systems Administrator', 'IT Support Officer'] },
  { unit: 'Production', chief: 'Plant Director', ic: ['Production Officer', 'Machine Operator', 'Quality Inspector', 'Technician'] },
  {
    unit: 'Customer Service',
    chief: 'Head of Customer Service',
    ic: ['Customer Service Officer', 'Call Centre Agent', 'Help Desk Assistant'],
  },
  { unit: 'Legal and Compliance', chief: 'Company Secretary', ic: ['Legal Officer', 'Compliance Officer'] },
  { unit: 'Procurement', chief: 'Head of Procurement', ic: ['Purchase Officer', 'Procurement Assistant', 'Logistics Officer'] },
];
const MANAGER_TITLES = ['Senior Manager', 'Manager', 'Assistant Manager', 'Supervisor', 'Team Lead'];
const FUNCTIONAL = ['Payroll Lead', 'Recruitment Partner', 'Credit Analyst', 'Key Account Lead', 'Safety Champion', 'Data Steward'];
const BRANCHES = 'Kathmandu Lalitpur Pokhara Biratnagar Butwal Birgunj Nepalgunj Dhangadhi'.split(' ');
const HEAD_OFFICE = 'Kathmandu';

const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-');
const pad = (i) => String(i).padStart(5, '0');

/**
 * @param {number} n how many people.
 * @param {number} [seed]
 * @param {{ maxDepth?: number }} [opts] the deepest level (the top person is level 0); 9 by default.
 * @returns {Array<object>} API-shaped org chart nodes.
 */
export function makeFixture(n, seed = 1, opts = {}) {
  const count = Math.max(0, Math.floor(n));
  if (!count) return [];
  const maxDepth = Math.max(1, opts.maxDepth ?? 9);
  const rand = mulberry32(seed);
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];

  // Built top-down: managers wait in a queue with a planned team size and are staffed one team at a time. Taking the
  // newest manager most of the time makes some lines run deep; the planned sizes mix small, ordinary and very wide teams.
  const orphanCount = count >= 8 ? Math.min(5, Math.max(1, Math.round(count * 0.006))) : 0;
  const total = count - orphanCount;
  const parentOf = [];
  const depth = [];
  const kids = [];
  const add = (p) => {
    const i = parentOf.length;
    parentOf.push(p);
    depth.push(p < 0 ? 0 : depth[p] + 1);
    kids.push([]);
    if (p >= 0) kids[p].push(i);
    return i;
  };
  const spanFor = (d) => {
    if (d === 0) return 6 + Math.floor(rand() * 3);
    const r = rand();
    if (r < 0.08) return 15 + Math.floor(rand() * 26); // a call centre, a plant floor
    if (r < 0.25) return 1 + Math.floor(rand() * 3);
    return 3 + Math.floor(rand() * 6);
  };
  const queue = [[add(-1), spanFor(0)]];
  // A second, separate reporting line (a trust or a subsidiary that reports to nobody in the chart).
  const second = total >= 60 ? add(-1) : -1;
  if (second > 0) queue.push([second, 3 + Math.floor(rand() * 3)]);
  while (parentOf.length < total) {
    if (!queue.length) {
      // Every planned team is full: someone above the bottom level starts a new one.
      let j = 0;
      for (let tries = 0; tries < 20; tries++) {
        const k = Math.floor(rand() * parentOf.length);
        if (depth[k] < maxDepth) {
          j = k;
          break;
        }
      }
      queue.push([j, spanFor(depth[j])]);
    }
    const qi = rand() < 0.55 ? queue.length - 1 : Math.floor(rand() * queue.length);
    const [m, span] = queue.splice(qi, 1)[0];
    for (let s = 0; s < span && parentOf.length < total; s++) {
      const i = add(m);
      const d = depth[i];
      const manages = d >= maxDepth ? 0 : d <= 2 ? 0.45 : d <= 4 ? 0.3 : 0.18;
      if (rand() < manages) queue.push([i, spanFor(d)]);
    }
  }
  // People with no manager and no reports.
  while (parentOf.length < count) add(-1);

  const reports = kids.map((k) => k.length);

  const unitOf = new Array(count);
  const branchOf = new Array(count);
  const nodes = [];
  let deptTurn = 0;
  for (let i = 0; i < count; i++) {
    const p = parentOf[i];
    const top = p < 0;
    let dept;
    if (i === 0) dept = { unit: 'Executive Office', chief: 'Managing Director', ic: ['Executive Assistant'] };
    else if (i === second) dept = DEPARTMENTS[7];
    else if (top || p === 0) dept = DEPARTMENTS[deptTurn++ % DEPARTMENTS.length];
    else dept = unitOf[p];
    unitOf[i] = dept;
    // The top two levels sit at the head office; level 2 spreads out to the branches, and teams mostly stay together.
    if (top || depth[i] <= 1) branchOf[i] = HEAD_OFFICE;
    else if (depth[i] === 2) branchOf[i] = rand() < 0.5 ? pick(BRANCHES) : HEAD_OFFICE;
    else branchOf[i] = rand() < 0.85 ? branchOf[p] : pick(BRANCHES);

    const english = rand() < 0.15;
    const name = english ? `${pick(ENGLISH_FIRST)} ${pick(ENGLISH_LAST)}` : `${pick(NEPALI_FIRST)} ${pick(NEPALI_LAST)}`;
    let designation;
    if (i === 0) designation = 'Managing Director';
    else if ((p === 0 || i === second) && reports[i]) designation = dept.chief;
    else if (reports[i]) designation = MANAGER_TITLES[Math.min(MANAGER_TITLES.length - 1, Math.max(0, depth[i] - 2))];
    else designation = pick(dept.ic);

    const node = {
      id: `fx-${pad(i)}`,
      name_en: name,
      designation,
      functional_title: rand() < 0.15 ? pick(FUNCTIONAL) : null,
      has_avatar: false,
      unit_name: dept.unit,
      org_unit_id: `unit-${slug(dept.unit)}`,
      branch_id: `branch-${slug(branchOf[i])}`,
      branch_name: branchOf[i],
      manager_id: p >= 0 ? `fx-${pad(p)}` : null,
      parent_id: p >= 0 ? `fx-${pad(p)}` : null,
      is_head: false,
      head_of: null,
      head_acting: false,
      temp_assignment: null,
    };
    if (reports[i] && (i === 0 || p === 0 || i === second)) {
      node.is_head = true;
      node.head_of = dept.unit;
    } else if (reports[i] >= 2 && depth[i] === 2 && branchOf[i] !== HEAD_OFFICE) {
      node.is_head = true;
      node.head_of = `${branchOf[i]} branch`;
    }
    if (node.is_head && rand() < 0.2) node.head_acting = true;
    if (i > 0 && rand() < 0.03) {
      const acting = rand() < 0.7;
      node.temp_assignment = {
        kind: acting ? 'acting' : 'deputation',
        label: acting ? pick(MANAGER_TITLES) : `${pick(BRANCHES)} branch`,
        until: rand() < 0.5 ? null : `2027-0${1 + Math.floor(rand() * 9)}-15`,
      };
    }
    nodes.push(node);
  }
  return nodes;
}

/**
 * Open roles for a fixture: most anchored to someone with reports (the head who is hiring), a few with no anchor.
 * @returns {Array<{ id, title, designation, open, org_unit_id, unit_name, anchor_id }>}
 */
export function makeOpenRoles(nodes, count = 6, seed = 1) {
  const rand = mulberry32(seed ^ 0x5bd1e995);
  const managers = new Set(nodes.map((n) => n.manager_id).filter(Boolean));
  const anchors = nodes.filter((n) => managers.has(n.id));
  const out = [];
  for (let i = 0; i < count; i++) {
    const anchor = anchors.length && rand() < 0.8 ? anchors[Math.floor(rand() * anchors.length)] : null;
    const dept = DEPARTMENTS.find((d) => d.unit === anchor?.unit_name) ?? DEPARTMENTS[i % DEPARTMENTS.length];
    const title = dept.ic[Math.floor(rand() * dept.ic.length)];
    out.push({
      id: `req-${pad(i)}`,
      title,
      designation: title,
      open: 1 + Math.floor(rand() * 3),
      org_unit_id: `unit-${slug(dept.unit)}`,
      unit_name: dept.unit,
      anchor_id: anchor ? anchor.id : null,
    });
  }
  return out;
}
