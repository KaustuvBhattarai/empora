"""
Built-in sample documents for e-signing (shared by every company in a group).

Each sample is a starting point HR opens in the editor, fills in and sends for signature: the company's own name, address
and logo come from {{company.*}}, the employee's details from {{employee.*}} and the job placeholders (documents/letters.py),
and anything specific to one document from the sample's own inputs ({{input.<key>}}), which HR fills in a form beside the
editor. Signing places ({{sign.*}}, {{name.*}}, {{date.*}}, {{initials.recipient}}) stand alone in their own paragraph and
become the boxes the signers fill at signing.

The bodies keep to the HTML the letter renderer allows (documents/html_clean.py) and the PDF renderer draws: paragraphs,
headings, bold/italic/underline, lists, a line, and tables for the signature block.

These are general templates written with Nepali law in mind (Labour Act, 2074; Labour Rules, 2075; the Contribution Based
Social Security Act, 2074; Income Tax Act, 2058; Contract Act, 2056; Privacy Act, 2075). They are not legal advice: HR
should review and adapt each document to the company and the situation, and take legal advice where it matters.
"""
from __future__ import annotations

CATEGORIES: tuple[tuple[str, str], ...] = (
    ('hiring', 'Hiring & joining'),
    ('employment', 'During employment'),
    ('leaving', 'Leaving'),
    ('legal', 'Confidentiality & legal'),
    ('contractors', 'Contractors & vendors'),
    ('policies', 'Policies & acknowledgements'),
)

_TD = '<td style="width:50%;vertical-align:top">'


def _company_cell(heading: str = 'For {{company.name}}') -> str:
    return (f'{_TD}<p><strong>{heading}</strong></p><p>{{{{sign.company}}}}</p><p>Name:</p><p>{{{{name.company}}}}</p>'
            '<p>{{signatory.title}}</p><p>Date:</p><p>{{date.company}}</p></td>')


def _recipient_cell(heading: str) -> str:
    return (f'{_TD}<p><strong>{heading}</strong></p><p>{{{{sign.recipient}}}}</p><p>Name:</p><p>{{{{name.recipient}}}}</p>'
            '<p>Date:</p><p>{{date.recipient}}</p></td>')


def _sign_both(recipient_heading: str = 'Accepted by the employee', company_heading: str = 'For {{company.name}}') -> str:
    return (f'<hr><table><tbody><tr>{_company_cell(company_heading)}{_recipient_cell(recipient_heading)}'
            '</tr></tbody></table>')


def _sign_company_only() -> str:
    return f'<hr><table><tbody><tr>{_company_cell()}{_TD}<p></p></td></tr></tbody></table>'


def _sign_recipient_only(heading: str = 'Acknowledged by the employee') -> str:
    return f'<hr><table><tbody><tr>{_recipient_cell(heading)}{_TD}<p></p></td></tr></tbody></table>'


_INITIALS = '<p style="text-align:right"><em>Initials</em></p><p style="text-align:right">{{initials.recipient}}</p>'

_EMP_HEAD = ('<p>Ref: {{ref_no}}</p><p>Date: {{today}}</p>'
             '<p>{{employee.title}} {{employee.name}}<br>{{employee.permanent_address}}</p>')

_EMP_STAFF_HEAD = ('<p>Ref: {{ref_no}}</p><p>Date: {{today}}</p>'
                   '<p>{{employee.title}} {{employee.name}}<br>Employee code: {{employee.code}}<br>'
                   '{{designation}}, {{department}}<br>{{branch}}</p>')


def _t(key: str, label: str, required: bool = True, default: str | None = None) -> dict:
    d = {'key': key, 'label': label, 'type': 'short_text', 'required': required}
    if default is not None:
        d['default'] = default
    return d


def _l(key: str, label: str, required: bool = True, default: str | None = None) -> dict:
    return {**_t(key, label, required, default), 'type': 'long_text'}


def _n(key: str, label: str, required: bool = True, default: str | None = None) -> dict:
    return {**_t(key, label, required, default), 'type': 'number'}


def _d(key: str, label: str, required: bool = True, default: str | None = None) -> dict:
    return {**_t(key, label, required, default), 'type': 'date'}


_PARTY_INPUTS = (
    _t('party_name', 'Other party: full legal name'),
    _l('party_address', 'Other party: registered address'),
    _t('party_pan', 'Other party: PAN / VAT number', required=False),
)

