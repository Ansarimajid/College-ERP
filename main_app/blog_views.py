import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import StaffBlogPostForm, StudentBlogPostForm
from .models import BlogPost, Staff, Student


@login_required
def blog_feed(request):
    if request.user.user_type == "3":
        get_object_or_404(Student, admin=request.user)
        author_type = "student"
        form_class = StudentBlogPostForm
    elif request.user.user_type == "2":
        get_object_or_404(Staff, admin=request.user)
        author_type = "staff"
        form_class = StaffBlogPostForm
    else:
        return HttpResponseForbidden()

    form = form_class(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
    )
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.author_user = request.user
        post.author_type = author_type
        post.save()
        messages.success(request, "Your blog post was published.")
        return redirect(reverse("blog_feed"))

    context = {
        "form": form,
        "author_type": author_type,
        "posts": BlogPost.objects.select_related("author_user"),
        "page_title": "Blogs",
    }
    return render(request, "main_app/blog_feed.html", context)


@login_required
def blog_image(request, post_id):
    if request.user.user_type not in ("2", "3"):
        return HttpResponseForbidden()

    post = get_object_or_404(BlogPost, pk=post_id)
    if not post.image or not post.image.storage.exists(post.image.name):
        raise Http404("Blog image not found.")

    response = FileResponse(
        post.image.open("rb"),
        filename=os.path.basename(post.image.name),
        content_type=(
            mimetypes.guess_type(post.image.name)[0]
            or "application/octet-stream"
        ),
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
