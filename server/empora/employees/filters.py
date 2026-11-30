"""django-filter FilterSet of the employee list (status, search, branch, join and exit dates, PAN lookup through the
blind index). The query is validated first (serializers.EmployeeListQuery) so bad values get the TS messages. The
branch and the dates are the annotations of service.with_placement_and_dates, the ones Insights counts with."""
from __future__ import annotations

import django_filters
from django.db.models import Q

from empora.core.blind_index import pan_index_candidates


class EmployeeFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(method='by_status')
    search = django_filters.CharFilter(method='by_text')
    # Rigo's filters (CH-4): the record's own text fields, matched whole without regard to case.
    jobLevel = django_filters.CharFilter(field_name='job_level', lookup_expr='iexact')
    designation = django_filters.CharFilter(field_name='designation', lookup_expr='iexact')
    businessUnit = django_filters.CharFilter(field_name='business_unit', lookup_expr='iexact')
    workLocation = django_filters.CharFilter(field_name='work_location', lookup_expr='iexact')
    cluster = django_filters.CharFilter(field_name='cluster', lookup_expr='iexact')
    functionalTitle = django_filters.CharFilter(field_name='functional_title', lookup_expr='iexact')
    gender = django_filters.CharFilter(field_name='gender')
    civilStatus = django_filters.CharFilter(field_name='civil_status')
    # Today's branch, or the latest one for someone without a current assignment (an exited employee keeps theirs).
    branchId = django_filters.UUIDFilter(field_name='placed_branch')
    joinedFrom = django_filters.DateFilter(field_name='joined', lookup_expr='gte')
    joinedTo = django_filters.DateFilter(field_name='joined', lookup_expr='lte')
    exitedFrom = django_filters.DateFilter(field_name='exited', lookup_expr='gte')
    exitedTo = django_filters.DateFilter(field_name='exited', lookup_expr='lte')
    activeOn = django_filters.DateFilter(method='by_active_on')
    pan = django_filters.CharFilter(method='by_pan')

    def by_active_on(self, qs, name, value):
        """On the books that day: joined on or before it, exit date (if any) after it (Insights' month-end headcount)."""
        if not value:
            return qs
        return qs.filter(Q(joined__lte=value) & (Q(exited__isnull=True) | Q(exited__gt=value)))

    def by_status(self, qs, name, value):
        """active or exited; retired: those who left by retirement (the `retired` annotation of the list)."""
        if value == 'retired':
            return qs.filter(status='exited', retired=True)
        return qs.filter(status=value) if value else qs

    def by_text(self, qs, name, value):
        """Code, the second number (Rigo's EIN) or name (English or Nepali); typed % and _ are matched literally."""
        if not value:
            return qs
        return qs.filter(Q(emp_code__icontains=value) | Q(alt_code__icontains=value) | Q(name_en__icontains=value)
                         | Q(name_ne__icontains=value))

    def by_pan(self, qs, name, value):
        return qs.filter(pan_bidx__in=pan_index_candidates(value)) if value else qs
