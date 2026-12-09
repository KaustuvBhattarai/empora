/**
 * RigoHR's HR menu as Empora lays it out (lib/rigoNav): modules, areas, Rigo's groups and items in Rigo's order and
 * wording. `to` is the Empora page an item opens; `plan` the plan item that builds a screen Empora does not have yet;
 * `extra` marks an Empora page Rigo has no item for, placed in the closest group. Generated from the menu map
 * (docs/rigo-parity/menu-map.md, local); edit the map and regenerate rather than editing by hand.
 */
export const RIGO_MENU = [
  {
    "id": "core-hr",
    "label": "Core HR",
    "areas": [
      {
        "id": "overview",
        "label": "Overview",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Dashboard",
                "to": "/overview",
                "desc": "Headcount, joiners and leavers, requests waiting and upcoming milestones for the company.",
                "keywords": [
                  "hr dashboard",
                  "overview"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "HR Operations",
            "items": [
              {
                "label": "Employee List",
                "to": "/employees",
                "desc": "Every employee record with search and filters by branch, department and status.",
                "keywords": [
                  "staff",
                  "records"
                ]
              },
              {
                "label": "Add Employee",
                "to": "/employees",
                "desc": "Add a new employee record from the employee list.",
                "keywords": [
                  "new hire",
                  "joining"
                ]
              },
              {
                "label": "Managers and Reporting",
                "to": "/employees/reporting",
                "desc": "Lists who reports to whom and changes managers for many employees at once.",
                "keywords": [
                  "reporting line",
                  "supervisor"
                ]
              },
              {
                "label": "Knowledge, Skills and Other Abilities (KSAs)",
                "to": "/performance/reviews?view=competencies",
                "desc": "The knowledge, skill and ability statements reviews and job descriptions draw on.",
                "keywords": [
                  "ksa",
                  "competencies"
                ]
              },
              {
                "label": "Acting Employees",
                "to": "/relations/assignments",
                "desc": "Employees acting in another position for a period.",
                "keywords": [
                  "acting",
                  "temporary position"
                ]
              },
              {
                "label": "Employees on Deputation",
                "to": "/relations/assignments",
                "desc": "Employees deputed to another branch or office for a period.",
                "keywords": [
                  "deputation"
                ]
              },
              {
                "label": "Disciplinary Action",
                "to": "/relations/disciplinary",
                "desc": "Disciplinary cases moved through warning stages to an outcome.",
                "keywords": [
                  "warning",
                  "misconduct"
                ]
              },
              {
                "label": "PayDay Loan",
                "notPlanned": "Out of scope; the chapter gives no plan item.",
                "desc": "Employee loan requests through the IME Pay add-on.",
                "keywords": [
                  "ime pay",
                  "loan request"
                ]
              },
              {
                "label": "HR Data Import",
                "to": "/settings/data-import",
                "desc": "Import employee records from a spreadsheet.",
                "keywords": [
                  "import",
                  "upload",
                  "csv"
                ]
              },
              {
                "label": "Employee Milestone",
                "to": "/relations/milestones",
                "desc": "Upcoming service completions, contract ends and retirement dates.",
                "keywords": [
                  "retirement",
                  "contract end",
                  "probation"
                ]
              },
              {
                "label": "Know Your Employee (KYE)",
                "to": "/relations/kye",
                "desc": "Ask employees to review and confirm their records.",
                "keywords": [
                  "kye",
                  "verification"
                ]
              },
              {
                "label": "KYE Records",
                "to": "/relations/kye",
                "desc": "Who has confirmed their records and who is still incomplete.",
                "keywords": [
                  "kye"
                ]
              },
              {
                "label": "Employee Event Letters",
                "to": "/employees/documents?section=letters&view=events",
                "desc": "Queue of approved events waiting for their letter, generated from the event template.",
                "keywords": [
                  "letters",
                  "events"
                ]
              },
              {
                "label": "HR Additional Letters",
                "to": "/employees/documents?section=letters",
                "desc": "Issue any letter template to an employee.",
                "keywords": [
                  "letter",
                  "certificate"
                ]
              },
              {
                "label": "Letter Generation History",
                "to": "/employees/documents?section=letters",
                "desc": "Every letter issued, with its reference number.",
                "keywords": [
                  "letter log"
                ]
              },
              {
                "label": "Documents for signing",
                "to": "/me/profile/sign?folder=waiting",
                "desc": "PDFs sent to employees to sign in Empora, who has signed, and the signed copies.",
                "keywords": [
                  "e-sign",
                  "signature"
                ],
                "extra": true
              },
              {
                "label": "KYE Additional Information",
                "plan": "EV-20",
                "desc": "Report of the extra information employees gave in KYE, by section and date.",
                "keywords": [
                  "kye report"
                ]
              },
              {
                "label": "Onboarding",
                "to": "/employees/onboarding",
                "desc": "New joiners and their joining checklists.",
                "keywords": [
                  "joining",
                  "checklist"
                ],
                "extra": true
              },
              {
                "label": "Workforce setup",
                "to": "/employees/workforce",
                "desc": "Cost centres, worker categories and labour suppliers for plants and lines.",
                "keywords": [
                  "cost centre",
                  "worker category"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Pulse Survey",
            "items": [
              {
                "label": "Employee Engagement Summary",
                "to": "/engage/pulse",
                "desc": "Engagement index, favourable score and satisfaction from pulse answers.",
                "keywords": [
                  "engagement",
                  "pulse"
                ]
              },
              {
                "label": "Employee Engagement Index",
                "to": "/engage/pulse",
                "desc": "Each employee's pulse prompts, responses and skips.",
                "keywords": [
                  "engagement index"
                ]
              },
              {
                "label": "Survey Response",
                "to": "/engage/pulse",
                "desc": "Pulse results by area: responses, average score and index.",
                "keywords": [
                  "survey results"
                ]
              },
              {
                "label": "Red Flag",
                "to": "/engage/pulse",
                "desc": "Employees at risk of turnover, burnout or isolation from pulse answers.",
                "keywords": [
                  "risk",
                  "burnout",
                  "turnover"
                ]
              }
            ]
          },
          {
            "label": "Employee Events and Approval",
            "items": [
              {
                "label": "Employee Events",
                "to": "/employees/events",
                "desc": "Career events of every employee, such as transfers and promotions, by approval state.",
                "keywords": [
                  "transfer",
                  "promotion"
                ]
              },
              {
                "label": "Mass Events",
                "to": "/employees/events?state=drafts",
                "desc": "One position change or transfer for many employees, approved once, with its drafts.",
                "keywords": [
                  "bulk transfer",
                  "mass promotion"
                ]
              },
              {
                "label": "Assignment",
                "to": "/employees/heads",
                "desc": "Branch managers and department heads, regular or acting, appointed through approval.",
                "keywords": [
                  "branch head",
                  "department head"
                ]
              },
              {
                "label": "Approval Tracker",
                "to": "/approvals?view=tracker",
                "desc": "Every request of every employee by state, who it waits on, and HR's overrides.",
                "keywords": [
                  "pending approvals"
                ]
              },
              {
                "label": "Data Change Request",
                "to": "/employees/requests",
                "desc": "Changes to employees' records waiting for approval, General and Critical, and the change history.",
                "keywords": [
                  "profile change"
                ]
              },
              {
                "label": "Approver Absence",
                "to": "/settings/approvals?tab=absences",
                "desc": "Absent approvers and the replacement who approves for them meanwhile, with the history.",
                "keywords": [
                  "delegate",
                  "absent approver"
                ]
              },
              {
                "label": "Approver Update",
                "to": "/settings/approvals?tab=review",
                "desc": "Approvers to review, replace an approver across flows, groups and waiting requests, and the history.",
                "keywords": [
                  "replace approver"
                ]
              },
              {
                "label": "Mobile Devices",
                "to": "/relations/devices",
                "desc": "Employees' phones registered for clock-in, waiting for approval.",
                "keywords": [
                  "phones",
                  "registered devices"
                ]
              }
            ]
          },
          {
            "label": "Employee Communication",
            "items": [
              {
                "label": "Notices",
                "to": "/engage/notices",
                "desc": "Company announcements and notices to employees.",
                "keywords": [
                  "announcement",
                  "notice"
                ]
              },
              {
                "label": "Popup Display",
                "to": "/engage/notices",
                "desc": "A message shown to employees when they sign in.",
                "keywords": [
                  "popup",
                  "login message"
                ]
              }
            ]
          },
          {
            "label": "Employee Vibes and Voices",
            "items": [
              {
                "label": "Grievance Reports",
                "to": "/relations",
                "desc": "Grievances raised by employees and their handling.",
                "keywords": [
                  "complaint",
                  "grievance"
                ]
              },
              {
                "label": "Employee Feedback",
                "to": "/engage/suggestions",
                "desc": "Feedback and suggestions from employees, with replies.",
                "keywords": [
                  "feedback",
                  "suggestion"
                ]
              },
              {
                "label": "Helpdesk Issues",
                "to": "/helpdesk",
                "desc": "Employee questions and issues raised to HR, with status.",
                "keywords": [
                  "ticket",
                  "help desk"
                ]
              },
              {
                "label": "Employee Appreciations (Vibes)",
                "to": "/engage/recognition",
                "desc": "Top rank of appreciations by period and value, trending, legends and each person's view.",
                "keywords": [
                  "kudos",
                  "appreciation"
                ]
              },
              {
                "label": "Employee Appreciation Feeds",
                "to": "/engage/recognition?tab=feed",
                "desc": "The feed of appreciations with filters, and custom kudos pending review.",
                "keywords": [
                  "kudos feed"
                ]
              },
              {
                "label": "Company feed",
                "to": "/engage",
                "desc": "Announcements, kudos, birthdays and work anniversaries.",
                "keywords": [
                  "feed",
                  "news"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Employee Separation",
            "items": [
              {
                "label": "Employees set to Separate",
                "to": "/employees/exits",
                "desc": "Employees with a set leaving or retirement date.",
                "keywords": [
                  "retirement",
                  "leaving"
                ]
              },
              {
                "label": "Employee Separation",
                "to": "/employees/exits",
                "desc": "Start and follow resignations, notice, clearance and settlement.",
                "keywords": [
                  "resignation",
                  "exit",
                  "clearance"
                ]
              }
            ]
          },
          {
            "label": "Employee Record Reports",
            "items": [
              {
                "label": "Employee Statistics",
                "to": "/reports?report=statistics",
                "desc": "Age, service, gender and marital status figures for the workforce.",
                "keywords": [
                  "statistics",
                  "gender"
                ]
              },
              {
                "label": "Employee Attrition",
                "to": "/insights",
                "desc": "Monthly attrition with voluntary and involuntary leavers.",
                "keywords": [
                  "turnover",
                  "attrition"
                ]
              },
              {
                "label": "Employee Promotion Evaluation",
                "to": "/reports/builder?preset=promotion-evaluation",
                "desc": "Service, qualification and time in level for each employee, to judge promotions.",
                "keywords": [
                  "promotion"
                ]
              },
              {
                "label": "Employee Personal Records",
                "to": "/reports?report=completeness",
                "desc": "How complete each employee record is and what is missing.",
                "keywords": [
                  "missing records",
                  "completeness"
                ]
              },
              {
                "label": "Employee Branch Movement",
                "to": "/reports/builder?preset=branch-movement",
                "desc": "Transfers between branches in a period, built from the career events dataset.",
                "keywords": [
                  "transfer report"
                ]
              },
              {
                "label": "Employee Additional Documents",
                "to": "/employees/documents",
                "desc": "Employee documents on file, to verify and chase.",
                "keywords": [
                  "documents",
                  "missing documents"
                ]
              },
              {
                "label": "Employee Count",
                "to": "/reports?report=headcount-on-date",
                "desc": "Headcount on a chosen date by branch, department and gender.",
                "keywords": [
                  "headcount"
                ]
              },
              {
                "label": "Religion and Ethnicity",
                "notPlanned": "Empora does not record religion or ethnicity, by design.",
                "desc": "Employees by religion and ethnicity; Empora does not record these by design.",
                "keywords": [
                  "religion",
                  "ethnicity"
                ]
              },
              {
                "label": "Education",
                "to": "/reports/education",
                "desc": "Every qualification on file with level, degree, institution and year.",
                "keywords": [
                  "qualification"
                ]
              },
              {
                "label": "Trainings",
                "to": "/performance/learning",
                "desc": "Training courses, enrolments and completions.",
                "keywords": [
                  "training history"
                ]
              },
              {
                "label": "Birthdays and Anniversaries",
                "to": "/reports?report=birthdays",
                "desc": "Birthdays and work anniversaries in the coming days.",
                "keywords": [
                  "birthday",
                  "anniversary"
                ]
              },
              {
                "label": "Nominee",
                "to": "/reports?report=nominees",
                "desc": "Nominees for SSF, gratuity and insurance with their share.",
                "keywords": [
                  "nominee"
                ]
              },
              {
                "label": "Health and Emergency Contact",
                "to": "/reports?report=emergency",
                "desc": "Emergency contacts and blood group for each employee.",
                "keywords": [
                  "emergency",
                  "blood group"
                ]
              },
              {
                "label": "Joining Records",
                "to": "/reports?report=joiners-leavers",
                "desc": "Everyone who joined in a period with their placement.",
                "keywords": [
                  "joiners",
                  "new joiners"
                ]
              },
              {
                "label": "Service Period – PMS",
                "to": "/reports/builder?preset=service-period",
                "desc": "Days each employee served in each branch, department or location in a period.",
                "keywords": [
                  "service period"
                ]
              },
              {
                "label": "Education Record – PMS",
                "to": "/reports/builder?preset=education-reviews",
                "desc": "Highest education and time in job title for each employee on a date.",
                "keywords": [
                  "highest education"
                ]
              },
              {
                "label": "Reference",
                "to": "/reports/references",
                "desc": "Referees each employee gave, with organisation, position and contacts.",
                "keywords": [
                  "referee"
                ]
              },
              {
                "label": "Experience",
                "to": "/reports/experience",
                "desc": "Previous employment of each employee, from the builder's previous jobs dataset.",
                "keywords": [
                  "previous employment"
                ]
              },
              {
                "label": "Legacy Performance Scores",
                "plan": "RP-22",
                "desc": "Old appraisal scores imported from earlier review years.",
                "keywords": [
                  "appraisal 2022"
                ]
              },
              {
                "label": "Address Report",
                "to": "/reports?report=addresses",
                "desc": "Permanent and temporary addresses with province and district.",
                "keywords": [
                  "address"
                ]
              },
              {
                "label": "Professional Licence Register",
                "to": "/employees/documents?section=licences",
                "desc": "Licences and documents with expiry dates and their status.",
                "keywords": [
                  "licence",
                  "expiry"
                ]
              },
              {
                "label": "Current Status",
                "to": "/reports/builder?preset=current-status",
                "desc": "Each employee's current job status with the dates it started and ends.",
                "keywords": [
                  "job status",
                  "probation"
                ]
              },
              {
                "label": "Family Report",
                "to": "/reports/builder?preset=family",
                "desc": "Family members of each employee, from the builder's family dataset.",
                "keywords": [
                  "family"
                ]
              }
            ]
          },
          {
            "label": "Assets and Facilities",
            "items": [
              {
                "label": "Facilities to Employees",
                "to": "/employees/onboarding?tab=facilities",
                "desc": "Facilities such as housing or vehicles given to employees, with dates.",
                "keywords": [
                  "facilities"
                ]
              },
              {
                "label": "Assets with Employees",
                "to": "/employees/onboarding?tab=assets",
                "desc": "Company assets held by employees, with history.",
                "keywords": [
                  "assets",
                  "laptop"
                ]
              }
            ]
          },
          {
            "label": "Employee Dynamic Reports",
            "items": [
              {
                "label": "Employee Records",
                "to": "/reports/builder",
                "desc": "Build a custom employee list with chosen columns and filters.",
                "keywords": [
                  "custom report",
                  "hr master"
                ]
              },
              {
                "label": "Education Records",
                "to": "/reports/builder",
                "desc": "Custom report over employees' education records.",
                "keywords": [
                  "education report"
                ]
              },
              {
                "label": "Service Records",
                "to": "/reports/builder",
                "desc": "Custom report over transfers, promotions and other career events.",
                "keywords": [
                  "service history"
                ]
              },
              {
                "label": "Family Record",
                "to": "/reports/builder",
                "desc": "Custom report over employees' family members.",
                "keywords": [
                  "family report"
                ]
              }
            ]
          },
          {
            "label": "Insurance",
            "items": [
              {
                "label": "Health Insurance Claims",
                "plan": "EV-26",
                "desc": "Employees' health insurance claims and their settlement.",
                "keywords": [
                  "insurance claim"
                ]
              },
              {
                "label": "Accidental Insurance Claims",
                "plan": "EV-26",
                "desc": "Employees' accident insurance claims and their settlement.",
                "keywords": [
                  "accident insurance"
                ]
              }
            ]
          },
          {
            "label": "Organization Resources and System Access",
            "items": [
              {
                "label": "Organization resources",
                "to": "/employees/documents?section=policies",
                "desc": "Handbooks and policies shared with chosen employees.",
                "keywords": [
                  "handbook",
                  "policy"
                ]
              },
              {
                "label": "Systems and Access",
                "to": "/settings/system-access",
                "desc": "Company systems, their roles and which employees have access.",
                "keywords": [
                  "system access"
                ]
              }
            ]
          },
          {
            "label": "Classic Recruitment",
            "items": [
              {
                "label": "Recruitment",
                "to": "/hiring",
                "desc": "Open and closed jobs with applicants by stage.",
                "keywords": [
                  "jobs",
                  "vacancy"
                ]
              },
              {
                "label": "Applicant Listing",
                "to": "/hiring/pipeline",
                "desc": "Applicants for a job and where each is in the pipeline.",
                "keywords": [
                  "candidates"
                ]
              },
              {
                "label": "ATS Email Template",
                "notPlanned": "Empora sends fixed candidate e-mails; the chapter gives no plan item.",
                "desc": "Edit the e-mails sent to candidates at each stage.",
                "keywords": [
                  "candidate email"
                ]
              },
              {
                "label": "Interviews",
                "to": "/hiring/interviews",
                "desc": "Interviews scheduled with candidates and their feedback.",
                "keywords": [
                  "interview"
                ],
                "extra": true
              },
              {
                "label": "Requisitions",
                "to": "/hiring/requisitions",
                "desc": "Requests from managers to open a new position.",
                "keywords": [
                  "requisition",
                  "headcount request"
                ],
                "extra": true
              }
            ]
          }
        ]
      },
      {
        "id": "options",
        "label": "Options",
        "groups": [
          {
            "label": "Options",
            "items": [
              {
                "label": "Helpdesk issue types and members",
                "to": "/helpdesk?tab=setup",
                "desc": "Help desk topics and who answers each.",
                "keywords": [
                  "helpdesk setup"
                ]
              },
              {
                "label": "Grievance Committee",
                "to": "/relations",
                "desc": "Members of the committee that handles grievances.",
                "keywords": [
                  "committee"
                ]
              },
              {
                "label": "Disciplinary Stages",
                "to": "/relations/disciplinary",
                "desc": "The warning stages a disciplinary case moves through.",
                "keywords": [
                  "disciplinary ladder"
                ]
              },
              {
                "label": "HR Letter Templates",
                "to": "/employees/documents?section=templates",
                "desc": "Templates for the letters HR issues.",
                "keywords": [
                  "letter template"
                ]
              },
              {
                "label": "Insurance Coverage",
                "plan": "EV-26",
                "desc": "Which family members an employee's insurance covers.",
                "keywords": [
                  "insurance"
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "leave-time",
    "label": "Leave & Time",
    "areas": [
      {
        "id": "overview",
        "label": "Overview",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Dashboard",
                "to": "/attendance/dashboard",
                "desc": "At work, on leave, absent, on travel and on holiday for today, yesterday or the day before.",
                "keywords": [
                  "leave and time dashboard",
                  "today"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "Employee Attendance",
            "items": [
              {
                "label": "Daily Attendance",
                "to": "/attendance",
                "desc": "Each employee's status, first in and last out for a day.",
                "keywords": [
                  "daily",
                  "present",
                  "absent"
                ]
              },
              {
                "label": "Time Requests",
                "to": "/attendance/time-requests",
                "desc": "Attendance correction requests and their approval state.",
                "keywords": [
                  "correction",
                  "missed punch"
                ]
              },
              {
                "label": "Attendance Summary",
                "to": "/attendance/summary",
                "desc": "Each employee's day codes or in and out times across a period, with head-count by day.",
                "keywords": [
                  "calendar",
                  "register"
                ]
              },
              {
                "label": "Periodic Attendance Summary",
                "to": "/attendance/summary?tab=periodic",
                "desc": "Present, leave, absent, travel, late and early days, averages and short or excess hours per employee.",
                "keywords": [
                  "period summary"
                ]
              },
              {
                "label": "Employee Attendance Check",
                "to": "/attendance/check",
                "desc": "One employee's attendance over a period with actions on each day.",
                "keywords": [
                  "employee attendance"
                ]
              },
              {
                "label": "Attendance Permission and Rules",
                "to": "/attendance/rules",
                "desc": "Per-employee attendance rules: device id, check-in channels, grace and exemptions.",
                "keywords": [
                  "attendance rules",
                  "device id"
                ]
              },
              {
                "label": "Attendance Deduction",
                "to": "/reports?report=attendance-deduction",
                "desc": "Absent and unpaid leave days deducted from pay, per month.",
                "keywords": [
                  "upl",
                  "lwp",
                  "deduction"
                ]
              },
              {
                "label": "Attendance Issues and Notifications",
                "to": "/attendance/issues",
                "desc": "Absent days and pending approvals, with reminders to employees or approvers.",
                "keywords": [
                  "reminder",
                  "issues"
                ]
              },
              {
                "label": "Overnight Attendance Check",
                "to": "/attendance/overnight",
                "desc": "Review night-shift punches across midnight and move them between days.",
                "keywords": [
                  "night shift",
                  "overnight"
                ]
              },
              {
                "label": "Manual attendance record",
                "to": "/attendance/upload?tab=monthly",
                "desc": "Month-level days entered by hand for employees without punches.",
                "keywords": [
                  "manual attendance"
                ]
              },
              {
                "label": "Remote employees",
                "to": "/attendance/from-home",
                "desc": "Employees working from home and their check-ins.",
                "keywords": [
                  "wfh",
                  "remote"
                ]
              },
              {
                "label": "Remote requests",
                "to": "/attendance/remote?tab=requests",
                "desc": "Requests to work remotely, with days covered and days over the limit.",
                "keywords": [
                  "wfh request"
                ]
              },
              {
                "label": "Flexi settlement",
                "to": "/attendance/remote?tab=flexi",
                "desc": "Settle flexi-shift hours by carrying, deducting leave or requesting overtime.",
                "keywords": [
                  "flexi"
                ]
              },
              {
                "label": "Exceptions",
                "to": "/attendance/exceptions",
                "desc": "Missing clock-outs, absences and other attendance exceptions.",
                "keywords": [
                  "exceptions"
                ],
                "extra": true
              },
              {
                "label": "Assign time",
                "to": "/attendance/fix",
                "desc": "Set an employee's missed check-in and check-out, on one or more days.",
                "keywords": [
                  "fix punch",
                  "assign time"
                ],
                "extra": true
              },
              {
                "label": "Upload attendance",
                "to": "/attendance/upload",
                "desc": "Upload in and out times from a CSV file.",
                "keywords": [
                  "upload"
                ],
                "extra": true
              },
              {
                "label": "Field visits",
                "to": "/attendance/visits",
                "desc": "Client and site visits by field staff.",
                "keywords": [
                  "visits",
                  "field"
                ],
                "extra": true
              },
              {
                "label": "Timesheets",
                "to": "/attendance/timesheets",
                "desc": "Weekly timesheets to review and approve.",
                "keywords": [
                  "timesheet"
                ],
                "extra": true
              },
              {
                "label": "Projects",
                "to": "/attendance/projects",
                "desc": "Projects and clients that time is logged against.",
                "keywords": [
                  "projects"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Overtime, Penalty and Paydays",
            "items": [
              {
                "label": "Overtime Requests",
                "to": "/attendance/overtime",
                "desc": "Overtime worked and pre-approvals waiting for a decision.",
                "keywords": [
                  "ot",
                  "overtime"
                ]
              },
              {
                "label": "Salary Attendance",
                "to": "/payroll/salary-attendance",
                "desc": "Each employee's day codes, loss of pay and cut-off for a pay run; re-open one employee.",
                "keywords": [
                  "salary attendance",
                  "lock attendance"
                ]
              },
              {
                "label": "Late Attendance Penalty",
                "to": "/attendance/penalties",
                "desc": "Each person's late and early minutes, the penalty days and Send to Payroll.",
                "keywords": [
                  "late penalty"
                ]
              },
              {
                "label": "Employee Automatic Overtime Rules",
                "to": "/attendance/rules",
                "desc": "Each employee's Auto OT Rule: threshold, rounding, caps and multiplier over the company's.",
                "keywords": [
                  "auto overtime"
                ]
              }
            ]
          },
          {
            "label": "Employee Leave",
            "items": [
              {
                "label": "Leave Timeline",
                "to": "/leave",
                "desc": "Who is on leave on each day, on a calendar.",
                "keywords": [
                  "leave calendar"
                ]
              },
              {
                "label": "Leave Requests",
                "to": "/leave/history",
                "desc": "Leave requests with their approval state.",
                "keywords": [
                  "leave request"
                ]
              },
              {
                "label": "Leave Adjustment",
                "to": "/leave/balances?view=month-end",
                "desc": "Set closing leave balances as of a month end, one by one or from a file.",
                "keywords": [
                  "adjust leave"
                ]
              },
              {
                "label": "Current Leave Balances",
                "to": "/leave/current-balances",
                "desc": "Each employee's leave balance by type today.",
                "keywords": [
                  "leave balance"
                ]
              },
              {
                "label": "Monthly Leave Balances",
                "to": "/reports?report=leave-monthly",
                "desc": "Opening, added, used, adjusted and closing leave for each BS month.",
                "keywords": [
                  "monthly balance"
                ]
              },
              {
                "label": "Annual Leave Balances",
                "to": "/reports?report=leave-annual",
                "desc": "Opening, added, used, adjusted, lapsed, encashed and carried forward leave for a leave year.",
                "keywords": [
                  "annual balance"
                ]
              },
              {
                "label": "Leave Year End",
                "to": "/leave/year-end",
                "extra": true,
                "desc": "Year-end leave balances with carried and lapsing days.",
                "keywords": [
                  "year end"
                ]
              },
              {
                "label": "Leave Adjustment Report",
                "to": "/reports?report=leave-adjustments",
                "desc": "Leave adjustments with before, adjusted, after and reason.",
                "keywords": [
                  "adjustment report"
                ]
              },
              {
                "label": "Leave Logs",
                "to": "/reports?report=leave-log",
                "desc": "Every leave ledger line for an employee.",
                "keywords": [
                  "leave log"
                ]
              },
              {
                "label": "Workday Summary",
                "to": "/reports?report=workday-summary",
                "desc": "Days in the period, weekly offs, holidays, leave and days worked per employee.",
                "keywords": [
                  "workdays"
                ]
              },
              {
                "label": "Sandwich Leave Exception Handling",
                "to": "/leave/sandwich-exceptions",
                "desc": "Dates on which the sandwich and clubbing rules are skipped.",
                "keywords": [
                  "sandwich"
                ]
              },
              {
                "label": "Substitute Record for Employees on Leave",
                "plan": "LV-18",
                "desc": "Who covers for each employee while they are on leave.",
                "keywords": [
                  "substitute",
                  "cover"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "options",
        "label": "Options",
        "groups": [
          {
            "label": "Attendance Devices",
            "items": [
              {
                "label": "Attendance agents",
                "to": "/settings/devices",
                "desc": "Connect attendance terminals that send punches to Empora.",
                "keywords": [
                  "agent",
                  "terminal"
                ]
              },
              {
                "label": "Attendance devices",
                "to": "/settings/devices",
                "desc": "Register terminals and see their health, punches and commands.",
                "keywords": [
                  "terminal",
                  "biometric"
                ]
              },
              {
                "label": "Attendance Device Agents (legacy)",
                "to": "/settings/devices",
                "desc": "Older agents that read punches from terminals on the network.",
                "keywords": [
                  "legacy agent"
                ]
              },
              {
                "label": "Data Sync Schedule Templates (legacy)",
                "to": "/settings/devices",
                "desc": "Schedules for pulling punches from terminals.",
                "keywords": [
                  "sync schedule"
                ]
              },
              {
                "label": "Kiosks",
                "to": "/attendance/kiosks",
                "desc": "Shared kiosk devices where employees clock in.",
                "keywords": [
                  "kiosk"
                ],
                "extra": true
              },
              {
                "label": "Punch review",
                "to": "/attendance/quarantine",
                "desc": "Punches held back for review before they count.",
                "keywords": [
                  "quarantine",
                  "held punches"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Leave Options",
            "items": [
              {
                "label": "Organization Holiday",
                "to": "/settings/holidays",
                "desc": "Public and company holidays for each year.",
                "keywords": [
                  "holiday"
                ]
              },
              {
                "label": "Hourly Leave",
                "to": "/settings?tab=leave",
                "desc": "Whether leave can be taken by the hour, hours in a leave day and the limits.",
                "keywords": [
                  "hourly leave"
                ]
              },
              {
                "label": "Leave Types",
                "to": "/leave/policies",
                "desc": "Leave types with accrual, limits and rules.",
                "keywords": [
                  "leave policy"
                ]
              }
            ]
          },
          {
            "label": "Time Options",
            "items": [
              {
                "label": "Office and Work Sites",
                "to": "/settings/locations",
                "desc": "Offices and work sites with their geofence radius.",
                "keywords": [
                  "geofence",
                  "location"
                ]
              },
              {
                "label": "Attendance Late Penalties",
                "to": "/attendance/penalties",
                "desc": "The Direct Cut-Off or Progressive penalty policy.",
                "keywords": [
                  "late rule"
                ]
              },
              {
                "label": "Office Time",
                "to": "/settings/shifts",
                "desc": "Check-in and check-out times and breaks for each shift.",
                "keywords": [
                  "office hours"
                ]
              },
              {
                "label": "Office Shifts",
                "to": "/settings/shifts",
                "desc": "Shifts and the employees assigned to them.",
                "keywords": [
                  "shift"
                ]
              },
              {
                "label": "Employee Work Category",
                "to": "/settings/shifts?tab=work-category",
                "desc": "Assign employees to a fixed shift or a roster from a date.",
                "keywords": [
                  "work category"
                ]
              },
              {
                "label": "Late Check-in Notification",
                "to": "/settings?tab=notify",
                "desc": "Remind late employees at a set time, by app and e-mail, with an editable message.",
                "keywords": [
                  "late reminder"
                ]
              },
              {
                "label": "Remote work",
                "to": "/attendance/remote",
                "desc": "Remote and hybrid categories, limits and check-in channels.",
                "keywords": [
                  "remote work settings"
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "payroll",
    "label": "Payroll",
    "areas": [
      {
        "id": "overview",
        "label": "Overview",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Dashboard",
                "to": "/payroll/overview",
                "desc": "This period at a glance: the run, add-on pay, attendance, changes, alerts and waiting requests.",
                "keywords": [
                  "payroll dashboard"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "Monthly Payroll Management",
            "items": [
              {
                "label": "Salary Processing",
                "to": "/payroll",
                "desc": "Open, calculate, review, approve and lock the month's pay run.",
                "keywords": [
                  "pay run",
                  "salary"
                ]
              },
              {
                "label": "Add-on Pay",
                "to": "/payroll",
                "desc": "Pay outside the regular month, such as a festival allowance or bonus.",
                "keywords": [
                  "bonus",
                  "off-cycle"
                ]
              },
              {
                "label": "Pay slips and Publishing",
                "to": "/payroll",
                "desc": "Publish a run's payslips to employees.",
                "keywords": [
                  "payslip",
                  "publish"
                ]
              },
              {
                "label": "Mail Payslips",
                "to": "/payroll",
                "desc": "E-mail payslips from a locked pay run and track which were sent.",
                "keywords": [
                  "email payslip"
                ]
              },
              {
                "label": "Pay Changes",
                "to": "/payroll/pay-changes",
                "desc": "Every change of pay by state, with its posting and arrears months.",
                "keywords": [
                  "increment",
                  "salary revision"
                ]
              },
              {
                "label": "Stop Payment",
                "to": "/payroll/held-pay",
                "desc": "Hold an employee's pay and release it later.",
                "keywords": [
                  "hold pay"
                ]
              },
              {
                "label": "Overtime Summary",
                "to": "/reports?report=ot-summary",
                "desc": "Overtime by month, branch and department, with the details by OT date or payroll period, posted or not.",
                "keywords": [
                  "overtime report"
                ]
              },
              {
                "label": "Loan and Advances (Legacy)",
                "to": "/payroll/loans",
                "desc": "Loans and advances given to employees and their repayment.",
                "keywords": [
                  "loan",
                  "advance"
                ]
              },
              {
                "label": "Loan Deduction",
                "to": "/payroll/loans?kind=loan",
                "desc": "Loan instalments deducted from pay.",
                "keywords": [
                  "loan instalment"
                ]
              },
              {
                "label": "Advance Deduction",
                "to": "/payroll/loans?kind=general_advance",
                "desc": "Salary advances recovered from pay.",
                "keywords": [
                  "advance recovery"
                ]
              },
              {
                "label": "Children Education Allowance",
                "to": "/payroll/child-education",
                "desc": "Education allowance paid for employees' children.",
                "keywords": [
                  "education allowance"
                ]
              },
              {
                "label": "Arrear Review",
                "to": "/payroll",
                "desc": "Arrears for back-dated pay changes, paid through an arrears run.",
                "keywords": [
                  "arrears"
                ]
              },
              {
                "label": "Fixed Income Import",
                "to": "/payroll/import",
                "desc": "Import fixed monthly income amounts for many employees from a grid.",
                "keywords": [
                  "salary import"
                ]
              },
              {
                "label": "Deemed Income Import",
                "to": "/payroll",
                "desc": "Import non-cash income such as loan benefit or housing, taxed but not paid (a run's Inputs step).",
                "keywords": [
                  "deemed income",
                  "non-cash"
                ]
              },
              {
                "label": "Unit and Daily Allowance Rates",
                "to": "/payroll/assignments",
                "desc": "Rates paid per unit or per day for allowances.",
                "keywords": [
                  "rate"
                ]
              },
              {
                "label": "Hours Input for Hourly Income",
                "to": "/payroll",
                "desc": "Hours entered each month for incomes paid by the hour.",
                "keywords": [
                  "hourly pay"
                ]
              },
              {
                "label": "Defer Payment",
                "to": "/payroll/held-pay",
                "desc": "Defer an employee's pay to a later month.",
                "keywords": [
                  "defer pay"
                ]
              },
              {
                "label": "Delete Latest Pay Calculation",
                "to": "/payroll",
                "desc": "Undo the latest calculation before the run is locked.",
                "keywords": [
                  "undo calculation"
                ]
              },
              {
                "label": "Fund Transfer History",
                "to": "/payroll/bank-transfers",
                "desc": "Salary and expense bank transfer batches and their status.",
                "keywords": [
                  "bank transfer"
                ]
              },
              {
                "label": "Employees without a shift",
                "to": "/payroll/no-shift",
                "desc": "Employees with no shift for a month, checked before payroll.",
                "keywords": [
                  "no shift"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Changes and Approvals",
            "items": [
              {
                "label": "Advance Requests",
                "to": "/approvals?view=all&type=advance_request",
                "desc": "Employees ask for a salary advance with amount, reason and instalments.",
                "keywords": [
                  "advance request"
                ]
              },
              {
                "label": "Allowance Requests",
                "to": "/approvals?view=all&type=allowance_request",
                "desc": "Every allowance request with its state and step; assign one for an employee, post approved ones to a payroll month, export.",
                "keywords": [
                  "allowance request"
                ]
              },
              {
                "label": "Expense Claim",
                "to": "/expenses",
                "desc": "Expense claims to review and pay: assign a claim for an employee, filter by date, branch and department, waiting, approved, rejected and paid.",
                "keywords": [
                  "claim",
                  "reimbursement"
                ]
              },
              {
                "label": "CIT Request",
                "to": "/approvals?view=all&type=cit_change",
                "desc": "Employees' requests to change their monthly CIT from a month of the year; approval changes their CIT plan.",
                "keywords": [
                  "cit"
                ]
              },
              {
                "label": "Insurance Record Request",
                "to": "/approvals?view=all&type=insurance_policy",
                "desc": "Employees' new and renewed insurance policies waiting for approval; approval adds the policy to the year.",
                "keywords": [
                  "insurance premium"
                ]
              },
              {
                "label": "Charity and Donation",
                "to": "/payroll/declarations",
                "desc": "Donations employees declare for the tax deduction.",
                "keywords": [
                  "donation"
                ]
              },
              {
                "label": "Optimum CIT",
                "to": "/payroll/optimum-cit",
                "desc": "The CIT amount that gives each employee the most tax relief.",
                "keywords": [
                  "optimum cit"
                ]
              },
              {
                "label": "Monthly CIT Table",
                "to": "/payroll/declarations?view=cit",
                "desc": "Each employee's CIT plan: Fixed, Percent or Optimum, month by month, with external CIT; import and download.",
                "keywords": [
                  "cit table"
                ]
              },
              {
                "label": "Employee Insurance",
                "to": "/payroll/declarations?view=insurance",
                "desc": "Life, health and housing insurance policies per employee and year: add, edit, renew, import; No renew lists last year's policies not renewed.",
                "keywords": [
                  "life insurance"
                ]
              },
              {
                "label": "Pay Scale Changes",
                "to": "/payroll/pay-matrix",
                "desc": "Salary and grade changes based on level and pay scale.",
                "keywords": [
                  "pay scale"
                ]
              },
              {
                "label": "Defined Pay Matrix Changes",
                "to": "/payroll/pay-matrix",
                "desc": "Changes to amounts in the pay matrix by level and grade.",
                "keywords": [
                  "pay matrix"
                ]
              },
              {
                "label": "Employee Tax Status",
                "to": "/employees",
                "desc": "Whether each employee is taxed as single or couple.",
                "keywords": [
                  "single",
                  "couple",
                  "marital"
                ]
              },
              {
                "label": "Fixed Tax Employees",
                "to": "/payroll/reports#fixed-tax",
                "desc": "Employees taxed at a flat rate instead of the slabs.",
                "keywords": [
                  "flat tax"
                ]
              },
              {
                "label": "Festival Bonus Estimation",
                "to": "/payroll/festival",
                "desc": "Estimate each employee's festival allowance from service and eligibility.",
                "keywords": [
                  "dashain",
                  "festival allowance"
                ]
              },
              {
                "label": "Monthly Other Fund Table",
                "to": "/payroll/declarations",
                "desc": "Contributions to other approved retirement funds.",
                "keywords": [
                  "other fund"
                ]
              },
              {
                "label": "PF Deduction Options",
                "to": "/employees",
                "desc": "Default, fixed amount or fixed percentage PF deduction, set in each employee's Profile under Retirement.",
                "keywords": [
                  "pf"
                ]
              },
              {
                "label": "Additional SSF",
                "to": "/payroll/ssf-additional",
                "desc": "Extra SSF contributions employees choose above the standard rate.",
                "keywords": [
                  "ssf"
                ]
              },
              {
                "label": "Children Education Fee",
                "to": "/payroll/education-fees",
                "desc": "Children's education fees recorded for the tax deduction.",
                "keywords": [
                  "education fee"
                ]
              },
              {
                "label": "Children Education Fee Summary",
                "to": "/payroll/education-fees?view=summary",
                "desc": "Education fee entries, amounts paid and eligible deduction per employee.",
                "keywords": [
                  "education fee summary"
                ]
              },
              {
                "label": "SSF Requests",
                "to": "/approvals",
                "desc": "Employees' requests for additional SSF, approved through a flow.",
                "keywords": [
                  "ssf request"
                ]
              },
              {
                "label": "Incomes and Deductions Assignment",
                "to": "/payroll/assignments",
                "desc": "Which incomes and deductions each employee gets, with amounts.",
                "keywords": [
                  "salary assignment"
                ]
              }
            ]
          },
          {
            "label": "Monthly Pay Reports",
            "items": [
              {
                "label": "Monthly Salary Sheet",
                "to": "/payroll/reports#salary-sheet",
                "desc": "The salary sheet of a month or a pay run, on screen, as CSV or printed.",
                "keywords": [
                  "salary sheet"
                ]
              },
              {
                "label": "Salary Bank Transfer",
                "plan": "PR-24",
                "desc": "Pay salaries through a connected bank.",
                "keywords": [
                  "bank payment"
                ]
              },
              {
                "label": "Salary Transfer Sheet",
                "to": "/payroll/reports#salary-transfer",
                "desc": "Bank and cash payment lists for the month's salaries.",
                "keywords": [
                  "bank sheet",
                  "bank file",
                  "bank pay",
                  "cash pay"
                ]
              },
              {
                "label": "Tax Deposit Report",
                "to": "/payroll/reports#tax-deposit",
                "desc": "TDS and SST to deposit for a month.",
                "keywords": [
                  "tds",
                  "sst",
                  "tax deposit"
                ]
              },
              {
                "label": "Retirement Fund Deposit",
                "to": "/payroll/reports#retirement-funds",
                "desc": "SSF, CIT and PF amounts to deposit for a month.",
                "keywords": [
                  "ssf deposit",
                  "cit deposit"
                ]
              },
              {
                "label": "Salary Journal",
                "to": "/payroll/reports/journal",
                "desc": "The accounting voucher for the month's salaries.",
                "keywords": [
                  "journal",
                  "voucher"
                ]
              },
              {
                "label": "Post Voucher via API",
                "plan": "PR-24",
                "desc": "Send the salary voucher to the accounting system.",
                "keywords": [
                  "accounting integration"
                ]
              },
              {
                "label": "Adjustment in Payroll",
                "to": "/payroll/reports#adjustment-in-payroll",
                "desc": "One-time inputs and adjustments made in a pay run.",
                "keywords": [
                  "adjustment"
                ]
              },
              {
                "label": "Custom Retirement Fund",
                "to": "/payroll/reports#custom-retirement-fund",
                "desc": "Report of custom retirement fund contributions for a period.",
                "keywords": [
                  "custom fund"
                ]
              },
              {
                "label": "Attendance Deduction Amount",
                "to": "/payroll/reports#attendance-deduction-amount",
                "desc": "Pay deducted for absent and unpaid leave days.",
                "keywords": [
                  "loss of pay"
                ]
              },
              {
                "label": "Salary Abstract",
                "to": "/payroll/reports#salary-abstract",
                "desc": "Totals per income and deduction head for a month.",
                "keywords": [
                  "abstract"
                ]
              },
              {
                "label": "Extra Work Hours",
                "to": "/payroll/reports#extra-work-hours",
                "desc": "Paid overtime days, time and pay per overtime type, for a date range.",
                "keywords": [
                  "extra hours"
                ]
              }
            ]
          },
          {
            "label": "Analytics and Summary",
            "items": [
              {
                "label": "Pay Summary",
                "to": "/payroll/reports#pay-summary",
                "desc": "Pay totals of a month by branch, department, level, unit or job title, or two months compared.",
                "keywords": [
                  "pay summary"
                ]
              },
              {
                "label": "Labour cost by cost centre",
                "to": "/payroll/cost-centres",
                "desc": "A pay run's gross pay, overtime, allowances and employer contributions by cost centre.",
                "keywords": [
                  "cost centre",
                  "labour cost"
                ],
                "extra": true
              },
              {
                "label": "Pay Trend Analysis",
                "to": "/payroll/reports#pay-trend-analysis",
                "desc": "Up to three pay components month by month, as a chart and a table.",
                "keywords": [
                  "pay trend"
                ]
              },
              {
                "label": "Pay Grouping and Backdated Changes",
                "to": "/payroll/reports#backdated-changes",
                "desc": "Pay grouped by the placement saved with each run, and back-dated changes.",
                "keywords": [
                  "backdated"
                ]
              },
              {
                "label": "Pay Variance",
                "to": "/payroll/reports#pay-variance",
                "desc": "How pay changed run by run over a range of months, with the reasons.",
                "keywords": [
                  "variance"
                ]
              },
              {
                "label": "Remote Area Employees",
                "to": "/payroll/reports#remote-area-employees",
                "desc": "Employees posted in remote areas, with dates and class, for the tax deduction.",
                "keywords": [
                  "remote area"
                ]
              },
              {
                "label": "Employee Pay Report",
                "to": "/reports/builder?start=pay-master",
                "desc": "Each employee's identifiers, placement and pay head amounts, with columns to show, hide and save.",
                "keywords": [
                  "pay master"
                ]
              },
              {
                "label": "Employee Tax Summary",
                "to": "/payroll/reports#employee-tax",
                "desc": "One employee's tax working for a month: incomes, deductions, slabs and tax.",
                "keywords": [
                  "tax working"
                ]
              },
              {
                "label": "Pay Analytics",
                "to": "/insights",
                "desc": "Pay components, branches and departments over three months, and the six-month variance.",
                "keywords": [
                  "pay analytics"
                ]
              },
              {
                "label": "Employee Annual Tax Details",
                "to": "/payroll/reports#employee-tax",
                "desc": "One employee's tax working month by month for a fiscal year.",
                "keywords": [
                  "annual tax details"
                ]
              },
              {
                "label": "Consolidated Salary Sheet",
                "to": "/payroll/reports#consolidated-salary-sheet",
                "desc": "Salary sheet over a range of months, per employee and head.",
                "keywords": [
                  "consolidated sheet"
                ]
              }
            ]
          },
          {
            "label": "Annual Pay Reports",
            "items": [
              {
                "label": "Annual Tax Calculation",
                "to": "/payroll/reports#annual-tax",
                "desc": "Each employee's annual taxable income and tax for the fiscal year.",
                "keywords": [
                  "annual tax"
                ]
              },
              {
                "label": "Annual Tax Summary",
                "to": "/payroll/reports#annual-tax-summary",
                "desc": "TDS and SST per employee per month for the year.",
                "keywords": [
                  "tax summary"
                ]
              },
              {
                "label": "Retirement Fund Statement",
                "to": "/payroll/reports#retirement-fund-statement",
                "desc": "One employee's retirement fund contributions month by month.",
                "keywords": [
                  "fund statement"
                ]
              },
              {
                "label": "Retirement Settlement Sheet",
                "to": "/payroll/reports#settlements",
                "desc": "Final settlement of leavers: pay, leave encashment, recoveries and tax.",
                "keywords": [
                  "final settlement"
                ]
              },
              {
                "label": "Project Pay Distribution",
                "to": "/payroll/project-pay",
                "desc": "Pay cost split across projects.",
                "keywords": [
                  "project cost"
                ]
              },
              {
                "label": "Leave – Estimated Liability",
                "to": "/payroll/reports#leave-liability",
                "desc": "The value of leave balances that may be encashed.",
                "keywords": [
                  "leave liability",
                  "encashment"
                ]
              },
              {
                "label": "Leave Encashment Details",
                "to": "/payroll/reports#leave-encashments",
                "desc": "Leave encashed per employee with days, salary used and amount.",
                "keywords": [
                  "encashment"
                ]
              },
              {
                "label": "Medical Tax Credit",
                "to": "/payroll/declarations",
                "desc": "Each employee's medical tax credit and unused balance.",
                "keywords": [
                  "medical credit"
                ]
              },
              {
                "label": "Medical Tax Credit Details",
                "to": "/payroll/declarations",
                "desc": "Medical expenses with documents behind the tax credit.",
                "keywords": [
                  "medical expense"
                ]
              }
            ]
          },
          {
            "label": "Letters",
            "items": [
              {
                "label": "Salary Certificate Letter",
                "to": "/payroll/reports#certificates",
                "desc": "Salary certificate for an employee.",
                "keywords": [
                  "salary certificate"
                ]
              },
              {
                "label": "Tax Certificate Letter",
                "to": "/payroll/reports#certificates",
                "desc": "Annual tax certificate for an employee.",
                "keywords": [
                  "tax certificate"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "options",
        "label": "Options",
        "groups": [
          {
            "label": "Options",
            "items": [
              {
                "label": "Incomes and Deductions",
                "to": "/payroll/structures",
                "desc": "Income and deduction heads with their formulas and tax treatment.",
                "keywords": [
                  "salary heads",
                  "structure"
                ]
              },
              {
                "label": "Overtime Types",
                "to": "/attendance/overtime?types=1",
                "desc": "Overtime types: name, multiplier and the income head each posts to.",
                "keywords": [
                  "ot types"
                ]
              },
              {
                "label": "Allowance Types",
                "to": "/payroll/allowances",
                "desc": "Allowance types employees ask for (calculation, income head, eligibility), with the shift and night allowance rules.",
                "keywords": [
                  "allowance"
                ]
              },
              {
                "label": "Expense Types",
                "to": "/expenses/policies",
                "desc": "Expense categories employees can claim.",
                "keywords": [
                  "expense category"
                ]
              },
              {
                "label": "Expense Limits",
                "to": "/expenses/policies",
                "desc": "Limits per claim and per month by category and grade.",
                "keywords": [
                  "expense limit"
                ]
              },
              {
                "label": "Salary Advance Rule",
                "to": "/payroll/options",
                "desc": "How much advance employees may take and over how many months it is repaid.",
                "keywords": [
                  "advance rule"
                ]
              },
              {
                "label": "Children Education Allowance Rules",
                "to": "/payroll/child-education",
                "desc": "Eligibility and amounts for the children's education allowance.",
                "keywords": [
                  "education allowance rule"
                ]
              },
              {
                "label": "Defined Pay Matrix",
                "to": "/payroll/pay-matrix",
                "desc": "Income amounts by level and grade.",
                "keywords": [
                  "pay matrix"
                ]
              },
              {
                "label": "Voucher Setting",
                "to": "/payroll/accounting",
                "desc": "Account codes that map each pay head to the accounting voucher.",
                "keywords": [
                  "voucher",
                  "ledger"
                ]
              },
              {
                "label": "Tax Certificate Income Groups",
                "to": "/payroll/structures",
                "desc": "How income heads are grouped on the tax certificate.",
                "keywords": [
                  "certificate groups"
                ]
              },
              {
                "label": "Reset Income Rule",
                "to": "/payroll/options",
                "desc": "Incomes that reset when an employee is transferred.",
                "keywords": [
                  "reset income"
                ]
              },
              {
                "label": "Separation Configuration",
                "to": "/payroll",
                "desc": "How other recoveries are deducted when an employee leaves.",
                "keywords": [
                  "recovery"
                ]
              },
              {
                "label": "Employee Opening Incomes and Taxes Paid",
                "to": "/payroll/opening-balances",
                "desc": "Income and tax paid before Empora, for the year's tax.",
                "keywords": [
                  "opening balance"
                ]
              },
              {
                "label": "Pre-Payroll Attendance Check",
                "to": "/attendance/issues",
                "desc": "Absences and pending approvals to clear before payroll, with reminders.",
                "keywords": [
                  "pre-payroll"
                ]
              },
              {
                "label": "Automatic Overtime Rules",
                "to": "/attendance/overtime?types=1",
                "desc": "Automatic Overtime switch and rules: overtime of a type after so many hours on regular days, holidays and festival holidays.",
                "keywords": [
                  "auto overtime"
                ]
              },
              {
                "label": "Tax & SSF rules",
                "to": "/payroll/rules",
                "desc": "Tax bands, deduction limits and SSF rates by fiscal year.",
                "keywords": [
                  "tax slab",
                  "ssf rate"
                ],
                "extra": true
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "tasks",
    "label": "Tasks",
    "areas": [
      {
        "id": "overview",
        "label": "Overview",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Tasks",
                "to": "/tasks",
                "desc": "Task boards for teams.",
                "keywords": [
                  "boards",
                  "to do"
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "travel",
    "label": "Travel",
    "areas": [
      {
        "id": "overview",
        "label": "Overview",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Dashboard",
                "to": "/expenses/travel",
                "desc": "Travel requests and settlements waiting, and trips now and coming up.",
                "keywords": [
                  "travel dashboard"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "Travel",
            "items": [
              {
                "label": "Travel",
                "to": "/expenses/travel",
                "desc": "Travel requests, advances and settlements.",
                "keywords": [
                  "trip",
                  "travel request"
                ],
                "extra": true
              },
              {
                "label": "Claims",
                "to": "/expenses",
                "desc": "Expense claims to review and pay.",
                "keywords": [
                  "expense claim"
                ],
                "extra": true
              },
              {
                "label": "Expense policies",
                "to": "/expenses/policies",
                "desc": "Expense categories, limits and travel rules.",
                "keywords": [
                  "expense policy"
                ],
                "extra": true
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "shift-schedule",
    "label": "Shift Schedule",
    "areas": [
      {
        "id": "dashboard",
        "label": "Dashboard",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Dashboard",
                "to": "/overview#arrivals",
                "desc": "Who is expected, arrived and late on each shift today.",
                "keywords": [
                  "shift dashboard"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "schedule",
        "label": "Schedule",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Schedule",
                "to": "/attendance/rosters",
                "desc": "Week grid of shifts and days off for each person.",
                "keywords": [
                  "roster",
                  "schedule"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "employees",
        "label": "Employees",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Employees",
                "to": "/attendance/rotations?tab=crews",
                "desc": "People on rosters with their crews and rules.",
                "keywords": [
                  "crew members"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "attendance",
        "label": "Attendance",
        "groups": [
          {
            "label": null,
            "items": [
              {
                "label": "Attendance",
                "to": "/attendance",
                "desc": "Daily attendance of rostered people with their status.",
                "keywords": [
                  "shift attendance"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "reports",
        "label": "Reports",
        "groups": [
          {
            "label": "Reports",
            "items": [
              {
                "label": "Scheduled Hours",
                "plan": "SS-22",
                "desc": "Shifts and scheduled hours per employee for a period.",
                "keywords": [
                  "scheduled hours"
                ]
              },
              {
                "label": "Scheduled vs Actuals",
                "to": "/reports?report=register",
                "desc": "Scheduled hours against hours actually worked.",
                "keywords": [
                  "actual hours"
                ]
              },
              {
                "label": "Attendance Summary",
                "to": "/reports?report=exceptions",
                "desc": "Scheduled and worked shifts, late check-ins and no-shows.",
                "keywords": [
                  "shift summary"
                ]
              },
              {
                "label": "Day Summary",
                "to": "/attendance",
                "desc": "Per day: scheduled, off, on leave, time issues and requests.",
                "keywords": [
                  "day summary"
                ]
              },
              {
                "label": "Manual Overtime",
                "to": "/attendance/overtime",
                "desc": "Overtime entered or approved per day, with shift and worked hours.",
                "keywords": [
                  "manual ot"
                ]
              },
              {
                "label": "Manual OT Tracker",
                "to": "/reports?report=ot",
                "desc": "Overtime per employee and type over a period.",
                "keywords": [
                  "ot tracker"
                ]
              },
              {
                "label": "Daily Shift Overtime",
                "to": "/attendance/overtime",
                "desc": "Rule-based overtime per day, with hours to change before approval.",
                "keywords": [
                  "daily ot"
                ]
              },
              {
                "label": "Rule Based Overtime",
                "to": "/reports?report=ot",
                "desc": "Monthly overtime hours and pay per overtime type.",
                "keywords": [
                  "rule ot"
                ]
              },
              {
                "label": "Daily Shift Allowance",
                "plan": "SS-19",
                "desc": "Allowances each person earned per day, to remove or restore before payroll.",
                "keywords": [
                  "shift allowance"
                ]
              },
              {
                "label": "Allowance Tracker",
                "plan": "SS-21",
                "desc": "Shift allowances per employee and month, with totals.",
                "keywords": [
                  "allowance tracker"
                ]
              }
            ]
          }
        ]
      },
      {
        "id": "options",
        "label": "Options",
        "groups": [
          {
            "label": "Options",
            "items": [
              {
                "label": "Schedules",
                "to": "/attendance/rotations?tab=crews",
                "desc": "Named schedules with their managers and members.",
                "keywords": [
                  "crews",
                  "schedule groups"
                ]
              },
              {
                "label": "Shift Templates",
                "to": "/settings/shifts",
                "desc": "Shift times and breaks used on the schedule.",
                "keywords": [
                  "shift template"
                ]
              },
              {
                "label": "Roles",
                "plan": "SS-8",
                "desc": "Roles a person can be given on a roster cell.",
                "keywords": [
                  "roster role"
                ]
              },
              {
                "label": "Breaks",
                "to": "/settings/locations",
                "desc": "Break types and their default length.",
                "keywords": [
                  "breaks"
                ]
              },
              {
                "label": "Overtime Rules",
                "to": "/settings?tab=attendance",
                "desc": "When worked hours become overtime, by day class.",
                "keywords": [
                  "ot rules"
                ]
              },
              {
                "label": "Allowance Rules",
                "to": "/payroll/allowances",
                "desc": "Shift and night allowances paid for rostered work.",
                "keywords": [
                  "allowance rules"
                ]
              },
              {
                "label": "Other Options",
                "to": "/settings/shifts",
                "desc": "Check-in matching window, late mark and auto check-out per shift.",
                "keywords": [
                  "grace",
                  "auto check-out"
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "performance",
    "label": "Performance",
    "areas": [
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "Performance",
            "items": [
              {
                "label": "Goals",
                "to": "/performance",
                "desc": "Team goals and their progress.",
                "keywords": [
                  "goals",
                  "okr"
                ],
                "extra": true
              },
              {
                "label": "Review cycles",
                "to": "/performance/reviews",
                "desc": "Performance review cycles and their progress.",
                "keywords": [
                  "appraisal",
                  "review"
                ],
                "extra": true
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "training",
    "label": "Training",
    "areas": [
      {
        "id": "operation",
        "label": "Operation",
        "groups": [
          {
            "label": "Training",
            "items": [
              {
                "label": "Learning & training",
                "to": "/performance/learning",
                "desc": "Courses, sessions, enrolments, certificates and training spend.",
                "keywords": [
                  "training",
                  "course"
                ],
                "extra": true
              }
            ]
          }
        ]
      }
    ]
  },
  {
    "id": "admin",
    "label": "Admin",
    "areas": [
      {
        "id": "options",
        "label": "Options",
        "groups": [
          {
            "label": "Company Setup",
            "items": [
              {
                "label": "Company Setup",
                "to": "/settings?tab=company",
                "desc": "Company name, address and other profile details.",
                "keywords": [
                  "company profile"
                ]
              },
              {
                "label": "Policy and Rules",
                "to": "/payroll/options",
                "desc": "The salary advance rule employees request within.",
                "keywords": [
                  "policy text"
                ]
              },
              {
                "label": "Software Feature Control",
                "to": "/settings/features",
                "desc": "Turn product features on or off for the company.",
                "keywords": [
                  "features"
                ]
              },
              {
                "label": "Org structure",
                "to": "/employees/structure",
                "desc": "Departments, designations and branches.",
                "keywords": [
                  "branches",
                  "departments"
                ],
                "extra": true
              },
              {
                "label": "Setup checklist",
                "to": "/settings/setup",
                "desc": "What is left to set up before going live.",
                "keywords": [
                  "setup"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "User and Roles",
            "items": [
              {
                "label": "Users",
                "to": "/settings/users",
                "desc": "Sign-in accounts with their roles and status.",
                "keywords": [
                  "accounts",
                  "login"
                ]
              },
              {
                "label": "Additional Users",
                "to": "/settings/users",
                "desc": "Accounts for people who are not employees.",
                "keywords": [
                  "external user",
                  "guest"
                ]
              },
              {
                "label": "Roles",
                "to": "/settings/users?tab=roles",
                "desc": "The roles accounts can hold and what each allows.",
                "keywords": [
                  "permissions"
                ]
              },
              {
                "label": "User Groups",
                "to": "/settings/approvals",
                "desc": "Named groups of users used in approval flows.",
                "keywords": [
                  "groups"
                ]
              }
            ]
          },
          {
            "label": "Events and Approval Flows",
            "items": [
              {
                "label": "Events and Event Reasons",
                "to": "/employees/structure",
                "desc": "The catalogue of employee events and the reasons for each.",
                "keywords": [
                  "event reasons"
                ]
              },
              {
                "label": "Approval Flows – Management Activities",
                "to": "/settings/approvals",
                "desc": "Who approves employee requests such as leave and overtime.",
                "keywords": [
                  "approval chain"
                ]
              },
              {
                "label": "Approval Flows – Administrative Activities",
                "to": "/settings/approvals",
                "desc": "Approval for changes HR makes, such as critical data.",
                "keywords": [
                  "maker checker"
                ]
              },
              {
                "label": "Approval Rule Verification",
                "to": "/settings/approvals",
                "desc": "Check who approves for a given employee.",
                "keywords": [
                  "verify approvers"
                ]
              }
            ]
          },
          {
            "label": "API and Integration",
            "items": [
              {
                "label": "Third Party System Integration",
                "notPlanned": "Empora has an API and webhooks set in the server environment, with no screen and no plan item.",
                "desc": "Connect other systems to the HR data.",
                "keywords": [
                  "api",
                  "integration"
                ]
              },
              {
                "label": "AI Integration",
                "plan": "AD-25",
                "desc": "The company's own AI provider keys and the modules that use them.",
                "keywords": [
                  "ai"
                ]
              }
            ]
          },
          {
            "label": "Security and Audit",
            "items": [
              {
                "label": "Multifactor Authentication",
                "to": "/settings?tab=security",
                "desc": "Which roles must use two-step sign-in.",
                "keywords": [
                  "2fa",
                  "mfa"
                ]
              },
              {
                "label": "Support Logs",
                "notPlanned": "Owner sign-ins are audited and read from the command line only; no plan item.",
                "desc": "Sign-ins by the vendor's support staff.",
                "keywords": [
                  "support access"
                ]
              },
              {
                "label": "Change Logs",
                "to": "/settings/change-log",
                "desc": "Company-wide log of sign-ins, record changes and setting changes, with filters.",
                "keywords": [
                  "audit log",
                  "history"
                ]
              },
              {
                "label": "HR Configuration Check",
                "to": "/settings?tab=summary",
                "desc": "Read-only summary of the key HR settings.",
                "keywords": [
                  "configuration"
                ]
              },
              {
                "label": "Admin Access Check",
                "to": "/settings/users",
                "desc": "Who holds admin access and what they can reach.",
                "keywords": [
                  "access review"
                ]
              },
              {
                "label": "Privacy & retention",
                "to": "/settings/privacy",
                "desc": "How long personal data is kept and privacy requests.",
                "keywords": [
                  "privacy",
                  "retention"
                ],
                "extra": true
              }
            ]
          },
          {
            "label": "Subscription",
            "items": [
              {
                "label": "Subscription",
                "notPlanned": "Not needed: Empora is self-hosted.",
                "desc": "The vendor plan, licence and storage.",
                "keywords": [
                  "licence"
                ]
              },
              {
                "label": "Billing Information",
                "notPlanned": "Not needed: Empora is self-hosted.",
                "desc": "Peak active employees billed each month.",
                "keywords": [
                  "billing"
                ]
              }
            ]
          },
          {
            "label": "Initial Setup",
            "items": [
              {
                "label": "Opening Leaves and Workdays",
                "to": "/leave/balances?view=openings",
                "desc": "Leave balances brought in when the company starts.",
                "keywords": [
                  "opening leave"
                ]
              }
            ]
          }
        ]
      }
    ]
  }
];

/** The plan items behind planned screens: title, phase (0, 1A, 1B, 1C, 2, 3) and size. */
export const PLAN_ITEMS = {
  "AD-13": {
    "title": "Events and reasons catalogue",
    "phase": 2,
    "size": "M"
  },
  "AD-25": {
    "title": "AI provider settings",
    "phase": 3,
    "size": "M"
  },
  "AD-8": {
    "title": "Company-wide change log",
    "phase": 2,
    "size": "L"
  },
  "AT-10": {
    "title": "Per-employee attendance rules",
    "phase": "1B",
    "size": "M"
  },
  "AT-14": {
    "title": "Late check-in reminder with e-mail and an editable message",
    "phase": 2,
    "size": "M"
  },
  "AT-15": {
    "title": "Overnight attendance check",
    "phase": 2,
    "size": "M"
  },
  "AT-21": {
    "title": "Manual monthly attendance record",
    "phase": 3,
    "size": "M"
  },
  "AT-22": {
    "title": "Remote/hybrid categories and flexi shifts with settlement",
    "phase": 3,
    "size": "L"
  },
  "AT-23": {
    "title": "Automatic OT rule per employee",
    "phase": 3,
    "size": "S"
  },
  "AT-5": {
    "title": "Attendance deductions report",
    "phase": 2,
    "size": "S"
  },
  "AT-8": {
    "title": "Attendance tab on the employee record (Employee Attendance Check)",
    "phase": 2,
    "size": "M"
  },
  "CH-19": {
    "title": "Job descriptions, additional responsibilities and KSAs",
    "phase": 3,
    "size": "L"
  },
  "CH-7": {
    "title": "Managers and Reporting page with bulk changes",
    "phase": 2,
    "size": "M"
  },
  "EV-14": {
    "title": "Replace approver and the approver review",
    "phase": 2,
    "size": "S"
  },
  "EV-15": {
    "title": "Approver absences and HR delegation screen",
    "phase": 3,
    "size": "S"
  },
  "EV-17": {
    "title": "Event letter queue and letter-log filters",
    "phase": 3,
    "size": "M"
  },
  "EV-20": {
    "title": "KYE parity",
    "phase": 3,
    "size": "L"
  },
  "EV-21": {
    "title": "Pulse analytics and red flags",
    "phase": 3,
    "size": "L"
  },
  "EV-25": {
    "title": "Facilities register",
    "phase": 3,
    "size": "S"
  },
  "EV-26": {
    "title": "Insurance coverage and claims",
    "phase": 3,
    "size": "M"
  },
  "EV-28": {
    "title": "System access register",
    "phase": 3,
    "size": "L"
  },
  "LV-1": {
    "title": "Per-type sandwich policy (days off in and around leave)",
    "phase": "1B",
    "size": "L"
  },
  "LV-13": {
    "title": "Leave ledger reports",
    "phase": 2,
    "size": "M"
  },
  "LV-14": {
    "title": "Workday summary",
    "phase": 2,
    "size": "M"
  },
  "LV-18": {
    "title": "Substitute while on leave",
    "phase": 3,
    "size": "S"
  },
  "PP-16": {
    "title": "Payslips: unpublish, e-mail with a sent state, bulk download",
    "phase": 2,
    "size": "M"
  },
  "PP-26": {
    "title": "Bank transfer history",
    "phase": 3,
    "size": "M"
  },
  "PP-3": {
    "title": "Additional SSF and SSF requests",
    "phase": "1B",
    "size": "M"
  },
  "PP-4": {
    "title": "Children education fee records and tax deduction",
    "phase": "1B",
    "size": "M"
  },
  "PR-12": {
    "title": "Saved placement in payroll reports; Pay Grouping and Backdated Changes",
    "phase": "1C",
    "size": "S"
  },
  "PR-14": {
    "title": "Employee tax working: Employee Tax Summary and Employee Annual Tax Details",
    "phase": 2,
    "size": "M"
  },
  "PR-16": {
    "title": "Pay-lines dataset: Pay Summary, Consolidated Salary Sheet, Salary Abstract",
    "phase": 2,
    "size": "L"
  },
  "PR-22": {
    "title": "Custom retirement fund report and Other Fund sheet",
    "phase": 3,
    "size": "S"
  },
  "PR-23": {
    "title": "Remote-area postings, classes and report",
    "phase": 3,
    "size": "M"
  },
  "PR-24": {
    "title": "Bank transfer and voucher posting integrations",
    "phase": 3,
    "size": "L"
  },
  "PR-26": {
    "title": "Project pay distribution",
    "phase": 3,
    "size": "M"
  },
  "PR-4": {
    "title": "Salary transfer sheet (bank and cash) and stored bank files",
    "phase": "1C",
    "size": "M"
  },
  "PR-5": {
    "title": "Salary journal report built on PS-11",
    "phase": "1C",
    "size": "S"
  },
  "PR-6": {
    "title": "One leave encashment rule; liability at year end and on exit; encashment details",
    "phase": "1B",
    "size": "M"
  },
  "PS-11": {
    "title": "Payroll voucher setting and journal",
    "phase": "1C",
    "size": "M"
  },
  "PS-17": {
    "title": "Retirement fund options",
    "phase": 3,
    "size": "M"
  },
  "PS-18": {
    "title": "Overtime types and automatic overtime rules",
    "phase": 3,
    "size": "M"
  },
  "PS-19": {
    "title": "Salary advance rule and employee advance request",
    "phase": 3,
    "size": "M"
  },
  "PS-20": {
    "title": "Deemed (non-cash) income",
    "phase": 3,
    "size": "S"
  },
  "PS-21": {
    "title": "Rate heads for any income",
    "phase": 3,
    "size": "M"
  },
  "PS-22": {
    "title": "Tax certificate income groups",
    "phase": 3,
    "size": "S"
  },
  "PS-23": {
    "title": "Allowance types with employee requests",
    "phase": 3,
    "size": "M"
  },
  "PS-24": {
    "title": "Children education allowance",
    "phase": 3,
    "size": "M"
  },
  "PS-25": {
    "title": "Defined pay matrix",
    "phase": 3,
    "size": "M"
  },
  "PS-26": {
    "title": "Reset income on transfer",
    "phase": 3,
    "size": "S"
  },
  "PS-4": {
    "title": "Festival allowance rule parity and estimate",
    "phase": "1B",
    "size": "L"
  },
  "PS-6": {
    "title": "Fixed tax rate and \"do not calculate tax\" per employee",
    "phase": "1B",
    "size": "S"
  },
  "PS-7": {
    "title": "Salary import for the go-live load and mass changes",
    "phase": "1A",
    "size": "M"
  },
  "RP-10": {
    "title": "Service and career summary columns",
    "phase": 2,
    "size": "M"
  },
  "RP-18": {
    "title": "Education, experience and reference fields",
    "phase": 3,
    "size": "M"
  },
  "RP-22": {
    "title": "Legacy (2022) appraisal scores",
    "phase": 3,
    "size": "S"
  },
  "RP-24": {
    "title": "Religion and ethnicity: decision, no build",
    "phase": 3,
    "size": "—"
  },
  "RP-9": {
    "title": "Placement periods and transfers datasets",
    "phase": 2,
    "size": "M"
  },
  "SS-19": {
    "title": "Allowance rules: day class, own window, minimum hours, unit, per person, daily review",
    "phase": 3,
    "size": "L"
  },
  "SS-21": {
    "title": "Monthly overtime and allowance tracker reports",
    "phase": 3,
    "size": "M"
  },
  "SS-22": {
    "title": "Schedule reports: scheduled hours, scheduled vs actual, attendance summary, day summary",
    "phase": 3,
    "size": "M"
  },
  "SS-8": {
    "title": "Roster roles and cell notes, with a cell editor",
    "phase": 3,
    "size": "M"
  },
  "TR-1": {
    "title": "Travel dashboard: requests and settlements waiting, trips now and coming up (§5.4)",
    "phase": 2,
    "size": "S"
  }
};
