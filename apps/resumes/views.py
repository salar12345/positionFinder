from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.ratelimit import rate_limit

from . import services
from .forms import ProfileForm, ResumeUploadForm, split_list
from .models import Resume

PENDING = (Resume.Status.UPLOADED, Resume.Status.PARSING)
STALE_AFTER = timedelta(minutes=2)  # a lost/crashed parse task shouldn't poll forever


def _resume(user):
    return Resume.objects.for_user(user).first()


def _is_stale(resume) -> bool:
    return (
        resume is not None
        and resume.status in PENDING
        and timezone.now() - resume.updated_at > STALE_AFTER
    )


@login_required
@require_http_methods(["GET", "POST"])
def profile_page(request):
    profile = services.get_profile(request.user)
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            services.save_profile(profile, **form.profile_fields())
            messages.success(request, "Profile saved.")
            return redirect("resumes:profile")
    else:
        form = ProfileForm(instance=profile)

    return render(
        request,
        "resumes/profile.html",
        {
            "form": form,
            "profile": profile,
            "resume": (resume := _resume(request.user)),
            "stale": _is_stale(resume),
            "upload_form": ResumeUploadForm(),
            "suggestions": services.suggest(profile),
        },
    )


@login_required
@require_GET
def suggestions(request):
    """HTMX: suggestions for the text currently in the form (not yet saved)."""
    profile = services.get_profile(request.user)
    result = services.suggest(
        profile,
        description=request.GET.get("description", profile.description),
        skills=split_list(request.GET.get("skills_text", ", ".join(profile.skills))),
        titles=split_list(request.GET.get("titles_text", ", ".join(profile.titles))),
    )
    return render(request, "resumes/_suggestions.html", {"suggestions": result})


@login_required
@require_POST
@rate_limit("upload", 20, 3600)
def resume_upload(request):
    form = ResumeUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Please choose a PDF or DOCX file to upload.")
        return redirect("resumes:profile")
    try:
        _, changed = services.upload_resume(request.user, form.cleaned_data["file"])
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("resumes:profile")
    if changed:
        messages.info(request, "CV uploaded. We're reading it now…")
    else:
        messages.info(request, "This is the same CV you already uploaded, so nothing changed.")
    return redirect("resumes:profile")


@login_required
@require_GET
def resume_status(request):
    """HTMX polling fragment. When parsing finishes, ask the browser to reload the page."""
    resume = _resume(request.user)
    finished = resume is None or resume.status not in PENDING or _is_stale(resume)
    if request.GET.get("polling") and finished:
        response = HttpResponse("")
        response["HX-Refresh"] = "true"
        return response
    return render(
        request, "resumes/_resume_status.html", {"resume": resume, "stale": _is_stale(resume)}
    )


@login_required
@require_POST
def resume_apply(request):
    try:
        services.apply_resume_to_profile(request.user)
    except Resume.DoesNotExist:
        messages.error(request, "Upload a CV first, and wait until it has been read.")
    else:
        messages.success(request, "Your profile was replaced with the data from your CV.")
    return redirect("resumes:profile")


@login_required
@require_GET
def resume_download(request):
    resume = _resume(request.user)
    if resume is None:
        raise Http404
    return FileResponse(
        resume.file.open("rb"),
        as_attachment=True,
        filename=resume.original_filename,
        content_type=resume.content_type,
    )


@login_required
@require_POST
def resume_delete(request):
    if services.delete_resume(request.user):
        messages.success(request, "Your CV was deleted. Your profile was kept.")
    return redirect("resumes:profile")
