from django.apps import AppConfig


class PayrollConfig(AppConfig):
    name = 'empora.payroll'
    label = 'payroll'

    def ready(self):
        # Tax savings requests are approved through the workflow engine (tax-savings.ts registerHandler/registerSummary).
        from empora.workflow.cards import register_card
        from empora.workflow.service import register_handler, register_summariser

        from .donations import apply_donation_decision, donation_card, donation_summary
        from .tax_savings import apply_tax_declaration_decision, tax_declaration_summary
        register_handler('tax_declaration', apply_tax_declaration_decision)
        register_summariser('tax_declaration', tax_declaration_summary)
        # Rigo's Stop Payment waits for approval with four-eyes on (PP-5).
        from .pay_stops import register as register_pay_stops
        register_pay_stops()
        from .pay_batches import register as register_pay_batches
        register_pay_batches()
        from .advances import register as register_advances
        register_advances()
        # Donations an employee sends (PP-20): HR's step unless the company sets a flow for them.
        register_handler('donation_entry', apply_donation_decision)
        register_summariser('donation_entry', donation_summary)
        register_card('donation_entry', donation_card)

        # Additional SSF requests (PP-3): an approval starts the amount from the requested month.
        from . import ssf_additional
        register_handler('ssf_additional', ssf_additional.apply_decision)
        register_summariser('ssf_additional', ssf_additional.summary)
        from . import education_fee
        register_handler('education_fee', education_fee.apply_decision)
        register_summariser('education_fee', education_fee.summary)
        # CIT requests (PP-18).
        from . import cit_plans
        cit_plans.register()
        # Insurance record requests (PP-19).
        from . import insurance
        insurance.register()