SAMPLES: tuple[dict, ...] = (
    # ------------------------------------------------------------------ hiring
    {
        'id': 'offer-letter',
        'category': 'hiring',
        'title': 'Offer letter',
        'description': 'Offers a selected candidate the position, pay and start date, to accept by signing.',
        'recipient': 'employee',
        'inputs': (
            _n('monthly_salary', 'Monthly gross salary (NPR)'),
            _d('start_date', 'Expected joining date'),
            _n('probation_months', 'Probation period (months)', default='6'),
            _t('work_location', 'Place of work'),
            _d('accept_by', 'Accept offer by'),
            _l('other_benefits', 'Other benefits (allowances, insurance, etc.)', required=False),
        ),
        'body': (
            _EMP_HEAD
            + '<h1 style="text-align:center">Offer of employment</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>We are pleased to offer you the position of <strong>{{designation}}</strong> in the {{department}} '
            'department of {{company.name}}. This letter sets out the main terms of our offer. A formal appointment '
            'letter and employment agreement will follow when you join.</p>'
            '<h3>1. Position and place of work</h3>'
            '<p>You will work as {{designation}} at {{input.work_location}}, reporting to {{manager.name}} or any other '
            'person the company names. The company may assign you reasonable duties consistent with your role.</p>'
            '<h3>2. Joining date</h3>'
            '<p>We expect you to join on <strong>{{input.start_date}}</strong>. If you need a different date, please '
            'tell us before you accept this offer.</p>'
            '<h3>3. Remuneration</h3>'
            '<p>Your monthly gross salary will be <strong>NPR {{input.monthly_salary}}</strong>, paid monthly into your '
            'bank account. Salary is subject to tax deducted at source under the Income Tax Act, 2058, and to '
            'contributions to the Social Security Fund under the Contribution Based Social Security Act, 2074, as the '
            'law requires. You will also receive the festival allowance (Dashain bonus) required by the Labour Act, '
            '2074.</p>'
            '<p>Other benefits: {{input.other_benefits}}</p>'
            '<h3>4. Probation</h3>'
            '<p>You will be on probation for {{input.probation_months}} months from your joining date, within the '
            'limit set by the Labour Act, 2074. Your employment will be confirmed in writing on satisfactory '
            'completion of probation.</p>'
            '<h3>5. Conditions of this offer</h3>'
            '<ul>'
            '<li>Satisfactory verification of your certificates, experience and references.</li>'
            '<li>Submission of your citizenship certificate, PAN, recent photographs and the joining documents we '
            'request.</li>'
            '<li>Your confirmation that you are not bound by any agreement that prevents you from taking up this '
            'position.</li>'
            '</ul>'
            '<h3>6. Acceptance</h3>'
            '<p>This offer remains open until <strong>{{input.accept_by}}</strong>. Please sign below to accept it. '
            'If we do not receive your acceptance by that date, the offer will lapse.</p>'
            '<p>We look forward to welcoming you to {{company.name}}.</p>'
            '<p>Yours sincerely,</p>'
            + _sign_both('Accepted by the candidate')
        ),
    },
    {
        'id': 'appointment-letter',
        'category': 'hiring',
        'title': 'Appointment letter',
        'description': 'Formally appoints a new employee on joining, with the terms of service.',
        'recipient': 'employee',
        'inputs': (
            _n('working_hours', 'Working hours per week', default='48'),
            _t('working_days', 'Working days', default='Sunday to Friday'),
            _n('notice_days', 'Notice period (days)', default='30'),
        ),
        'body': (
            _EMP_HEAD
            + '<h1 style="text-align:center">Letter of appointment</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>Further to your acceptance of our offer, {{company.name}} is pleased to appoint you as '
            '<strong>{{designation}}</strong> ({{grade}}) in the {{department}} department at our {{branch}} office, '
            'with effect from <strong>{{join_date}}</strong> ({{join_date_ad}}), on the following terms.</p>'
            '<h3>1. Type of employment</h3>'
            '<p>Your employment is {{employment_type}}. You will be on probation until {{probation_end}}, after which '
            'your employment will be confirmed in writing if your performance and conduct are satisfactory.</p>'
            '<h3>2. Remuneration</h3>'
            '<p>Your monthly gross salary is <strong>{{salary.gross}}</strong> ({{salary.gross_words}}), an annual '
            'gross of {{salary.annual}}. The salary breakdown is set out in the payroll system and your payslips. '
            'Income tax is deducted at source under the Income Tax Act, 2058, and Social Security Fund contributions '
            'are made by you and the company as required by the Contribution Based Social Security Act, 2074.</p>'
            '<h3>3. Working hours</h3>'
            '<p>Normal working hours are {{input.working_hours}} hours a week, {{input.working_days}}, as scheduled by '
            'your manager. Overtime, where required and approved, is paid as the Labour Act, 2074 provides.</p>'
            '<h3>4. Leave and holidays</h3>'
            '<p>You are entitled to public holidays and to home, sick, maternity, paternity, mourning and other leave as '
            'provided in the Labour Act, 2074, the Labour Rules, 2075 and the company\'s leave policy.</p>'
            '<h3>5. Duties and conduct</h3>'
            '<p>You will perform the duties of your role diligently and follow the company\'s policies, code of conduct '
            'and lawful instructions. The company may change your duties, department or place of work within reason, '
            'in line with the law.</p>'
            '<h3>6. Confidentiality</h3>'
            '<p>You will keep the company\'s confidential information secret during and after your employment, and use '
            'it only for your work.</p>'
            '<h3>7. Termination</h3>'
            '<p>After confirmation, either party may end the employment by giving {{input.notice_days}} days\' written '
            'notice, or as otherwise permitted by the Labour Act, 2074. During probation the employment may be ended '
            'as the Act allows for probationary employees.</p>'
            '<h3>8. Governing law</h3>'
            '<p>This appointment is governed by the laws of Nepal. Matters not covered here are governed by the Labour '
            'Act, 2074, the Labour Rules, 2075 and the company\'s policies in force from time to time.</p>'
            '<p>Please sign below to confirm that you accept this appointment on these terms.</p>'
            + _sign_both()
        ),
    },
    {
        'id': 'employment-agreement',
        'category': 'hiring',
        'title': 'Employment agreement',
        'description': 'The full contract of employment between the company and an employee.',
        'recipient': 'employee',
        'inputs': (
            _n('working_hours', 'Working hours per week', default='48'),
            _n('notice_days', 'Notice period after confirmation (days)', default='30'),
            _t('work_location', 'Main place of work'),
            _l('key_duties', 'Key duties of the role'),
            _l('benefits', 'Benefits beyond salary (allowances, insurance, etc.)', required=False),
        ),
        'body': (
            '<h1 style="text-align:center">Employment agreement</h1>'
            '<p>This agreement is made on {{today}} between <strong>{{company.name}}</strong>, {{company.address}}, PAN '
            '{{company.pan}} (the "Company"), and <strong>{{employee.name}}</strong>, of '
            '{{employee.permanent_address}} (the "Employee").</p>'
            '<h3>1. Appointment</h3>'
            '<p>The Company employs the Employee as {{designation}} ({{grade}}), {{department}} department, on a '
            '{{employment_type}} basis, from {{join_date}} ({{join_date_ad}}). The Employee reports to {{manager.name}} '
            'or any other person the Company names.</p>'
            '<h3>2. Duties</h3>'
            '<p>The Employee shall perform the following duties, and other reasonable duties consistent with the '
            'position:</p>'
            '<p>{{input.key_duties}}</p>'
            '<p>The Employee shall work honestly and diligently, follow lawful instructions, and comply with the '
            'Company\'s policies and code of conduct.</p>'
            '<h3>3. Place of work</h3>'
            '<p>The Employee\'s main place of work is {{input.work_location}}. The Company may require travel or a '
            'transfer to another office in line with the Labour Act, 2074 and its transfer policy.</p>'
            '<h3>4. Probation</h3>'
            '<p>The Employee is on probation until {{probation_end}}. During probation the Company will assess the '
            'Employee\'s performance and conduct. Employment will be confirmed in writing on satisfactory completion. '
            'Probation and its ending are governed by the Labour Act, 2074.</p>'
            + _INITIALS
            + '<h3>5. Remuneration</h3>'
            '<p>The Employee\'s monthly gross salary is {{salary.gross}} ({{salary.gross_words}}), paid monthly in '
            'arrears to the Employee\'s bank account. The Company will deduct income tax at source under the Income '
            'Tax Act, 2058 and make Social Security Fund contributions under the Contribution Based Social Security '
            'Act, 2074, and any other deductions the law requires or the Employee authorises in writing. The Employee '
            'will receive the festival allowance and any annual salary increment the Labour Act, 2074 requires.</p>'
            '<p>Other benefits: {{input.benefits}}</p>'
            '<h3>6. Working hours and overtime</h3>'
            '<p>Normal working hours are {{input.working_hours}} hours a week, scheduled by the Company within the '
            'limits of the Labour Act, 2074. Overtime is worked only when approved and is paid at the rate the Act '
            'requires.</p>'
            '<h3>7. Leave</h3>'
            '<p>The Employee is entitled to public holidays and to the leave provided in the Labour Act, 2074, the '
            'Labour Rules, 2075 and the Company\'s leave policy. Leave must be applied for and approved as the policy '
            'sets out.</p>'
            '<h3>8. Confidentiality</h3>'
            '<p>The Employee shall not, during or after employment, disclose or use for any purpose other than the '
            'Company\'s business any confidential information of the Company, its clients or partners, including '
            'business plans, prices, customer data, personal data, software and know-how, except as required by law.</p>'
            '<h3>9. Intellectual property</h3>'
            '<p>All work, inventions, software, designs and documents the Employee creates in the course of employment '
            'belong to the Company. The Employee shall sign any document reasonably needed to confirm this.</p>'
            '<h3>10. Conflict of interest</h3>'
            '<p>The Employee shall not, without the Company\'s written consent, take up other employment or business '
            'that conflicts with the Employee\'s duties or the Company\'s interests.</p>'
            + _INITIALS
            + '<h3>11. Company property</h3>'
            '<p>The Employee shall take good care of Company property, use it for work, and return it, with all '
            'documents and data, when employment ends or when asked.</p>'
            '<h3>12. Personal data</h3>'
            '<p>The Company will process the Employee\'s personal data for employment, payroll, statutory reporting '
            'and related purposes, in line with the Privacy Act, 2075.</p>'
            '<h3>13. Discipline</h3>'
            '<p>Misconduct is dealt with under the Labour Act, 2074 and the Company\'s disciplinary policy, which '
            'gives the Employee the opportunity to be heard before any action is taken.</p>'
            '<h3>14. Termination</h3>'
            '<p>After confirmation, either party may end this agreement by giving {{input.notice_days}} days\' written '
            'notice, or as otherwise permitted by the Labour Act, 2074. On leaving, the Employee shall hand over work '
            'and property, and the Company shall settle all dues and issue an experience letter.</p>'
            '<h3>15. Grievances and disputes</h3>'
            '<p>The Employee may raise a grievance with the manager or HR. Disputes not resolved internally shall be '
            'settled as provided in the Labour Act, 2074.</p>'
            '<h3>16. General</h3>'
            '<p>This agreement, with the Company\'s policies in force from time to time, is the whole agreement on '
            'employment. Changes are valid only in writing signed by both parties. It is governed by the laws of '
            'Nepal, and anything not covered here is governed by the Labour Act, 2074, the Labour Rules, 2075 and the '
            'Contract Act, 2056.</p>'
            + _INITIALS
            + '<p>The parties have read and understood this agreement and sign it of their own free will.</p>'
            + _sign_both('The Employee', 'For the Company: {{company.name}}')
        ),
    },
    {
        'id': 'internship-offer',
        'category': 'hiring',
        'title': 'Internship offer',
        'description': 'Offers an intern a fixed-term internship with stipend, mentor and learning goals.',
        'recipient': 'employee',
        'inputs': (
            _d('start_date', 'Internship start date'),
            _d('end_date', 'Internship end date'),
            _n('stipend', 'Monthly stipend (NPR)'),
            _t('mentor_name', 'Mentor / supervisor'),
            _t('institution', 'College or institution', required=False),
            _l('learning_goals', 'Learning goals and main tasks'),
        ),
        'body': (
            _EMP_HEAD
            + '<h1 style="text-align:center">Internship offer</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>We are happy to offer you an internship as <strong>{{designation}}</strong> in the {{department}} '
            'department of {{company.name}} from <strong>{{input.start_date}}</strong> to '
            '<strong>{{input.end_date}}</strong>.</p>'
            '<h3>1. Purpose</h3>'
            '<p>The internship gives you practical experience and training. Your learning goals and main tasks are:</p>'
            '<p>{{input.learning_goals}}</p>'
            '<h3>2. Supervision</h3>'
            '<p>Your mentor will be {{input.mentor_name}}, who will guide your work and review your progress.</p>'
            '<h3>3. Stipend</h3>'
            '<p>You will receive a monthly stipend of NPR {{input.stipend}}, subject to tax deducted at source as the '
            'Income Tax Act, 2058 requires.</p>'
            '<h3>4. Hours and attendance</h3>'
            '<p>You will follow the office hours and attendance rules that apply to your team. Leave must be agreed '
            'with your mentor in advance.</p>'
            '<h3>5. Conduct and confidentiality</h3>'
            '<p>You will follow the company\'s code of conduct and policies, and keep confidential any information you '
            'learn about the company, its clients and its people, during and after the internship. Work you produce '
            'during the internship belongs to the company.</p>'
            '<h3>6. End of internship</h3>'
            '<p>The internship ends on {{input.end_date}}. Either party may end it earlier by giving seven days\' '
            'written notice. This offer does not promise later employment, though we may consider you for openings. '
            'On completion you will receive an internship certificate, and, where needed, a report to '
            '{{input.institution}}.</p>'
            '<p>Please sign below to accept this internship.</p>'
            + _sign_both('Accepted by the intern')
        ),
    },
    {
        'id': 'joining-checklist-acknowledgement',
        'category': 'hiring',
        'title': 'Joining checklist acknowledgement',
        'description': 'New joiner confirms the documents given, induction received and items handed over.',
        'recipient': 'employee',
        'inputs': (
            _l('items_received', 'Items received (ID card, laptop, access card, etc.)', required=False),
        ),
        'body': (
            '<h1 style="text-align:center">Joining checklist acknowledgement</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}})<br>Designation: {{designation}}, '
            '{{department}}<br>Branch: {{branch}}<br>Joining date: {{join_date}}</p>'
            '<p>I confirm that on joining {{company.name}}:</p>'
            '<h3>1. Documents I have given</h3>'
            '<ul>'
            '<li>Copy of my citizenship certificate.</li>'
            '<li>Copies of my academic certificates and experience letters.</li>'
            '<li>My PAN, or an application for one.</li>'
            '<li>My bank account details for salary.</li>'
            '<li>My Social Security Fund number, or the details needed to register me.</li>'
            '<li>Recent passport-size photographs and emergency contact details.</li>'
            '</ul>'
            '<p>The information I have given is true and complete. I will tell HR promptly if it changes.</p>'
            '<h3>2. Induction I have received</h3>'
            '<ul>'
            '<li>An introduction to my manager, team and workplace.</li>'
            '<li>An explanation of working hours, attendance, leave and payroll.</li>'
            '<li>Access to the employee handbook, code of conduct and policies, including IT, data and harassment '
            'policies.</li>'
            '<li>Health and safety arrangements, including emergency exits and first aid.</li>'
            '<li>How to use the HR system for leave, attendance and payslips.</li>'
            '</ul>'
            '<h3>3. Items I have received</h3>'
            '<p>{{input.items_received}}</p>'
            '<p>I will take good care of these items, use them for work and return them when asked or when I leave.</p>'
            '<h3>4. Declaration</h3>'
            '<p>I have read, or will read within my first week, the policies given to me, and I agree to follow them.</p>'
            + _sign_recipient_only()
        ),
    },
    # -------------------------------------------------------------- employment
    {
        'id': 'confirmation-letter',
        'category': 'employment',
        'title': 'Confirmation of employment',
        'description': 'Confirms an employee in service after successful probation.',
        'recipient': 'employee',
        'inputs': (
            _d('effective_date', 'Confirmation effective from'),
            _n('new_salary', 'Monthly gross salary after confirmation (NPR)', required=False),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Confirmation of employment</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>We are pleased to inform you that you have successfully completed your probation. Your employment as '
            '<strong>{{designation}}</strong> in the {{department}} department is confirmed with effect from '
            '<strong>{{input.effective_date}}</strong>.</p>'
            '<p>From that date your monthly gross salary will be NPR {{input.new_salary}}. All other terms of your '
            'appointment remain unchanged, and you are now entitled to the notice period and benefits that apply to '
            'confirmed employees under the Labour Act, 2074 and company policy.</p>'
            '<p>Thank you for your contribution so far. We look forward to your continued success with '
            '{{company.name}}.</p>'
            '<p>Please sign a copy of this letter to acknowledge receipt.</p>'
            '<p>Yours sincerely,</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'salary-revision',
        'category': 'employment',
        'title': 'Salary revision letter',
        'description': 'Tells an employee their revised salary and the date it takes effect.',
        'recipient': 'employee',
        'inputs': (
            _n('previous_salary', 'Previous monthly gross salary (NPR)'),
            _n('revised_salary', 'Revised monthly gross salary (NPR)'),
            _d('effective_date', 'Effective from'),
            _l('reason', 'Reason (annual review, market adjustment, etc.)', required=False),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Revision of salary</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>We are pleased to inform you that your salary has been revised with effect from '
            '<strong>{{input.effective_date}}</strong>.</p>'
            '<table><tbody>'
            '<tr><td style="width:60%">Previous monthly gross salary</td><td style="width:40%">NPR '
            '{{input.previous_salary}}</td></tr>'
            '<tr><td style="width:60%"><strong>Revised monthly gross salary</strong></td><td style="width:40%">'
            '<strong>NPR {{input.revised_salary}}</strong></td></tr>'
            '</tbody></table>'
            '<p>{{input.reason}}</p>'
            '<p>The revised salary includes the annual increment required by the Labour Act, 2074 where it applies. '
            'Tax deducted at source and Social Security Fund contributions will be calculated on the revised amount. '
            'All other terms of your employment remain unchanged.</p>'
            '<p>Your salary details are confidential. Please do not share them.</p>'
            '<p>Thank you for your work, and we wish you continued success.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'promotion-letter',
        'category': 'employment',
        'title': 'Promotion letter',
        'description': 'Promotes an employee to a new designation, with any change in pay and duties.',
        'recipient': 'employee',
        'inputs': (
            _t('new_designation', 'New designation'),
            _t('new_grade', 'New grade / level', required=False),
            _n('new_salary', 'New monthly gross salary (NPR)'),
            _d('effective_date', 'Effective from'),
            _t('reports_to', 'Reports to'),
            _l('new_duties', 'Main responsibilities in the new role', required=False),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Letter of promotion</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>In recognition of your performance and contribution, {{company.name}} is pleased to promote you from '
            '{{designation}} to <strong>{{input.new_designation}}</strong> ({{input.new_grade}}) with effect from '
            '<strong>{{input.effective_date}}</strong>.</p>'
            '<h3>1. Reporting</h3>'
            '<p>In your new role you will report to {{input.reports_to}}.</p>'
            '<h3>2. Responsibilities</h3>'
            '<p>{{input.new_duties}}</p>'
            '<h3>3. Remuneration</h3>'
            '<p>Your monthly gross salary will be NPR {{input.new_salary}} from the effective date, subject to tax '
            'deducted at source and Social Security Fund contributions as the law requires.</p>'
            '<h3>4. Other terms</h3>'
            '<p>All other terms of your employment remain unchanged.</p>'
            '<p>Congratulations on your promotion. We are confident you will succeed in your new role.</p>'
            + _sign_both('Accepted by the employee')
        ),
    },
    {
        'id': 'transfer-letter',
        'category': 'employment',
        'title': 'Transfer letter',
        'description': 'Transfers an employee to another branch, department or location.',
        'recipient': 'employee',
        'inputs': (
            _t('new_location', 'New branch / location'),
            _t('new_department', 'New department', required=False),
            _t('reports_to', 'Reports to at the new location'),
            _d('effective_date', 'Report at the new location by'),
            _l('transfer_support', 'Transfer support (travel, relocation allowance, etc.)', required=False),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Letter of transfer</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>For business reasons, {{company.name}} is transferring you from {{branch}} to '
            '<strong>{{input.new_location}}</strong> ({{input.new_department}}), in line with the terms of your '
            'employment, company policy and the Labour Act, 2074.</p>'
            '<h3>1. Effective date</h3>'
            '<p>Please hand over your current work to your manager and report at {{input.new_location}} by '
            '<strong>{{input.effective_date}}</strong>.</p>'
            '<h3>2. Reporting</h3>'
            '<p>At the new location you will report to {{input.reports_to}}.</p>'
            '<h3>3. Transfer support</h3>'
            '<p>{{input.transfer_support}}</p>'
            '<h3>4. Terms of employment</h3>'
            '<p>Your designation, salary and other terms of employment remain unchanged, unless we tell you otherwise '
            'in writing.</p>'
            '<p>If you have any concern about this transfer, please speak to HR before the effective date.</p>'
            '<p>We wish you every success at your new location.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'warning-letter',
        'category': 'employment',
        'title': 'Warning letter',
        'description': 'Formal written warning for misconduct or poor performance, with the improvement expected.',
        'recipient': 'employee',
        'inputs': (
            _t('warning_level', 'Warning level', default='First written warning'),
            _l('incident_details', 'What happened (dates, facts)'),
            _l('expected_improvement', 'Improvement expected'),
            _n('review_days', 'Review period (days)', default='30'),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">{{input.warning_level}}</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>This letter is a formal warning about the matter set out below, under the Labour Act, 2074 and the '
            'company\'s disciplinary policy.</p>'
            '<h3>1. The matter</h3>'
            '<p>{{input.incident_details}}</p>'
            '<p>This falls short of the standards of conduct or performance the company expects, and you were given '
            'the opportunity to explain your position before this warning was issued.</p>'
            '<h3>2. What we expect</h3>'
            '<p>{{input.expected_improvement}}</p>'
            '<h3>3. Review</h3>'
            '<p>Your manager will review your progress over the next {{input.review_days}} days. HR and your manager '
            'are available to support you during this time.</p>'
            '<h3>4. Consequences</h3>'
            '<p>This warning will be kept in your personnel file. If the matter is repeated or the expected '
            'improvement is not made, further disciplinary action may be taken, as permitted by the Labour Act, 2074 '
            'and company policy.</p>'
            '<h3>5. Your right to respond</h3>'
            '<p>If you disagree with this warning, you may give a written response to HR within seven days. It will '
            'be kept with this letter.</p>'
            '<p>Your signature below confirms that you have received this letter. It does not mean that you agree '
            'with it.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'show-cause-notice',
        'category': 'employment',
        'title': 'Show cause notice',
        'description': 'Asks an employee to explain, in writing, alleged misconduct before any action is taken.',
        'recipient': 'employee',
        'inputs': (
            _l('allegations', 'Alleged misconduct (dates, facts)'),
            _n('reply_days', 'Days to reply', default='7'),
            _t('reply_to', 'Send the reply to'),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Notice to show cause</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>The company has received information that, if proven, may amount to misconduct under the Labour Act, '
            '2074 and the company\'s policies. The details are:</p>'
            '<p>{{input.allegations}}</p>'
            '<p>Before deciding on any action, the company gives you this opportunity to explain. Please give a '
            'written explanation within <strong>{{input.reply_days}} days</strong> of receiving this notice, to '
            '{{input.reply_to}}, showing why disciplinary action should not be taken against you.</p>'
            '<p>In your reply you may give any facts, documents or names of witnesses that support your explanation. '
            'You may also ask to be heard in person.</p>'
            '<p>If you do not reply within that time, the company will assume that you have no explanation to give, '
            'and will decide the matter on the information available, as the Labour Act, 2074 permits.</p>'
            '<p>This notice is not a finding against you. No decision has been made.</p>'
            '<p>Please keep this matter confidential and do not contact any person involved in a way that may '
            'influence the inquiry.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'remote-work-agreement',
        'category': 'employment',
        'title': 'Remote work agreement',
        'description': 'Sets the terms when an employee works from home or another place, full or part time.',
        'recipient': 'employee',
        'inputs': (
            _t('arrangement', 'Arrangement (e.g. 3 days a week from home)'),
            _t('remote_location', 'Remote work address'),
            _d('start_date', 'Start date'),
            _d('review_date', 'Review date', required=False),
            _t('core_hours', 'Core hours to be available', default='10:00 to 17:00'),
            _l('equipment', 'Equipment provided and any internet allowance', required=False),
        ),
        'body': (
            '<h1 style="text-align:center">Remote work agreement</h1>'
            '<p>This agreement is made on {{today}} between {{company.name}} (the "Company") and {{employee.name}}, '
            '{{designation}}, {{department}} (the "Employee").</p>'
            '<h3>1. Arrangement</h3>'
            '<p>From {{input.start_date}}, the Employee may work remotely as follows: {{input.arrangement}}, at '
            '{{input.remote_location}}. The Employee will tell the Company before working from any other place.</p>'
            '<h3>2. Terms of employment</h3>'
            '<p>The Employee\'s salary, benefits, leave and other terms of employment are unchanged. Working hours '
            'remain as in the Employee\'s appointment, within the limits of the Labour Act, 2074.</p>'
            '<h3>3. Availability</h3>'
            '<p>The Employee will be available by phone, chat and video during {{input.core_hours}} on working days, '
            'record attendance as the Company requires, and attend the office when asked with reasonable notice.</p>'
            '<h3>4. Equipment</h3>'
            '<p>{{input.equipment}}</p>'
            '<p>Company equipment remains the Company\'s property. The Employee will take care of it and return it '
            'when asked.</p>'
            '<h3>5. Data security</h3>'
            '<ul>'
            '<li>Use only Company-approved devices, accounts and secure connections for work.</li>'
            '<li>Lock devices when away and do not let others use them.</li>'
            '<li>Keep confidential and personal data private, as the Privacy Act, 2075 and Company policy require.</li>'
            '<li>Report any loss, theft or security incident to the Company at once.</li>'
            '</ul>'
            '<h3>6. Health and safety</h3>'
            '<p>The Employee will keep a safe, suitable workspace and report any work-related injury promptly.</p>'
            '<h3>7. Review and ending</h3>'
            '<p>The arrangement will be reviewed on {{input.review_date}}. Either party may end it by giving 14 days\' '
            'written notice, after which the Employee will return to working from the office.</p>'
            + _sign_both('The Employee')
        ),
    },
    {
        'id': 'loan-advance-agreement',
        'category': 'employment',
        'title': 'Loan / salary advance agreement',
        'description': 'Records a loan or salary advance to an employee and how it is repaid from salary.',
        'recipient': 'employee',
        'inputs': (
            _n('amount', 'Amount (NPR)'),
            _t('amount_words', 'Amount in words'),
            _t('purpose', 'Purpose', required=False),
            _n('installment', 'Monthly installment (NPR)'),
            _n('installments', 'Number of installments'),
            _t('first_deduction_month', 'First deduction from salary of (month)'),
            _t('interest', 'Interest', default='Interest free'),
        ),
        'body': (
            '<h1 style="text-align:center">Loan and salary advance agreement</h1>'
            '<p>This agreement is made on {{today}} between {{company.name}} (the "Company") and {{employee.name}}, '
            '{{designation}}, employee code {{employee.code}} (the "Employee").</p>'
            '<h3>1. Amount</h3>'
            '<p>The Company advances to the Employee <strong>NPR {{input.amount}}</strong> ({{input.amount_words}}) '
            'for: {{input.purpose}}.</p>'
            '<h3>2. Interest</h3>'
            '<p>{{input.interest}}. Any benefit that is taxable under the Income Tax Act, 2058 will be treated as '
            'the Act requires.</p>'
            '<h3>3. Repayment</h3>'
            '<p>The Employee shall repay the amount in {{input.installments}} monthly installments of NPR '
            '{{input.installment}}, starting from the salary of {{input.first_deduction_month}}. The Employee may '
            'repay all or part of the balance early at any time.</p>'
            '<h3>4. Authority to deduct</h3>'
            '<p>The Employee authorises the Company to deduct each installment from the Employee\'s monthly salary. '
            'Deductions will not reduce the Employee\'s pay below what the Labour Act, 2074 allows.</p>'
            '<h3>5. Leaving the Company</h3>'
            '<p>If the Employee\'s employment ends before the amount is repaid, the remaining balance becomes payable '
            'at once. The Employee authorises the Company to recover it from the final settlement, and shall pay any '
            'shortfall within 30 days.</p>'
            '<h3>6. Declaration</h3>'
            '<p>The Employee confirms receipt of the amount and agrees to these terms.</p>'
            + _sign_both('The Employee')
        ),
    },
    # ----------------------------------------------------------------- leaving
    {
        'id': 'resignation-acceptance',
        'category': 'leaving',
        'title': 'Resignation acceptance',
        'description': 'Accepts an employee\'s resignation and confirms the last working day and handover.',
        'recipient': 'employee',
        'inputs': (
            _d('resignation_date', 'Date of resignation letter'),
            _t('handover_to', 'Hand over work to'),
        ),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Acceptance of resignation</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>We acknowledge your letter dated {{input.resignation_date}} resigning from your position as '
            '{{designation}}. The company accepts your resignation, and your last working day will be '
            '<strong>{{exit_date}}</strong> ({{exit_date_ad}}).</p>'
            '<h3>Before you leave</h3>'
            '<ul>'
            '<li>Hand over your work, files and passwords to {{input.handover_to}}.</li>'
            '<li>Return your ID card, laptop and any other company property.</li>'
            '<li>Complete the clearance form with each department.</li>'
            '<li>Settle any outstanding advances or dues.</li>'
            '</ul>'
            '<p>Your final settlement, including salary to your last working day, leave encashment and other dues '
            'under the Labour Act, 2074, less lawful deductions, will be paid after clearance. Your Social Security '
            'Fund contributions remain in your account with the Fund. You will receive an experience letter and a '
            'relieving letter.</p>'
            '<p>Please remember that your duty to keep the company\'s information confidential continues after you '
            'leave.</p>'
            '<p>Thank you for your contribution to {{company.name}}. We wish you every success.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'experience-letter',
        'category': 'leaving',
        'title': 'Experience letter',
        'description': 'Certifies a former employee\'s period of service and role (signed by the company only).',
        'recipient': 'employee',
        'inputs': (
            _l('responsibilities', 'Main responsibilities', required=False),
        ),
        'body': (
            '<p>Ref: {{ref_no}}</p><p>Date: {{today}}</p>'
            '<h1 style="text-align:center">Experience letter</h1>'
            '<h3 style="text-align:center">To whom it may concern</h3>'
            '<p>This is to certify that <strong>{{employee.title}} {{employee.name}}</strong> worked with '
            '{{company.name}} from {{join_date}} ({{join_date_ad}}) to {{exit_date}} ({{exit_date_ad}}), a service '
            'of {{service_period}}. At the time of leaving, {{employee.he_she}} held the position of '
            '<strong>{{designation}}</strong> in the {{department}} department.</p>'
            '<p>During {{employee.his_her}} time with us, {{employee.his_her}} main responsibilities included:</p>'
            '<p>{{input.responsibilities}}</p>'
            '<p>{{employee.he_she_cap}} has completed all clearance formalities. We found {{employee.him_her}} '
            'sincere and hard-working, and wish {{employee.him_her}} every success in the future.</p>'
            + _sign_company_only()
        ),
    },
    {
        'id': 'relieving-letter',
        'category': 'leaving',
        'title': 'Relieving letter',
        'description': 'Confirms an employee is relieved of duties after clearance.',
        'recipient': 'employee',
        'inputs': (),
        'body': (
            _EMP_STAFF_HEAD
            + '<h1 style="text-align:center">Relieving letter</h1>'
            '<p>Dear {{employee.first_name}},</p>'
            '<p>With reference to your resignation, we confirm that you are relieved of your duties as '
            '<strong>{{designation}}</strong> at {{company.name}} at the close of business on '
            '<strong>{{exit_date}}</strong> ({{exit_date_ad}}).</p>'
            '<p>You have handed over your work and company property, and have completed the clearance process. Your '
            'final settlement will be, or has been, paid as set out in the settlement statement.</p>'
            '<p>We remind you that your duties of confidentiality, and any other duties that by their nature continue '
            'after employment, remain in force.</p>'
            '<p>We thank you for your service and wish you success in your future career.</p>'
            + _sign_both('Received by the employee')
        ),
    },
    {
        'id': 'full-final-settlement-acknowledgement',
        'category': 'leaving',
        'title': 'Full and final settlement acknowledgement',
        'description': 'Leaving employee confirms receipt of the final settlement amount and that no dues remain.',
        'recipient': 'employee',
        'inputs': (
            _n('salary_due', 'Salary to last working day (NPR)'),
            _n('leave_encashment', 'Leave encashment (NPR)', default='0'),
            _n('gratuity_other', 'Gratuity / other dues (NPR)', default='0'),
            _n('deductions', 'Deductions: tax, SSF, advances (NPR)', default='0'),
            _n('net_amount', 'Net amount paid (NPR)'),
            _t('payment_mode', 'Paid by (bank transfer / cheque no.)'),
            _d('payment_date', 'Payment date'),
        ),
        'body': (
            '<h1 style="text-align:center">Full and final settlement acknowledgement</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}})<br>Designation: {{designation}}, '
            '{{department}}<br>Joined: {{join_date}}<br>Last working day: {{exit_date}}</p>'
            '<h3>1. Settlement</h3>'
            '<table><tbody>'
            '<tr><td style="width:60%">Salary to last working day</td><td style="width:40%;text-align:right">NPR '
            '{{input.salary_due}}</td></tr>'
            '<tr><td style="width:60%">Leave encashment</td><td style="width:40%;text-align:right">NPR '
            '{{input.leave_encashment}}</td></tr>'
            '<tr><td style="width:60%">Gratuity and other dues</td><td style="width:40%;text-align:right">NPR '
            '{{input.gratuity_other}}</td></tr>'
            '<tr><td style="width:60%">Less: tax, SSF and other deductions</td>'
            '<td style="width:40%;text-align:right">NPR {{input.deductions}}</td></tr>'
            '<tr><td style="width:60%"><strong>Net amount paid</strong></td><td style="width:40%;text-align:right">'
            '<strong>NPR {{input.net_amount}}</strong></td></tr>'
            '</tbody></table>'
            '<p>Paid by {{input.payment_mode}} on {{input.payment_date}}.</p>'
            '<h3>2. Acknowledgement</h3>'
            '<p>I, {{employee.name}}, confirm that I have received the net amount above in full and final settlement '
            'of my salary, leave, allowances and other dues from {{company.name}} for my employment, calculated in '
            'line with the Labour Act, 2074. Tax has been deducted under the Income Tax Act, 2058, and my Social '
            'Security Fund contributions remain with the Fund as the law provides.</p>'
            '<p>I confirm that I have returned all company property, documents and data, and that, apart from any '
            'statutory benefit payable by the Social Security Fund or another authority, I have no further claim '
            'against the company in respect of my employment.</p>'
            '<p>My duties of confidentiality continue after my employment.</p>'
            + _sign_both('The employee')
        ),
    },
    # ------------------------------------------------------------------- legal
    {
        'id': 'mutual-nda',
        'category': 'legal',
        'title': 'Mutual non-disclosure agreement',
        'description': 'Two-way NDA with a business partner, client or vendor before sharing confidential information.',
        'recipient': 'external',
        'inputs': _PARTY_INPUTS + (
            _l('purpose', 'Purpose of sharing information'),
            _n('term_years', 'Confidentiality lasts (years after the agreement ends)', default='3'),
        ),
        'body': (
            '<h1 style="text-align:center">Mutual non-disclosure agreement</h1>'
            '<p>This agreement is made on {{today}} between:</p>'
            '<ol>'
            '<li><strong>{{company.name}}</strong>, {{company.address}}, PAN {{company.pan}}; and</li>'
            '<li><strong>{{input.party_name}}</strong>, {{input.party_address}}, PAN {{input.party_pan}},</li>'
            '</ol>'
            '<p>each a "Party", together the "Parties".</p>'
            '<h3>1. Purpose</h3>'
            '<p>The Parties wish to share information for the following purpose (the "Purpose"): '
            '{{input.purpose}}</p>'
            '<h3>2. Confidential information</h3>'
            '<p>"Confidential Information" means any information, in any form, that one Party (the "Discloser") gives '
            'to the other (the "Recipient") in connection with the Purpose and that is marked confidential or would '
            'reasonably be understood to be confidential, including business plans, prices, customer and employee '
            'information, personal data, technical data, software and know-how.</p>'
            '<h3>3. Exclusions</h3>'
            '<p>Confidential Information does not include information that the Recipient can show:</p>'
            '<ul>'
            '<li>is or becomes public through no fault of the Recipient;</li>'
            '<li>was lawfully known to the Recipient before disclosure;</li>'
            '<li>is lawfully received from a third party without a duty of confidence; or</li>'
            '<li>is developed independently without use of the Confidential Information.</li>'
            '</ul>'
            + _INITIALS
            + '<h3>4. Obligations</h3>'
            '<p>The Recipient shall:</p>'
            '<ul>'
            '<li>use the Confidential Information only for the Purpose;</li>'
            '<li>keep it secret, with at least the care it uses for its own confidential information, and no less '
            'than reasonable care;</li>'
            '<li>disclose it only to its employees, officers and advisers who need it for the Purpose and are bound '
            'by duties of confidence at least as strict as this agreement; and</li>'
            '<li>handle any personal data in line with the Privacy Act, 2075.</li>'
            '</ul>'
            '<h3>5. Required disclosure</h3>'
            '<p>The Recipient may disclose Confidential Information when required by law, a court or a regulator, '
            'provided that, where permitted, it first tells the Discloser and discloses only what is required.</p>'
            '<h3>6. Return or destruction</h3>'
            '<p>On request, or when the Purpose ends, the Recipient shall return or destroy the Confidential '
            'Information and confirm this in writing, except copies it must keep by law.</p>'
            '<h3>7. No licence or commitment</h3>'
            '<p>All Confidential Information remains the Discloser\'s property. Nothing in this agreement grants any '
            'licence or obliges either Party to enter into any further transaction.</p>'
            + _INITIALS
            + '<h3>8. Term</h3>'
            '<p>This agreement starts on the date above and continues until either Party ends it by 30 days\' written '
            'notice. The obligations of confidence continue for {{input.term_years}} years after it ends.</p>'
            '<h3>9. Remedies</h3>'
            '<p>A breach may cause harm for which damages alone are not enough. The Discloser may seek an injunction '
            'or other relief from a competent court, in addition to compensation under the Contract Act, 2056.</p>'
            '<h3>10. Governing law and disputes</h3>'
            '<p>This agreement is governed by the laws of Nepal, including the Contract Act, 2056. The Parties shall '
            'first try to settle any dispute by negotiation; failing that, the dispute shall be referred to '
            'arbitration under the Arbitration Act, 2055, or to the competent court in Nepal.</p>'
            '<h3>11. General</h3>'
            '<p>This is the whole agreement on its subject. Changes must be in writing signed by both Parties. It may '
            'be signed electronically and in counterparts.</p>'
            + _INITIALS
            + _sign_both('For {{input.party_name}}')
        ),
    },
    {
        'id': 'employee-confidentiality-ip',
        'category': 'legal',
        'title': 'Confidentiality and IP assignment',
        'description': 'Employee agrees to keep company information confidential and assigns work they create.',
        'recipient': 'employee',
        'inputs': (
            _l('prior_inventions', 'Prior inventions the employee keeps (or "None")', required=False, default='None'),
        ),
        'body': (
            '<h1 style="text-align:center">Confidentiality and intellectual property agreement</h1>'
            '<p>This agreement is made on {{today}} between {{company.name}}, {{company.address}} (the "Company"), and '
            '{{employee.name}}, {{designation}}, employee code {{employee.code}} (the "Employee").</p>'
            '<h3>1. Confidential information</h3>'
            '<p>"Confidential Information" means all non-public information of the Company, its group companies, '
            'clients, suppliers and employees that the Employee learns during employment, including business plans, '
            'financial data, prices, customer lists, personal data, source code, designs, processes and know-how.</p>'
            '<h3>2. Duty of confidence</h3>'
            '<p>During and after employment, the Employee shall:</p>'
            '<ul>'
            '<li>use Confidential Information only to do the Employee\'s work for the Company;</li>'
            '<li>not disclose it to anyone outside the Company, or to colleagues who do not need it, without '
            'authorisation;</li>'
            '<li>not copy, remove or send it to personal devices, e-mail or cloud accounts; and</li>'
            '<li>handle personal data only as the Privacy Act, 2075 and Company policy allow.</li>'
            '</ul>'
            '<p>This does not stop the Employee from making a disclosure that the law requires or protects.</p>'
            + _INITIALS
            + '<h3>3. Intellectual property</h3>'
            '<p>All work the Employee creates, alone or with others, in the course of employment or using Company '
            'time, resources or information, including software, documents, designs, inventions, data and '
            'improvements ("Work Product"), belongs to the Company. To the extent the law allows, the Employee '
            'assigns to the Company all rights in the Work Product, including copyright, and waives any moral rights '
            'that may be waived.</p>'
            '<p>The Employee shall tell the Company promptly about any Work Product and, during and after '
            'employment, sign any document reasonably needed to protect or register the Company\'s rights, at the '
            'Company\'s cost.</p>'
            '<h3>4. Prior inventions</h3>'
            '<p>The following work created before employment is excluded and remains the Employee\'s: '
            '{{input.prior_inventions}}</p>'
            '<h3>5. Return of property</h3>'
            '<p>When employment ends, or when asked, the Employee shall return all Company property, documents and '
            'data and delete any copies held on personal devices or accounts.</p>'
            + _INITIALS
            + '<h3>6. Breach</h3>'
            '<p>Breach of this agreement may lead to disciplinary action under the Labour Act, 2074 and Company '
            'policy, and to a claim for compensation or an injunction.</p>'
            '<h3>7. General</h3>'
            '<p>This agreement adds to the Employee\'s terms of employment and continues after employment ends. It is '
            'governed by the laws of Nepal.</p>'
            + _sign_both('The Employee')
        ),
    },
    {
        'id': 'non-solicitation-agreement',
        'category': 'legal',
        'title': 'Non-solicitation agreement',
        'description': 'Employee agrees not to poach the company\'s staff or clients for a period after leaving.',
        'recipient': 'employee',
        'inputs': (
            _n('months', 'Restriction period after leaving (months)', default='12'),
        ),
        'body': (
            '<h1 style="text-align:center">Non-solicitation agreement</h1>'
            '<p>This agreement is made on {{today}} between {{company.name}} (the "Company") and {{employee.name}}, '
            '{{designation}} (the "Employee").</p>'
            '<h3>1. Why this agreement</h3>'
            '<p>In the course of employment the Employee builds relationships with the Company\'s staff, clients and '
            'business partners and learns confidential information about them. This agreement protects those '
            'relationships in a way that is reasonable and limited.</p>'
            '<h3>2. Staff</h3>'
            '<p>During employment and for {{input.months}} months after it ends, the Employee shall not, directly or '
            'through anyone else, solicit or encourage any employee of the Company with whom the Employee worked in '
            'the last 12 months of employment to leave the Company.</p>'
            '<h3>3. Clients</h3>'
            '<p>For the same period, the Employee shall not solicit, for a business that competes with the Company, '
            'any client or prospective client of the Company with whom the Employee dealt, or about whom the Employee '
            'received confidential information, in the last 12 months of employment.</p>'
            '<h3>4. What is not restricted</h3>'
            '<p>This agreement does not stop the Employee from working in the Employee\'s profession, responding to a '
            'general advertisement, or dealing with a person who approaches the Employee without any solicitation.</p>'
            '<h3>5. Reasonableness</h3>'
            '<p>The parties agree that these restrictions are reasonable. If any part is found to be wider than the '
            'law allows, it shall apply to the extent that is enforceable, in line with the Contract Act, 2056.</p>'
            '<h3>6. Remedies</h3>'
            '<p>If the Employee breaches this agreement, the Company may seek an injunction and compensation from a '
            'competent court.</p>'
            '<h3>7. Governing law</h3>'
            '<p>This agreement is governed by the laws of Nepal.</p>'
            + _sign_both('The Employee')
        ),
    },
    {
        'id': 'consent-data-processing',
        'category': 'legal',
        'title': 'Consent to personal data processing',
        'description': 'Employee consents to how the company collects and uses personal data (Privacy Act, 2075).',
        'recipient': 'employee',
        'inputs': (
            _t('privacy_contact', 'Privacy contact (name / e-mail)'),
        ),
        'body': (
            '<h1 style="text-align:center">Consent to the processing of personal data</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}}), {{designation}}</p>'
            '<p>{{company.name}} (the "Company") collects and uses personal data about its employees in line with the '
            'Privacy Act, 2075. This notice explains what we collect and why, and asks for your consent where it is '
            'needed.</p>'
            '<h3>1. Data we collect</h3>'
            '<ul>'
            '<li>Identity and contact details: name, photograph, citizenship, date of birth, addresses, phone and '
            'e-mail.</li>'
            '<li>Employment details: position, attendance, leave, performance and disciplinary records.</li>'
            '<li>Financial details: salary, bank account, PAN, Social Security Fund, provident fund and CIT numbers.</li>'
            '<li>Family and emergency contacts, and health information you give us for leave or insurance.</li>'
            '<li>Records of the use of company systems, devices and premises, including access logs and, where used, '
            'biometric attendance.</li>'
            '</ul>'
            '<h3>2. Why we use it</h3>'
            '<ul>'
            '<li>To manage your employment, pay your salary and provide benefits.</li>'
            '<li>To meet legal duties, including under the Labour Act, 2074, the Income Tax Act, 2058 and the '
            'Contribution Based Social Security Act, 2074.</li>'
            '<li>To keep our premises, systems and information secure.</li>'
            '</ul>'
            '<h3>3. Who we share it with</h3>'
            '<p>We share your data only as needed with government authorities, the Social Security Fund, banks, '
            'insurers, our group companies and service providers (such as our HR and payroll system), who must keep '
            'it confidential and secure.</p>'
            '<h3>4. How long we keep it</h3>'
            '<p>We keep your data for as long as you are employed and afterwards for as long as the law requires or '
            'we need it to deal with claims.</p>'
            '<h3>5. Your rights</h3>'
            '<p>You may ask to see the data we hold about you, ask us to correct it, and withdraw any consent you have '
            'given, where the law allows. Please contact {{input.privacy_contact}}.</p>'
            '<h3>6. Consent</h3>'
            '<p>I have read this notice. I consent to the Company collecting, using, storing and sharing my personal '
            'data, including sensitive data such as health and biometric data, for the purposes described above.</p>'
            + _sign_recipient_only('The employee')
        ),
    },
    # ------------------------------------------------------------- contractors
    {
        'id': 'independent-contractor-agreement',
        'category': 'contractors',
        'title': 'Independent contractor agreement',
        'description': 'Engages an individual or firm as an independent contractor, not an employee.',
        'recipient': 'external',
        'inputs': _PARTY_INPUTS + (
            _l('services', 'Services to be provided'),
            _d('start_date', 'Start date'),
            _d('end_date', 'End date'),
            _t('fee', 'Fee (e.g. NPR 80,000 per month, or NPR 5,000 per hour)'),
            _n('payment_days', 'Pay invoices within (days)', default='15'),
            _n('notice_days', 'Notice to end early (days)', default='15'),
        ),
        'body': (
            '<h1 style="text-align:center">Independent contractor agreement</h1>'
            '<p>This agreement is made on {{today}} between <strong>{{company.name}}</strong>, {{company.address}}, '
            'PAN {{company.pan}} (the "Company"), and <strong>{{input.party_name}}</strong>, '
            '{{input.party_address}}, PAN {{input.party_pan}} (the "Contractor").</p>'
            '<h3>1. Services</h3>'
            '<p>The Contractor shall provide the following services (the "Services"):</p>'
            '<p>{{input.services}}</p>'
            '<p>The Contractor shall perform the Services with due skill and care, to the standard expected of a '
            'competent professional, and meet the timelines agreed with the Company.</p>'
            '<h3>2. Term</h3>'
            '<p>This agreement runs from {{input.start_date}} to {{input.end_date}}, unless ended earlier under '
            'clause 9 or extended in writing.</p>'
            '<h3>3. Independent contractor</h3>'
            '<p>The Contractor is an independent contractor, not an employee of the Company. The Contractor decides '
            'how, when and where to perform the Services, provides the Contractor\'s own tools, and is not entitled '
            'to salary, leave, festival allowance, Social Security Fund contributions or any other employee benefit. '
            'The Labour Act, 2074 does not apply to this engagement.</p>'
            + _INITIALS
            + '<h3>4. Fees and payment</h3>'
            '<p>The Company shall pay the Contractor {{input.fee}}, against a valid invoice (VAT invoice where the '
            'Contractor is VAT-registered), within {{input.payment_days}} days of receipt. The Company will deduct '
            'tax at source as the Income Tax Act, 2058 requires and give the Contractor a TDS certificate. The '
            'Contractor is responsible for the Contractor\'s own taxes and registrations.</p>'
            '<h3>5. Expenses</h3>'
            '<p>The Company reimburses only expenses it has approved in writing in advance, against receipts.</p>'
            '<h3>6. Confidentiality</h3>'
            '<p>The Contractor shall keep confidential all non-public information of the Company and its clients, use '
            'it only for the Services, and return or destroy it when the agreement ends. Personal data shall be '
            'handled in line with the Privacy Act, 2075. This clause continues after the agreement ends.</p>'
            '<h3>7. Intellectual property</h3>'
            '<p>On payment, all deliverables and work created for the Company under this agreement belong to the '
            'Company, and the Contractor assigns all rights in them to the Company. The Contractor keeps its '
            'pre-existing tools and know-how, and grants the Company a free, permanent licence to use any of them '
            'included in the deliverables.</p>'
            + _INITIALS
            + '<h3>8. Warranties and liability</h3>'
            '<p>The Contractor warrants that the Services and deliverables are original, do not infringe anyone\'s '
            'rights, and comply with the law. The Contractor shall indemnify the Company against losses caused by a '
            'breach of this warranty or by the Contractor\'s negligence.</p>'
            '<h3>9. Termination</h3>'
            '<p>Either party may end this agreement by giving {{input.notice_days}} days\' written notice. Either '
            'party may end it at once if the other commits a material breach and does not remedy it within seven days '
            'of notice. The Company shall pay for Services properly performed up to the end date.</p>'
            '<h3>10. Non-solicitation</h3>'
            '<p>During this agreement and for six months after, the Contractor shall not solicit the Company\'s '
            'employees to leave the Company.</p>'
            '<h3>11. Governing law and disputes</h3>'
            '<p>This agreement is governed by the laws of Nepal, including the Contract Act, 2056. Disputes shall be '
            'settled first by negotiation, and failing that by arbitration under the Arbitration Act, 2055 or by the '
            'competent court in Nepal.</p>'
            '<h3>12. General</h3>'
            '<p>This is the whole agreement between the parties on its subject. Changes must be in writing signed by '
            'both. Neither party may assign it without the other\'s written consent. It may be signed '
            'electronically.</p>'
            + _INITIALS
            + _sign_both('The Contractor: {{input.party_name}}')
        ),
    },
    {
        'id': 'statement-of-work',
        'category': 'contractors',
        'title': 'Statement of work',
        'description': 'Defines the scope, deliverables, timeline and fees of one project under a master agreement.',
        'recipient': 'external',
        'inputs': _PARTY_INPUTS + (
            _t('sow_number', 'SOW number'),
            _t('master_agreement', 'Master agreement it falls under (name and date)'),
            _t('project_name', 'Project name'),
            _l('scope', 'Scope of work'),
            _l('deliverables', 'Deliverables and milestones (with dates)'),
            _l('out_of_scope', 'Out of scope', required=False),
            _d('start_date', 'Start date'),
            _d('end_date', 'End date'),
            _n('total_fee', 'Total fee (NPR, excluding VAT)'),
            _l('payment_schedule', 'Payment schedule'),
            _t('company_contact', 'Company project contact'),
            _t('party_contact', 'Supplier project contact'),
        ),
        'body': (
            '<h1 style="text-align:center">Statement of work</h1>'
            '<p>SOW No. {{input.sow_number}} · Date: {{today}}</p>'
            '<p>This statement of work ("SOW") is made between <strong>{{company.name}}</strong> (the "Company") and '
            '<strong>{{input.party_name}}</strong>, {{input.party_address}}, PAN {{input.party_pan}} (the '
            '"Supplier"), under {{input.master_agreement}} (the "Agreement"). The terms of the Agreement apply to '
            'this SOW. If they conflict, the Agreement prevails unless this SOW expressly says otherwise.</p>'
            '<h3>1. Project</h3>'
            '<p>{{input.project_name}}, from {{input.start_date}} to {{input.end_date}}.</p>'
            '<h3>2. Scope of work</h3>'
            '<p>{{input.scope}}</p>'
            '<h3>3. Deliverables and milestones</h3>'
            '<p>{{input.deliverables}}</p>'
            '<h3>4. Out of scope</h3>'
            '<p>{{input.out_of_scope}}</p>'
            '<h3>5. Acceptance</h3>'
            '<p>The Company will review each deliverable within seven working days of delivery and either accept it '
            'or list the defects in writing. The Supplier will correct the defects and resubmit. A deliverable is '
            'accepted when the Company confirms in writing, or if it gives no response within the review period.</p>'
            '<h3>6. Fees and payment</h3>'
            '<p>Total fee: <strong>NPR {{input.total_fee}}</strong>, plus VAT where applicable, payable as follows:</p>'
            '<p>{{input.payment_schedule}}</p>'
            '<p>Payments are subject to tax deducted at source under the Income Tax Act, 2058.</p>'
            '<h3>7. Changes</h3>'
            '<p>Changes to scope, timeline or fees must be agreed in a written change request signed by both '
            'parties.</p>'
            '<h3>8. Contacts</h3>'
            '<p>Company: {{input.company_contact}}<br>Supplier: {{input.party_contact}}</p>'
            + _sign_both('For the Supplier: {{input.party_name}}')
        ),
    },
    {
        'id': 'consultancy-agreement',
        'category': 'contractors',
        'title': 'Consultancy agreement',
        'description': 'Engages a consultant to give professional advice for a fee over a set period.',
        'recipient': 'external',
        'inputs': _PARTY_INPUTS + (
            _l('scope', 'Scope of consultancy'),
            _d('start_date', 'Start date'),
            _d('end_date', 'End date'),
            _t('fee', 'Fee (e.g. NPR 150,000 per month, or NPR 10,000 per day)'),
            _t('reporting', 'Reports to / reporting arrangement'),
        ),
        'body': (
            '<h1 style="text-align:center">Consultancy agreement</h1>'
            '<p>This agreement is made on {{today}} between <strong>{{company.name}}</strong>, {{company.address}} '
            '(the "Company"), and <strong>{{input.party_name}}</strong>, {{input.party_address}}, PAN '
            '{{input.party_pan}} (the "Consultant").</p>'
            '<h3>1. Engagement</h3>'
            '<p>The Company engages the Consultant to provide the following consultancy services (the "Services") from '
            '{{input.start_date}} to {{input.end_date}}:</p>'
            '<p>{{input.scope}}</p>'
            '<h3>2. Reporting</h3>'
            '<p>{{input.reporting}}. The Consultant shall give progress updates and written reports as reasonably '
            'requested.</p>'
            '<h3>3. Standard of work</h3>'
            '<p>The Consultant shall provide the Services with professional skill, care and independence, and comply '
            'with applicable laws and the Company\'s policies when on its premises or using its systems.</p>'
            '<h3>4. Fees</h3>'
            '<p>The Company shall pay the Consultant {{input.fee}}, against a valid invoice, within 15 days of '
            'receipt. Payments are subject to tax deducted at source under the Income Tax Act, 2058, and VAT where '
            'applicable. Pre-approved travel and other expenses are reimbursed against receipts.</p>'
            '<h3>5. Status</h3>'
            '<p>The Consultant is independent and not an employee, agent or partner of the Company, and has no '
            'authority to bind the Company. The Consultant is not entitled to employee benefits.</p>'
            '<h3>6. Conflicts of interest</h3>'
            '<p>The Consultant shall tell the Company of any actual or potential conflict of interest and shall not '
            'advise a competitor on the same matter during the term without the Company\'s written consent.</p>'
            '<h3>7. Confidentiality and work product</h3>'
            '<p>The Consultant shall keep the Company\'s information confidential during and after the term, and '
            'handle personal data in line with the Privacy Act, 2075. Reports and other work product prepared for the '
            'Company belong to the Company on payment.</p>'
            '<h3>8. Liability</h3>'
            '<p>The Consultant is responsible for losses caused by the Consultant\'s negligence or breach. Neither '
            'party is liable for indirect or consequential loss.</p>'
            '<h3>9. Termination</h3>'
            '<p>Either party may end this agreement by 15 days\' written notice, or at once for a material breach not '
            'remedied within seven days of notice. Fees for Services performed to the end date remain payable.</p>'
            '<h3>10. Governing law</h3>'
            '<p>This agreement is governed by the laws of Nepal, including the Contract Act, 2056. Disputes shall be '
            'settled by negotiation and, failing that, by arbitration under the Arbitration Act, 2055 or the '
            'competent court in Nepal.</p>'
            + _sign_both('The Consultant: {{input.party_name}}')
        ),
    },
    {
        'id': 'service-agreement-vendor',
        'category': 'contractors',
        'title': 'Service agreement (vendor)',
        'description': 'Engages a vendor for an ongoing service such as cleaning, security, IT support or catering.',
        'recipient': 'external',
        'inputs': _PARTY_INPUTS + (
            _l('services', 'Services and service levels'),
            _t('service_location', 'Where the services are provided'),
            _d('start_date', 'Start date'),
            _n('term_months', 'Term (months)', default='12'),
            _n('monthly_fee', 'Monthly fee (NPR, excluding VAT)'),
            _n('notice_days', 'Notice to end (days)', default='30'),
        ),
        'body': (
            '<h1 style="text-align:center">Service agreement</h1>'
            '<p>This agreement is made on {{today}} between <strong>{{company.name}}</strong>, {{company.address}}, '
            'PAN {{company.pan}} (the "Client"), and <strong>{{input.party_name}}</strong>, {{input.party_address}}, '
            'PAN / VAT {{input.party_pan}} (the "Service Provider").</p>'
            '<h3>1. Services</h3>'
            '<p>The Service Provider shall provide the following services at {{input.service_location}} (the '
            '"Services"), to the service levels stated:</p>'
            '<p>{{input.services}}</p>'
            '<h3>2. Term</h3>'
            '<p>This agreement starts on {{input.start_date}} and runs for {{input.term_months}} months. It may be '
            'renewed by written agreement.</p>'
            '<h3>3. Fees and payment</h3>'
            '<p>The Client shall pay a monthly fee of NPR {{input.monthly_fee}} plus VAT, against a valid VAT invoice, '
            'within 30 days of receipt, less tax deducted at source under the Income Tax Act, 2058. Fees may be '
            'reduced in proportion for Services not provided.</p>'
            '<h3>4. Personnel</h3>'
            '<p>The Service Provider shall provide trained, suitable personnel, who remain its own employees. The '
            'Service Provider is solely responsible for their wages, benefits, Social Security Fund contributions, '
            'insurance and all other duties under the Labour Act, 2074 and other laws, and shall show proof of '
            'compliance on request. The Client may ask for any person to be replaced for good reason.</p>'
            '<h3>5. Conduct and safety</h3>'
            '<p>The Service Provider\'s personnel shall follow the Client\'s site rules, security and safety '
            'instructions while on its premises.</p>'
            '<h3>6. Confidentiality and data</h3>'
            '<p>The Service Provider shall keep the Client\'s information confidential and handle any personal data '
            'in line with the Privacy Act, 2075.</p>'
            '<h3>7. Liability and insurance</h3>'
            '<p>The Service Provider is responsible for loss or damage to the Client\'s property or people caused by '
            'its personnel, and shall keep suitable insurance.</p>'
            '<h3>8. Termination</h3>'
            '<p>Either party may end this agreement by {{input.notice_days}} days\' written notice. Either party may '
            'end it at once for a material breach not remedied within seven days of notice.</p>'
            '<h3>9. Governing law</h3>'
            '<p>This agreement is governed by the laws of Nepal, including the Contract Act, 2056. Disputes shall be '
            'settled by negotiation and, failing that, by arbitration under the Arbitration Act, 2055 or the '
            'competent court in Nepal.</p>'
            + _sign_both('For the Service Provider: {{input.party_name}}', 'For the Client: {{company.name}}')
        ),
    },
    # ---------------------------------------------------------------- policies
    {
        'id': 'policy-acknowledgement',
        'category': 'policies',
        'title': 'Policy acknowledgement',
        'description': 'Employee confirms they have read and will follow a named company policy.',
        'recipient': 'employee',
        'inputs': (
            _t('policy_name', 'Policy name'),
            _t('policy_version', 'Policy version / date'),
        ),
        'body': (
            '<h1 style="text-align:center">Policy acknowledgement</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}})<br>Designation: {{designation}}, '
            '{{department}}</p>'
            '<p>Policy: <strong>{{input.policy_name}}</strong>, version {{input.policy_version}}</p>'
            '<p>I confirm that:</p>'
            '<ol>'
            '<li>I have received and read the {{input.policy_name}} of {{company.name}}.</li>'
            '<li>I have had the opportunity to ask questions about it, and I understand it.</li>'
            '<li>I agree to follow it, and any later version of which I am informed.</li>'
            '<li>I understand that breach of the policy may lead to disciplinary action under the company\'s '
            'disciplinary policy and the Labour Act, 2074.</li>'
            '</ol>'
            + _sign_recipient_only()
        ),
    },
    {
        'id': 'code-of-conduct-acknowledgement',
        'category': 'policies',
        'title': 'Code of conduct acknowledgement',
        'description': 'Employee confirms they have read the code of conduct and agree to its key commitments.',
        'recipient': 'employee',
        'inputs': (
            _t('code_version', 'Code of conduct version / date'),
            _t('report_to', 'Report concerns to (name / e-mail)'),
        ),
        'body': (
            '<h1 style="text-align:center">Code of conduct acknowledgement</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}}), {{designation}}, {{department}}</p>'
            '<p>I have received and read the Code of Conduct of {{company.name}} (version {{input.code_version}}). In '
            'particular, I agree to:</p>'
            '<ul>'
            '<li><strong>Act with integrity:</strong> be honest in my work, records and expense claims.</li>'
            '<li><strong>Respect others:</strong> treat colleagues, clients and the public with dignity, and not '
            'discriminate against, bully or harass anyone, including sexually, at work or in work-related '
            'settings.</li>'
            '<li><strong>Avoid conflicts of interest:</strong> disclose any personal interest that may affect my '
            'decisions, and not take outside work that conflicts with my duties.</li>'
            '<li><strong>Refuse bribes:</strong> not give or accept bribes, kickbacks or gifts that could influence a '
            'business decision.</li>'
            '<li><strong>Protect information:</strong> keep company, client and personal data confidential and '
            'secure, as the Privacy Act, 2075 and company policy require.</li>'
            '<li><strong>Use company property properly:</strong> use company assets, systems and time for work.</li>'
            '<li><strong>Work safely:</strong> follow health and safety rules and not work under the influence of '
            'alcohol or drugs.</li>'
            '<li><strong>Follow the law:</strong> comply with the laws of Nepal and company policies.</li>'
            '</ul>'
            '<p>I will report any breach of the Code that I see or suspect to {{input.report_to}}. I understand that '
            'reports made in good faith are protected and will not lead to retaliation.</p>'
            '<p>I understand that breach of the Code may lead to disciplinary action, as provided in the Labour Act, '
            '2074 and company policy.</p>'
            + _sign_recipient_only()
        ),
    },
    {
        'id': 'it-asset-handover',
        'category': 'policies',
        'title': 'IT asset handover',
        'description': 'Records company equipment issued to an employee and their responsibility for it.',
        'recipient': 'employee',
        'inputs': (
            _l('assets', 'Assets issued (item, make/model, serial no., condition)'),
            _d('issue_date', 'Date issued'),
            _n('declared_value', 'Total value (NPR)', required=False),
        ),
        'body': (
            '<h1 style="text-align:center">IT asset handover form</h1>'
            '<p>Employee: <strong>{{employee.name}}</strong> ({{employee.code}})<br>Designation: {{designation}}, '
            '{{department}}, {{branch}}<br>Date issued: {{input.issue_date}}</p>'
            '<h3>1. Assets issued</h3>'
            '<p>{{input.assets}}</p>'
            '<p>Total value: NPR {{input.declared_value}}</p>'
            '<h3>2. Responsibilities</h3>'
            '<p>I confirm that I have received the assets above in the condition stated, and I agree to:</p>'
            '<ul>'
            '<li>use them mainly for company work, as the IT policy allows;</li>'
            '<li>keep them secure, not lend them to others, and not install unapproved software;</li>'
            '<li>not disable security software, encryption or updates;</li>'
            '<li>report loss, theft or damage to IT and my manager at once (and to the police in case of theft);</li>'
            '<li>return them, with chargers and accessories, in good condition, apart from normal wear, when asked or '
            'when I leave.</li>'
            '</ul>'
            '<h3>3. Loss or damage</h3>'
            '<p>If an asset is lost or damaged through my negligence, or not returned, the company may recover a fair '
            'cost of repair or replacement, after hearing me, including from my final settlement, within the limits '
            'of the Labour Act, 2074.</p>'
            '<h3>4. Monitoring</h3>'
            '<p>I understand that company devices and accounts may be monitored for security and compliance, in line '
            'with company policy and the Privacy Act, 2075.</p>'
            + _sign_both('Received by the employee', 'Issued for {{company.name}}')
        ),
    },
    {
        'id': 'bond-training-agreement',
        'category': 'policies',
        'title': 'Training bond agreement',
        'description': 'Company funds training; employee agrees to serve a period or repay a reducing share.',
        'recipient': 'employee',
        'inputs': (
            _t('training_name', 'Training / course'),
            _t('provider', 'Provider and place'),
            _t('training_dates', 'Training dates'),
            _n('training_cost', 'Cost paid by the company (NPR)'),
            _n('service_months', 'Service period after training (months)'),
        ),
        'body': (
            '<h1 style="text-align:center">Training bond agreement</h1>'
            '<p>This agreement is made on {{today}} between {{company.name}} (the "Company") and {{employee.name}}, '
            '{{designation}}, employee code {{employee.code}} (the "Employee").</p>'
            '<h3>1. Training</h3>'
            '<p>The Company will send the Employee on {{input.training_name}}, provided by {{input.provider}}, on '
            '{{input.training_dates}}, and pay its cost of <strong>NPR {{input.training_cost}}</strong> (fees, travel '
            'and accommodation), in addition to the Employee\'s normal salary during the training.</p>'
            '<h3>2. Employee\'s commitments</h3>'
            '<ul>'
            '<li>Attend the full training and complete any assessment in good faith.</li>'
            '<li>Share the knowledge gained with colleagues as the Company reasonably asks.</li>'
            '<li>Continue to serve the Company for <strong>{{input.service_months}} months</strong> after the '
            'training ends (the "Service Period").</li>'
            '</ul>'
            '<h3>3. Repayment</h3>'
            '<p>If the Employee resigns, or is dismissed for misconduct, before the end of the Service Period, the '
            'Employee shall repay a share of the training cost in proportion to the part of the Service Period not '
            'served. For example, an Employee who leaves halfway through the Service Period repays half the cost.</p>'
            '<p>No repayment is due if the Company ends the employment for any reason other than misconduct, or if the '
            'Employee cannot continue because of serious illness or disability.</p>'
            '<h3>4. Recovery</h3>'
            '<p>The Employee authorises the Company to recover any amount due from the final settlement, within the '
            'limits of the Labour Act, 2074. Any balance shall be paid within 30 days of leaving.</p>'
            '<h3>5. Reasonableness</h3>'
            '<p>The parties agree that this repayment is a fair estimate of the Company\'s loss and not a penalty, and '
            'that the Employee remains free to resign by giving the notice in the Employee\'s terms of employment.</p>'
            '<h3>6. Governing law</h3>'
            '<p>This agreement is governed by the laws of Nepal, including the Labour Act, 2074 and the Contract Act, '
            '2056.</p>'
            + _sign_both('The Employee')
        ),
    },
)

SAMPLE_BY_ID = {s['id']: s for s in SAMPLES}
