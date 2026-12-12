from pathlib import Path
from datetime import timedelta
import secrets
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.management import call_command, CommandError
from io import StringIO
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Max
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .api import token_digest
from .data import METRICS, display_value, donor_timezone, eligibility_for, latest_reading, reading, sync_data
from .forms import DashboardImportForm, DonationForm, MetricForm, NextDateForm, PreferencesForm, RegisterForm, TokenForm
from .jobs import ACTIVE, disconnect, enqueue, lock_owner
from .models import ApiToken, Appointment, Donation, DonationType, DonorSettings, Eligibility, Invite, MetricSnapshot, SyncJob
from .portal import dashboard_data


TREND_PERIODS = {
    "all": ("All time", None),
    "90d": ("Last 90 days", 90),
    "365d": ("Last 365 days", 365),
}


def rate_limit(request, action):
    key = f"rate:{action}:{request.META.get('REMOTE_ADDR', '')}"
    cache.add(key, 0, 300)
    try:
        return cache.incr(key) > 30
    except ValueError:
        return False


class DonorLogin(LoginView):
    template_name = "registration/login.html"

    def post(self, request, *args, **kwargs):
        if rate_limit(request, "login"):
            return HttpResponse("Too many sign-in attempts. Try again in a few minutes.", status=429)
        return super().post(request, *args, **kwargs)


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if request.method == "POST" and rate_limit(request, "register"):
        return HttpResponse("Too many registration attempts. Try again in a few minutes.", status=429)
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        digest = token_digest(form.cleaned_data["code"])
        with transaction.atomic():
            invite = Invite.objects.filter(digest=digest, expires_at__gt=timezone.now(), used_at=None).first()
            if invite and invite.grants_admin and get_user_model().objects.filter(is_staff=True).exists():
                invite = None
            if invite and Invite.objects.filter(pk=invite.pk, used_at=None).update(used_at=timezone.now()):
                user = form.save(commit=False)
                user.is_staff = invite.grants_admin
                user.save()
                login(request, user)
                return redirect("dashboard")
        form.add_error("code", "This invitation is invalid, expired, or already used.")
    return render(request, "registration/register.html", {"form": form})


def firefox_pairing(user):
    if not settings.FIREFOX_PAIRING_DIR:
        return None
    token = Path(settings.FIREFOX_PAIRING_DIR) / "token"
    if not token.is_file():
        return "available" if user.is_staff else None
    if ApiToken.objects.filter(owner=user, digest=token_digest(token.read_text().strip())).exists():
        return "paired"
    return None


@login_required
@require_POST
def firefox_refresh(request):
    if firefox_pairing(request.user) != "paired":
        raise Http404
    (Path(settings.FIREFOX_PAIRING_DIR) / "refresh").touch()
    messages.success(request, "Firefox refresh requested. Reload this overview in about 30 seconds.")
    return redirect("dashboard")


