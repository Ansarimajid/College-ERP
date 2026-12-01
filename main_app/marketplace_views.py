import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import MarketplaceListingForm
from .models import (
    MarketplaceListing,
    Staff,
    Student,
)


def _render_marketplace(request, listing_form=None):
    is_student = request.user.user_type == "3"
    current_student_id = None
    if is_student:
        student = get_object_or_404(Student, admin=request.user)
        current_student_id = student.pk
    else:
        get_object_or_404(Staff, admin=request.user)

    listings = MarketplaceListing.objects.select_related("seller__admin")

    context = {
        "listings": listings,
        "is_student": is_student,
        "current_student_id": current_student_id,
        "listing_form": listing_form or (
            MarketplaceListingForm() if is_student else None
        ),
        "page_title": "Student Marketplace",
    }
    return render(request, "main_app/marketplace.html", context)


@login_required
def marketplace_feed(request):
    if request.user.user_type not in ("2", "3"):
        return HttpResponseForbidden()
    return _render_marketplace(request)


@login_required
@require_POST
def marketplace_create_listing(request):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    form = MarketplaceListingForm(request.POST, request.FILES)
    if form.is_valid():
        listing = form.save(commit=False)
        listing.seller = student
        listing.save()
        messages.success(request, "Your product listing was published.")
        return redirect(reverse("marketplace_feed"))

    return _render_marketplace(request, listing_form=form)


@login_required
def marketplace_image(request, listing_id):
    if request.user.user_type == "3":
        get_object_or_404(Student, admin=request.user)
    elif request.user.user_type == "2":
        get_object_or_404(Staff, admin=request.user)
    else:
        return HttpResponseForbidden()

    listing = get_object_or_404(MarketplaceListing, pk=listing_id)
    if not listing.image.storage.exists(listing.image.name):
        raise Http404("Marketplace image not found.")

    response = FileResponse(
        listing.image.open("rb"),
        filename=os.path.basename(listing.image.name),
        content_type=(
            mimetypes.guess_type(listing.image.name)[0]
            or "application/octet-stream"
        ),
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def marketplace_delete_listing(request, listing_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    listing = get_object_or_404(
        MarketplaceListing,
        pk=listing_id,
        seller=student,
    )
    image_name = listing.image.name
    image_storage = listing.image.storage
    listing.delete()
    if image_name:
        image_storage.delete(image_name)

    messages.success(request, "Your product listing was deleted.")
    return redirect(reverse("marketplace_feed"))
