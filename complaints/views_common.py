import json

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404

from . import access
from .models import ComplaintAttachment, Status


@login_required
def attachment_download(request, pk):
    att = get_object_or_404(ComplaintAttachment.objects.select_related("complaint"), pk=pk)
    if not access.can_view(request.user, att.complaint):
        raise Http404
    resp = HttpResponse(bytes(att.data), content_type=att.content_type)
    disp = "inline" if att.is_image or att.content_type == "application/pdf" else "attachment"
    safe_name = att.file_name.replace('"', "")
    resp["Content-Disposition"] = f'{disp}; filename="{safe_name}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp


def status_counts(qs):
    agg = qs.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status__in=[Status.PENDING, Status.ASSIGNED])),
        unassigned=Count("id", filter=Q(status=Status.PENDING)),
        in_progress=Count("id", filter=Q(status=Status.IN_PROGRESS)),
        resolved=Count("id", filter=Q(status=Status.RESOLVED)),
        rejected=Count("id", filter=Q(status=Status.REJECTED)),
        high_open=Count("id", filter=Q(priority="HIGH", status__in=[Status.PENDING, Status.ASSIGNED,
                                                                    Status.IN_PROGRESS])),
    )
    agg["resolution_rate"] = round(100 * agg["resolved"] / agg["total"]) if agg["total"] else 0
    return agg


def timeline_for(complaint, student_view=False):
    qs = complaint.updates.select_related("author")
    if student_view:
        qs = qs.filter(visible_to_student=True)
    return qs


def chart_json(labels, values, **extra):
    return json.dumps({"labels": list(labels), "values": list(values), **extra})


def query_string_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("export", None)
    return params.urlencode()