@login_required
def dashboard(request):
    all_records = Donation.objects.filter(owner=request.user)
    kind = request.GET.get("type", "")
    kind = kind if kind in DonationType.values else ""
    records = all_records.filter(kind=kind) if kind else all_records
    period = request.GET.get("period", "all")
    period = period if period in TREND_PERIODS else "all"
    zone = donor_timezone(request.user)
    days = TREND_PERIODS[period][1]
    if days is not None:
        today = timezone.localdate(timezone=ZoneInfo(zone))
        records = records.filter(donated_on__range=(today - timedelta(days=days - 1), today))
    page = Paginator(records, 25).get_page(request.GET.get("page"))
    history = list(records.order_by("donated_on", "id"))
    current = []
    for metric, (label, unit, _) in METRICS.items():
        latest = latest_reading(request.user, all_records, metric)
        chart = []
        for record in history:
            measurement = reading(record, metric)
            chart.append({
                "date": record.donated_on.isoformat(), "value": measurement["value"] if measurement else None,
                "source": measurement["source"] if measurement else None,
                "type": record.get_kind_display(),
            })
        current.append({
            "key": metric, "title": label, "unit": "min:sec" if metric == "bleed_time" else unit,
            "display": display_value(metric, latest["value"] if latest else None),
            "source": latest["source"] if latest else None, "date": latest["observed_on"] if latest else None,
            "donation_id": latest["donation_id"] if latest else None,
            "chart": chart, "reading_count": sum(point["value"] is not None for point in chart),
        })
    rows = []
    for record in page:
        measurements = []
        for metric in METRICS:
            measurement = reading(record, metric)
            measurements.append({
                "key": metric, "display": display_value(metric, measurement["value"] if measurement else None),
                "source": measurement["source"] if measurement else None,
            })
        rows.append({"record": record, "measurements": measurements})
    appointments = Appointment.objects.filter(
        owner=request.user, status="scheduled", starts_at__gte=timezone.now(),
    )[:10]
    card_updates = [
        model.objects.filter(owner=request.user).aggregate(latest=Max("observed_at"))["latest"]
        for model in (MetricSnapshot, Eligibility)
    ]
    can_connect = bool(
        not settings.FIREFOX_PAIRING_DIR and settings.BROWSER_BRIDGE_URL and settings.BROWSER_BRIDGE_KEY
    )
    return render(request, "dashboard.html", {
        "firefox_pairing": firefox_pairing(request.user),
        "firefox_status": cache.get(f"firefox:{request.user.pk}", "Open the Firefox viewer and check that the import script is installed and the CBS dashboard is open."),
        "card_update": max(filter(None, card_updates), default=None),
        "metrics": current, "eligibility": list(eligibility_for(request.user)),
        "has_trends": any(metric["reading_count"] for metric in current),
        "history": rows, "history_page": page, "appointments": appointments,
        "sync": sync_data(request.user) if can_connect else None,
        "types": DonationType.choices, "kind": kind, "timezone": zone,
        "periods": [(key, label) for key, (label, _) in TREND_PERIODS.items()], "period": period,
        "can_connect": can_connect,
    })


@login_required
def add_donation(request):
    form = DonationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        values = {metric: form.cleaned_data[metric] for metric in METRICS if form.cleaned_data[metric] is not None}
        with transaction.atomic():
            lock_owner(request.user.pk)
            Donation.objects.create(
                owner=request.user, donated_on=form.cleaned_data["donated_on"],
                kind=form.cleaned_data["kind"], manual_values=values,
            )
        return redirect("dashboard")
    return render(request, "form.html", {"title": "Add donation", "form": form, "back": "/"})


def donation_for_reading(owner, day, kind):
    records = Donation.objects.filter(owner=owner, donated_on=day).select_for_update()
    if kind:
        matches = list(records.filter(kind=kind)[:2])
        if not matches:
            matches = list(records.filter(kind="", source_key="")[:2])
    else:
        matches = list(records[:2])
    if len(matches) > 1:
        return None
    if matches:
        record = matches[0]
        if kind and not record.kind:
            record.kind = kind
            record.save(update_fields=["kind"])
        return record
    return Donation.objects.create(owner=owner, donated_on=day, kind=kind)


@transaction.atomic
def save_metric_edit(owner, metric, form, record):
    lock_owner(owner.pk)
    value = form.cleaned_data[metric]
    day = form.cleaned_data.get("donated_on")
    if record:
        donation = get_object_or_404(Donation.objects.select_for_update(), owner=owner, pk=record.pk)
    elif day:
        donation = donation_for_reading(owner, day, form.cleaned_data["kind"])
        if donation is None:
            form.add_error("donated_on", "Several donations match this date. Choose the type or edit the reading in Donation history.")
            return False
    else:
        snapshot, _ = MetricSnapshot.objects.get_or_create(owner=owner, metric=metric)
        snapshot.manual_value = value if value != snapshot.value else None
        snapshot.save(update_fields=["manual_value"])
        return True

    if value is None or (metric not in donation.manual_values and value == getattr(donation, metric)):
        donation.manual_values.pop(metric, None)
    else:
        donation.manual_values[metric] = value
    fields = ["manual_values"]
    if record and day and not donation.source_key:
        donation.donated_on = day
        fields.append("donated_on")
    donation.save(update_fields=fields)
    if not record:
        MetricSnapshot.objects.filter(owner=owner, metric=metric).update(manual_value=None)
    return True


