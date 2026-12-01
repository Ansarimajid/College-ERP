import json
import math
import mimetypes
import os
from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import FileSystemStorage
from django.http import (FileResponse, Http404, HttpResponse,
                         HttpResponseForbidden, JsonResponse)
from django.shortcuts import (HttpResponseRedirect, get_object_or_404,
                              redirect, render)
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .forms import *
from .models import *
from .timetable import build_weekly_timetable


@login_required
def student_subject_study_materials(request, subject_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    subject = get_object_or_404(
        Subject,
        pk=subject_id,
        course=student.course,
    )
    materials = StudyMaterial.objects.filter(subject=subject).select_related(
        "uploaded_by__admin"
    )
    context = {
        "subject": subject,
        "materials": materials,
        "page_title": "{} Study Materials".format(subject.name),
    }
    return render(request, "student_template/study_materials.html", context)


@login_required
def student_subject_assignments(request, subject_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    subject = get_object_or_404(
        Subject,
        pk=subject_id,
        course=student.course,
    )
    bound_form = None
    bound_assignment_id = None

    if request.method == "POST":
        assignment_id = request.POST.get("assignment_id")
        if not assignment_id:
            messages.error(request, "Select an assignment before submitting.")
        else:
            assignment = get_object_or_404(
                Assignment,
                pk=assignment_id,
                subject=subject,
            )
            submission = AssignmentSubmission.objects.filter(
                assignment=assignment,
                student=student,
            ).first()
            old_file_name = (
                submission.file.name
                if submission and submission.file
                else None
            )
            old_file_storage = submission.file.storage if submission else None
            bound_form = AssignmentSubmissionForm(
                request.POST,
                request.FILES,
                instance=submission,
            )
            bound_assignment_id = assignment.pk
            if bound_form.is_valid():
                submission = bound_form.save(commit=False)
                submission.assignment = assignment
                submission.student = student
                submission.save()
                if (
                    old_file_name
                    and old_file_name != submission.file.name
                    and old_file_storage
                ):
                    old_file_storage.delete(old_file_name)
                messages.success(request, "Assignment submitted.")
                return redirect(
                    reverse(
                        "student_subject_assignments",
                        args=[subject.pk],
                    )
                )

    assignments = Assignment.objects.filter(subject=subject)
    submissions = {
        submission.assignment_id: submission
        for submission in AssignmentSubmission.objects.filter(
            assignment__in=assignments,
            student=student,
        )
    }
    assignment_rows = []
    for assignment in assignments:
        submission = submissions.get(assignment.pk)
        assignment_rows.append(
            {
                "assignment": assignment,
                "submission": submission,
                "form": (
                    bound_form
                    if assignment.pk == bound_assignment_id
                    else AssignmentSubmissionForm(instance=submission)
                ),
            }
        )

    context = {
        "subject": subject,
        "assignment_rows": assignment_rows,
        "page_title": "{} Assignments".format(subject.name),
    }
    return render(
        request,
        "student_template/subject_assignments.html",
        context,
    )


@login_required
def student_study_material_file(request, material_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    material = get_object_or_404(
        StudyMaterial,
        pk=material_id,
        subject__course=student.course,
    )
    if not material.file.storage.exists(material.file.name):
        raise Http404("Study material file not found.")

    response = FileResponse(
        material.file.open("rb"),
        as_attachment=request.GET.get("download") == "1",
        filename=material.file.name.rsplit("/", 1)[-1],
        content_type="application/pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def student_assignment_submission_file(request, submission_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    submission = get_object_or_404(
        AssignmentSubmission,
        pk=submission_id,
        student=student,
        assignment__subject__course=student.course,
    )
    if not submission.file.storage.exists(submission.file.name):
        raise Http404("Assignment submission file not found.")

    response = FileResponse(
        submission.file.open("rb"),
        as_attachment=True,
        filename=submission.file.name.rsplit("/", 1)[-1],
        content_type="application/pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def student_assignment_file(request, assignment_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    assignment = get_object_or_404(
        Assignment,
        pk=assignment_id,
        subject__course=student.course,
    )
    if not assignment.file or not assignment.file.storage.exists(
        assignment.file.name
    ):
        raise Http404("Assignment PDF not found.")

    response = FileResponse(
        assignment.file.open("rb"),
        filename=os.path.basename(assignment.file.name),
        content_type="application/pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def student_timetable(request):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    subjects = Subject.objects.filter(course=student.course).select_related(
        "staff"
    ).order_by("pk")
    entries = list(
        CourseTimetableEntry.objects.filter(course=student.course)
    )
    is_published = bool(entries)
    subject_names = (
        {
            (entry.day, entry.period_index): entry.subject_name
            for entry in entries
        }
        if is_published
        else None
    )
    context = {
        "timetable": build_weekly_timetable(
            subjects,
            subject_names=subject_names,
        ),
        "course": student.course,
        "is_published": is_published,
        "page_title": "Timetable",
    }
    return render(request, "main_app/timetable.html", context)


@login_required
def student_events(request):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    events = list(
        CollegeEvent.objects.filter(is_published=True).order_by("start_at")
    )
    registrations = {
        registration.event_id: registration
        for registration in EventRegistration.objects.filter(
            student=student,
            event__in=events,
        )
    }
    for event in events:
        event.registration = registrations.get(event.pk)
        event.registration_status = (
            "Registered" if event.registration else "Not registered"
        )

    context = {
        "events": events,
        "page_title": "College Events",
    }
    return render(request, "student_template/student_events.html", context)


@login_required
@require_POST
def student_register_event(request, event_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    event = get_object_or_404(
        CollegeEvent,
        pk=event_id,
        is_published=True,
    )
    _, created = EventRegistration.objects.get_or_create(
        event=event,
        student=student,
    )
    if created:
        messages.success(request, "You are registered for this event.")
    else:
        messages.info(request, "You are already registered for this event.")
    return redirect(reverse("student_events"))


@login_required
def student_lost_and_found(request):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    lost_form = LostAndFoundReportForm(initial={"report_type": "lost"})
    found_form = LostAndFoundReportForm(initial={"report_type": "found"})

    if request.method == "POST":
        report_type = request.POST.get("report_type")
        if report_type == "lost":
            lost_form = LostAndFoundReportForm(request.POST, request.FILES)
            form = lost_form
        elif report_type == "found":
            found_form = LostAndFoundReportForm(request.POST, request.FILES)
            form = found_form
        else:
            form = None
            messages.error(request, "Choose whether the item was lost or found.")

        if form and form.is_valid():
            report = form.save(commit=False)
            report.posted_by = student
            report.save()
            messages.success(request, "Your lost and found report was posted.")
            return redirect(reverse("student_lost_and_found"))

    reports = LostAndFoundReport.objects.all()
    context = {
        "lost_form": lost_form,
        "found_form": found_form,
        "reports": reports,
        "current_student_id": student.pk,
        "page_title": "Lost & Found",
    }
    return render(request, "student_template/lost_and_found.html", context)


@login_required
@require_POST
def student_delete_lost_and_found_report(request, report_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    student = get_object_or_404(Student, admin=request.user)
    report = get_object_or_404(
        LostAndFoundReport,
        pk=report_id,
        posted_by=student,
    )
    image_name = report.image.name
    image_storage = report.image.storage
    report.delete()
    if image_name:
        image_storage.delete(image_name)

    messages.success(request, "Your lost and found report was deleted.")
    return redirect(reverse("student_lost_and_found"))


@login_required
def student_lost_and_found_image(request, report_id):
    if request.user.user_type != "3":
        return HttpResponseForbidden()

    get_object_or_404(Student, admin=request.user)
    report = get_object_or_404(LostAndFoundReport, pk=report_id)
    if not report.image.storage.exists(report.image.name):
        raise Http404("Lost and found image not found.")

    response = FileResponse(
        report.image.open("rb"),
        content_type=(
            mimetypes.guess_type(report.image.name)[0]
            or "application/octet-stream"
        ),
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


def student_home(request):
    student = get_object_or_404(Student, admin=request.user)
    total_subject = Subject.objects.filter(course=student.course).count()
    total_attendance = AttendanceReport.objects.filter(student=student).count()
    total_present = AttendanceReport.objects.filter(student=student, status=True).count()
    if total_attendance == 0:  # Don't divide. DivisionByZero
        percent_absent = percent_present = 0
    else:
        percent_present = math.floor((total_present/total_attendance) * 100)
        percent_absent = math.ceil(100 - percent_present)
    subject_name = []
    data_present = []
    data_absent = []
    subjects = Subject.objects.filter(course=student.course)
    for subject in subjects:
        attendance = Attendance.objects.filter(subject=subject)
        present_count = AttendanceReport.objects.filter(
            attendance__in=attendance, status=True, student=student).count()
        absent_count = AttendanceReport.objects.filter(
            attendance__in=attendance, status=False, student=student).count()
        subject_name.append(subject.name)
        data_present.append(present_count)
        data_absent.append(absent_count)
    context = {
        'total_attendance': total_attendance,
        'percent_present': percent_present,
        'percent_absent': percent_absent,
        'total_subject': total_subject,
        'subjects': subjects,
        'data_present': data_present,
        'data_absent': data_absent,
        'data_name': subject_name,
        'page_title': 'Student Homepage'

    }
    return render(request, 'student_template/erpnext_student_home.html', context)


@ csrf_exempt
def student_view_attendance(request):
    student = get_object_or_404(Student, admin=request.user)
    if request.method != 'POST':
        course = get_object_or_404(Course, id=student.course.id)
        context = {
            'subjects': Subject.objects.filter(course=course),
            'page_title': 'View Attendance'
        }
        return render(request, 'student_template/student_view_attendance.html', context)
    else:
        subject_id = request.POST.get('subject')
        start = request.POST.get('start_date')
        end = request.POST.get('end_date')
        try:
            subject = get_object_or_404(Subject, id=subject_id)
            start_date = datetime.strptime(start, "%Y-%m-%d")
            end_date = datetime.strptime(end, "%Y-%m-%d")
            attendance = Attendance.objects.filter(
                date__range=(start_date, end_date), subject=subject)
            attendance_reports = AttendanceReport.objects.filter(
                attendance__in=attendance, student=student)
            json_data = []
            for report in attendance_reports:
                data = {
                    "date":  str(report.attendance.date),
                    "status": report.status
                }
                json_data.append(data)
            return JsonResponse(json.dumps(json_data), safe=False)
        except Exception as e:
            return None


def student_apply_leave(request):
    form = LeaveReportStudentForm(request.POST or None)
    student = get_object_or_404(Student, admin_id=request.user.id)
    context = {
        'form': form,
        'leave_history': LeaveReportStudent.objects.filter(student=student),
        'page_title': 'Apply for leave'
    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                obj = form.save(commit=False)
                obj.student = student
                obj.save()
                messages.success(
                    request, "Application for leave has been submitted for review")
                return redirect(reverse('student_apply_leave'))
            except Exception:
                messages.error(request, "Could not submit")
        else:
            messages.error(request, "Form has errors!")
    return render(request, "student_template/student_apply_leave.html", context)


def student_feedback(request):
    form = FeedbackStudentForm(request.POST or None)
    student = get_object_or_404(Student, admin_id=request.user.id)
    context = {
        'form': form,
        'feedbacks': FeedbackStudent.objects.filter(student=student),
        'page_title': 'Student Feedback'

    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                obj = form.save(commit=False)
                obj.student = student
                obj.save()
                messages.success(
                    request, "Feedback submitted for review")
                return redirect(reverse('student_feedback'))
            except Exception:
                messages.error(request, "Could not Submit!")
        else:
            messages.error(request, "Form has errors!")
    return render(request, "student_template/student_feedback.html", context)


def student_view_profile(request):
    student = get_object_or_404(Student, admin=request.user)
    form = StudentEditForm(request.POST or None, request.FILES or None,
                           instance=student)
    context = {'form': form,
               'page_title': 'View/Edit Profile'
               }
    if request.method == 'POST':
        try:
            if form.is_valid():
                first_name = form.cleaned_data.get('first_name')
                last_name = form.cleaned_data.get('last_name')
                password = form.cleaned_data.get('password') or None
                address = form.cleaned_data.get('address')
                gender = form.cleaned_data.get('gender')
                passport = request.FILES.get('profile_pic') or None
                admin = student.admin
                if password != None:
                    admin.set_password(password)
                if passport != None:
                    fs = FileSystemStorage()
                    filename = fs.save(passport.name, passport)
                    passport_url = fs.url(filename)
                    admin.profile_pic = passport_url
                admin.first_name = first_name
                admin.last_name = last_name
                admin.address = address
                admin.gender = gender
                admin.save()
                student.save()
                messages.success(request, "Profile Updated!")
                return redirect(reverse('student_view_profile'))
            else:
                messages.error(request, "Invalid Data Provided")
        except Exception as e:
            messages.error(request, "Error Occured While Updating Profile " + str(e))

    return render(request, "student_template/student_view_profile.html", context)


@csrf_exempt
def student_fcmtoken(request):
    token = request.POST.get('token')
    student_user = get_object_or_404(CustomUser, id=request.user.id)
    try:
        student_user.fcm_token = token
        student_user.save()
        return HttpResponse("True")
    except Exception as e:
        return HttpResponse("False")


def student_view_notification(request):
    student = get_object_or_404(Student, admin=request.user)
    notifications = NotificationStudent.objects.filter(student=student)
    context = {
        'notifications': notifications,
        'page_title': "View Notifications"
    }
    return render(request, "student_template/student_view_notification.html", context)


def student_view_result(request):
    student = get_object_or_404(Student, admin=request.user)
    results = StudentResult.objects.filter(
        student=student
    ).select_related("subject")
    chart_data = [
        {
            "subject": result.subject.name,
            "total": result.test + result.exam,
        }
        for result in results
    ]
    context = {
        'results': results,
        'chart_data': chart_data,
        'page_title': "View Results"
    }
    return render(request, "student_template/student_view_result.html", context)


#library

def view_books(request):
    books = Book.objects.all()
    context = {
        'books': books,
        'page_title': "Library"
    }
    return render(request, "student_template/view_books.html", context)

