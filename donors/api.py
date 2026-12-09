from datetime import date
from functools import wraps
import hashlib

from django.http import JsonResponse
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_safe

from .data import METRICS, appointment_data, eligibility_for, latest_reading, observations, reading, sync_data
from .models import ApiToken, Appointment, Donation, DonationType


def token_digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def grant(scope):
    def decorator(view):
        @wraps(view)
        @require_safe
        def wrapped(request, *args, **kwargs):
            auth = request.headers.get("Authorization", "")
            token = None
            if auth.startswith("Bearer cbs_") and len(auth) < 150:
                token = ApiToken.objects.select_related("owner").filter(
                    digest=token_digest(auth[7:]), owner__is_active=True,
                ).first()
            if not token:
                response = JsonResponse({"error": "A valid bearer token is required."}, status=401)
                response["WWW-Authenticate"] = "Bearer"
                return response
            if scope not in token.scopes:
                return JsonResponse({"error": "This token lacks the required scope."}, status=403)
            return view(request, token.owner, *args, **kwargs)
        return wrapped
    return decorator


def pagination(request, records, serialize):
    try:
        limit = int(request.GET.get("limit", 50))
        offset = int(request.GET.get("offset", 0))
        if not 1 <= limit <= 200 or offset < 0 or offset > 2_147_483_647:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Use a limit of 1–200 and a non-negative offset."}, status=400)
    results = list(records[offset:offset + limit + 1])
    return {
        "results": [serialize(record) for record in results[:limit]],
        "next_offset": offset + limit if len(results) > limit else None,
    }


def donation_query(request, owner):
    query = Donation.objects.filter(owner=owner)
    kind = request.GET.get("type")
    if kind:
        if kind not in DonationType.values:
            raise ValueError("Use blood, plasma, or platelets for type.")
        query = query.filter(kind=kind)
    try:
        first = date.fromisoformat(request.GET["from"]) if "from" in request.GET else None
        last = date.fromisoformat(request.GET["to"]) if "to" in request.GET else None
        if first and last and last < first:
            raise ValueError
    except ValueError as error:
        raise ValueError("Use an ordered date range in YYYY-MM-DD format.") from error
    if first:
        query = query.filter(donated_on__gte=first)
    if last:
        query = query.filter(donated_on__lte=last)
    return query


def metric_view(metric):
    @grant(METRICS[metric][2])
    def view(request, owner):
        try:
            query = donation_query(request, owner)
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=400)
        history = pagination(request, observations(query, metric), lambda row: reading(row, metric))
        if isinstance(history, JsonResponse):
            return history
        latest = latest_reading(owner, Donation.objects.filter(owner=owner), metric)
        return JsonResponse({"latest": latest, "history": history})
    return view


@grant("donations")
def donations(request, owner):
    try:
        query = donation_query(request, owner)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    result = pagination(request, query, lambda row: {
        "id": row.id, "donated_on": row.donated_on, "type": row.kind or None,
        **{metric: reading(row, metric) for metric in METRICS},
    })
    return result if isinstance(result, JsonResponse) else JsonResponse(result)


@grant("eligibility")
def eligibility(request, owner):
    return JsonResponse({"results": list(eligibility_for(owner))})


@grant("appointments")
def appointments(request, owner):
    query = Appointment.objects.filter(owner=owner)
    if "changed_since" in request.GET:
        try:
            since = parse_datetime(request.GET["changed_since"])
            if since is None or since.utcoffset() is None:
                raise ValueError
        except (ValueError, OverflowError):
            return JsonResponse({"error": "Use an ISO 8601 timestamp with a UTC offset for changed_since."}, status=400)
        query = query.filter(updated_at__gt=since).order_by("updated_at", "id")
    result = pagination(request, query, appointment_data)
    return result if isinstance(result, JsonResponse) else JsonResponse(result)


@grant("sync-status")
def sync_status(request, owner):
    result = sync_data(owner)
    del result["browser_ready"]
    return JsonResponse(result)