@login_required
def edit_metric(request, metric, donation_id=None):
    if metric not in METRICS:
        raise Http404
    owner = request.user
    record = get_object_or_404(Donation, owner=owner, pk=donation_id) if donation_id else None
    measurement = reading(record, metric) if record else latest_reading(owner, Donation.objects.filter(owner=owner), metric)
    form = MetricForm(request.POST or None, metric=metric, value=measurement["value"] if measurement else None, record=record)
    if request.method == "POST" and form.is_valid() and save_metric_edit(owner, metric, form, record):
        return redirect("dashboard")
    return render(request, "form.html", {
        "form": form, "title": f"Edit {METRICS[metric][0].lower()}",
        "description": "Clear the value to use the synced CBS measurement.", "back": "/",
    })


@login_required
def edit_eligibility(request, kind):
    if kind not in DonationType.values:
        raise Http404
    current = Eligibility.objects.filter(owner=request.user, kind=kind).first()
    initial = {"next_date": current.manual_date.isoformat()} if current and current.manual_date else {}
    form = NextDateForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            lock_owner(request.user.pk)
            Eligibility.objects.update_or_create(
                owner=request.user, kind=kind, defaults={"manual_date": form.cleaned_data["next_date"]},
            )
        return redirect("dashboard")
    return render(request, "form.html", {
        "form": form, "title": f"Edit {DonationType(kind).label.lower()} date",
        "description": "Clear the value to use the synced CBS date.", "back": "/",
    })


@login_required
def preferences(request):
    form = PreferencesForm(request.POST or None, initial={"timezone": donor_timezone(request.user)})
    if request.method == "POST" and form.is_valid():
        DonorSettings.objects.update_or_create(owner=request.user, defaults={"timezone": form.cleaned_data["timezone"]})
        return redirect("preferences")
    return render(request, "form.html", {"form": form, "title": "Preferences", "back": "/"})


@login_required
def import_dashboard(request):
    form = DashboardImportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = dashboard_data(form.cleaned_data["dashboard_text"])
        if not any(value is not None for value in (*data.metrics.values(), *data.eligibility.values())):
            form.add_error("dashboard_text", "No CBS measurements or dates were found. Include the card headings and values.")
        else:
            count = 0
            with transaction.atomic():
                lock_owner(request.user.pk)
                for metric, value in data.metrics.items():
                    if value is None:
                        continue
                    snapshot, _ = MetricSnapshot.objects.get_or_create(owner=request.user, metric=metric)
                    if snapshot.manual_value is None and snapshot.value is None:
                        if latest_reading(request.user, Donation.objects.filter(owner=request.user), metric) is None:
                            snapshot.manual_value = value
                            snapshot.save(update_fields=["manual_value"])
                            count += 1
                for kind, day in data.eligibility.items():
                    if day is None:
                        continue
                    entry, _ = Eligibility.objects.get_or_create(owner=request.user, kind=kind)
                    if entry.manual_date is None and entry.cbs_date is None:
                        entry.manual_date = day
                        entry.save(update_fields=["manual_date"])
                        count += 1
            if count:
                messages.success(request, f"Imported {count} missing dashboard values as manual entries.")
            else:
                messages.info(request, "These CBS fields already have values. Use the pencil buttons to edit them.")
            return redirect("dashboard")
    return render(request, "form.html", {
        "form": form, "title": "Import CBS dashboard text",
        "description": "Fills unavailable dashboard values. For dated history, use Add donation.",
        "back": "/",
    })


