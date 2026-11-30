from django.apps import AppConfig


class PayrollConfig(AppConfig):
    name = 'empora.payroll'
    label = 'payroll'

    def ready(self):
        # Tax savings requests are approved through the workflow engine (tax-savings.ts registerHandler/registerSummary).
        from empora.workflow.service import register_handler, register_summariser

        from .tax_savings import apply_tax_declaration_decision, tax_declaration_summary
        register_handler('tax_declaration', apply_tax_declaration_decision)
        register_summariser('tax_declaration', tax_declaration_summary)

        # Additional SSF requests (PP-3): an approval starts the amount from the requested month.
        from . import ssf_additional
        register_handler('ssf_additional', ssf_additional.apply_decision)
        register_summariser('ssf_additional', ssf_additional.summary)
        from . import education_fee
        register_handler('education_fee', education_fee.apply_decision)
        register_summariser('education_fee', education_fee.summary)
