import {
  IconActivityHeartbeat,
  IconAddressBook,
  IconBeach,
  IconBell,
  IconBuildingFactory2,
  IconBuildingSkyscraper,
  IconBuildingWarehouse,
  IconCalendar,
  IconCalendarClock,
  IconCalendarEvent,
  IconCalendarStats,
  IconCalendarTime,
  IconCash,
  IconCertificate,
  IconChartHistogram,
  IconClipboardCheck,
  IconClockCog,
  IconClockHour4,
  IconConfetti,
  IconDeviceDesktop,
  IconDoorExit,
  IconFileInvoice,
  IconFolder,
  IconHeadset,
  IconHome,
  IconHourglass,
  IconLayoutDashboard,
  IconLayoutKanban,
  IconListCheck,
  IconLuggage,
  IconMail,
  IconMessageQuestion,
  IconMoodSmile,
  IconPresentation,
  IconReceipt2,
  IconReceiptRefund,
  IconReportAnalytics,
  IconReportMoney,
  IconScale,
  IconSettings,
  IconSettingsDollar,
  IconShieldHeart,
  IconSitemap,
  IconSpeakerphone,
  IconTargetArrow,
  IconTrendingUp,
  IconUserCircle,
  IconUserPlus,
  IconUsers,
  IconUsersGroup,
  IconUserSearch,
} from '@tabler/icons-react';

/** The Tabler icon of each menu module (lib/navigation `icon` keys). One icon per module, used in the sidebar and
 * the command palette. */
export const NAV_ICONS = {
  home: IconHome,
  overview: IconLayoutDashboard,
  insights: IconChartHistogram,
  approvals: IconListCheck,
  group: IconBuildingSkyscraper,
  myAttendance: IconCalendarStats,
  myTeam: IconUsersGroup,
  timeOff: IconBeach,
  timesheet: IconHourglass,
  payslips: IconReceipt2,
  claims: IconReceiptRefund,
  growth: IconTrendingUp,
  tasks: IconLayoutKanban,
  askHr: IconMessageQuestion,
  directory: IconAddressBook,
  engage: IconConfetti,
  employees: IconUsers,
  relations: IconScale,
  helpdesk: IconHeadset,
  attendance: IconClockHour4,
  leave: IconCalendarEvent,
  rosters: IconCalendarTime,
  attendanceSetup: IconClockCog,
  payroll: IconCash,
  payrollSetup: IconSettingsDollar,
  expenses: IconReceiptRefund,
  contractorPayments: IconFileInvoice,
  contractorSetup: IconBuildingFactory2,
  hiring: IconUserPlus,
  performance: IconTargetArrow,
  reports: IconReportAnalytics,
  settings: IconSettings,
  profile: IconUserCircle,
  notifications: IconBell,
  // The HR menu laid out as RigoHR lays it out (lib/rigoNav), in Rigo's rail order.
  coreHr: IconUsersGroup,
  leaveTime: IconCalendarClock,
  travel: IconLuggage,
  shiftSchedule: IconCalendar,
  training: IconPresentation,
};

export function navIcon(key) {
  return NAV_ICONS[key] ?? IconLayoutDashboard;
}

/**
 * The icon for one group (card) of an HR-menu area, chosen from words in the group's heading (lib/rigoNav keeps Rigo's
 * headings). Pure and order-sensitive: the first rule whose pattern is in the heading wins, so the more specific rules
 * come first (pay reports before plain reports, devices before attendance). One icon per card in MenuPanel; a heading
 * with no match gets a neutral folder, so a new Rigo group still shows something sensible.
 */
const GROUP_ICON_RULES = [
  [/recruit|applicant|interview|requisition|\bats\b|candidate/, IconUserSearch],
  [/onboard|joining/, IconUserPlus],
  [/separation|exit|leaving|resign|clearance/, IconDoorExit],
  [/insurance/, IconShieldHeart],
  [/asset|facilit/, IconBuildingWarehouse],
  [/device|kiosk|data sync|\bagents?\b/, IconDeviceDesktop],
  [/organization|resource|\bsystem|access|structure/, IconSitemap],
  [/certificate/, IconCertificate],
  [/letter/, IconMail],
  [/survey|engagement|pulse|enps|red flag/, IconActivityHeartbeat],
  [/vibe|voice|feedback|appreciation|kudos|grievance/, IconMoodSmile],
  [/communication|notice|announce|popup|\bfeed\b/, IconSpeakerphone],
  [/(pay|salary|tax|retirement|fund).*(report|analytic|summary|statement|sheet|deposit|variance|trend|voucher|journal|abstract)|(report|statement|sheet|deposit|journal).*(pay|salary|tax)/, IconReportMoney],
  [/analytic|summary|trend|statistic|attrition|variance|\bcount\b/, IconChartHistogram],
  [/approval|assignment|\bevents?\b|request|data change|tracker/, IconClipboardCheck],
  [/overtime|penalty|payday|attendance|punch|timesheet|\btime\b|field visit|flexi|remote|exception/, IconClockHour4],
  [/leave|holiday|hourly|workday|sandwich|substitute/, IconBeach],
  [/pay|salary|\btax\b|income|deduction|allowance|bonus|loan|advance|\bcit\b|\bssf\b|\bpf\b|fund|wage/, IconCash],
  [/report|record/, IconReportAnalytics],
  [/option|setting|template|\btype\b|\brule|stage|committee|coverage|category|work site|office/, IconSettings],
  [/ksa|know your employee|\bkye\b|skill|abilit|milestone|acting|deputation|disciplinary|manager|reporting|workforce|operation|employee|staff|people|data import/, IconUsers],
];

export function groupIcon(label) {
  const hay = String(label ?? '').toLowerCase();
  for (const [re, Icon] of GROUP_ICON_RULES) if (re.test(hay)) return Icon;
  return IconFolder;
}