@login_required
def tokens(request):
    form = TokenForm(request.POST or None)
    secret = None
    if request.method == "POST" and form.is_valid():
        secret = f"cbs_{secrets.token_urlsafe(32)}"
        ApiToken.objects.create(owner=request.user, digest=token_digest(secret), **form.cleaned_data)
        form = TokenForm()
    return render(request, "tokens.html", {
        "form": form, "secret": secret, "tokens": ApiToken.objects.filter(owner=request.user).order_by("-created_at"),
    })


@login_required
@require_POST
def revoke(request, token_id):
    get_object_or_404(ApiToken, owner=request.user, pk=token_id).delete()
    return redirect("tokens")


@login_required
def access(request):
    if not request.user.is_staff:
        raise Http404
    code = None
    if request.method == "POST":
        code = secrets.token_urlsafe(24)
        Invite.objects.create(
            digest=token_digest(code), created_by=request.user, expires_at=timezone.now() + timedelta(days=3),
        )
    users = get_user_model().objects.order_by("username").values("id", "username", "is_staff", "is_active")
    return render(request, "access.html", {"code": code, "users": users})


@login_required
@require_POST
def toggle_user(request, user_id):
    if not request.user.is_staff:
        raise Http404
    with transaction.atomic():
        person = get_object_or_404(get_user_model().objects.select_for_update(), pk=user_id)
        if person.is_staff:
            raise Http404
        person.is_active = not person.is_active
        person.save(update_fields=["is_active"])
        if not person.is_active:
            disconnect(person)
            ApiToken.objects.filter(owner=person).delete()
    return redirect("access")


@login_required
@require_POST
def connect(request):
    if not settings.BROWSER_BRIDGE_URL or not settings.BROWSER_BRIDGE_KEY:
        messages.error(request, "The CBS browser worker is available with Docker Compose.")
        return redirect("dashboard")
    job, _ = enqueue(request.user, "connect", request.session.session_key)
    if job.kind != "connect" or job.browser_session != request.session.session_key:
        messages.info(request, "A CBS operation is already in progress.")
        return redirect("dashboard")
    return redirect("connect_page", job_id=job.pk)


@login_required
def connect_page(request, job_id):
    job = get_object_or_404(
        SyncJob, owner=request.user, pk=job_id, kind="connect", browser_session=request.session.session_key,
    )
    return render(request, "connect.html", {"job": job})


@login_required
def connect_status(request, job_id):
    job = get_object_or_404(
        SyncJob, owner=request.user, pk=job_id, kind="connect", browser_session=request.session.session_key,
    )
    return JsonResponse(sync_data(request.user, job))


@login_required
@require_POST
def cancel_connect(request, job_id):
    SyncJob.objects.filter(
        owner=request.user, pk=job_id, kind="connect", browser_session=request.session.session_key, status__in=ACTIVE,
    ).update(status="cancelled", browser_ready=False, completed_at=timezone.now())
    return redirect("dashboard")


@login_required
@require_POST
def sync_now(request):
    job, created = enqueue(request.user, "sync")
    if not job:
        messages.info(request, "Connect your CBS account before syncing.")
    else:
        messages.info(request, "CBS sync queued." if created else "A CBS operation is already in progress.")
    return redirect("dashboard")


@login_required
@require_POST
def disconnect_cbs(request):
    disconnect(request.user)
    messages.info(request, "CBS disconnected.")
    return redirect("dashboard")


@login_required
@require_POST
def pair_firefox(request):
    if not settings.FIREFOX_PAIRING_DIR or not request.user.is_staff:
        raise Http404
    output = StringIO()
    try:
        call_command("pair_firefox", request.user.get_username(), stdout=output)
        messages.success(request, output.getvalue().strip())
    except CommandError as error:
        messages.error(request, str(error))
    return redirect("dashboard")
