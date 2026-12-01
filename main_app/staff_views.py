import json
import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import FileSystemStorage
from django.db import transaction
from django.db.models import Count
from django.http import (FileResponse, Http404, HttpResponse,
                         HttpResponseForbidden, JsonResponse)
from django.shortcuts import (HttpResponseRedirect, get_object_or_404,redirect, render)
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .forms import *
from .models import *
from . import forms, models
from .timetable import (
    DAYS,
    PERIODS,
    build_weekly_timetable,
    timetable_field_name,
)
from datetime import date


@login_required
def staff_subject_study_materials(request, subject_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    staff = get_object_or_404(Staff, admin=request.user)
    subject = get_object_or_404(Subject, pk=subject_id, staff=staff)
    form = forms.StudyMaterialForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
    )

    if request.method == "POST" and form.is_valid():
        material = form.save(commit=False)
        material.subject = subject
        material.uploaded_by = staff
        material.save()
        messages.success(request, "Study material uploaded.")
        return redirect(
            reverse("staff_subject_study_materials", args=[subject.pk])
        )

    materials = StudyMaterial.objects.filter(subject=subject).select_related(
        "uploaded_by__admin"
    )
    context = {
        "form": form,
        "subject": subject,
        "materials": materials,
        "page_title": "{} Study Materials".format(subject.name),
    }
    return render(request, "staff_template/study_materials.html", context)


@login_required
def staff_subject_assignments(request, subject_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    staff = get_object_or_404(Staff, admin=request.user)
    subject = get_object_or_404(Subject, pk=subject_id, staff=staff)
    form = forms.AssignmentForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
    )
    if request.method == "POST" and form.is_valid():
        assignment = form.save(commit=False)
        assignment.subject = subject
        assignment.created_by = staff
        assignment.save()
        messages.success(request, "Assignment created.")
        return redirect(
            reverse("staff_subject_assignments", args=[subject.pk])
        )

    assignments = Assignment.objects.filter(subject=subject).annotate(
        submission_count=Count("submissions")
    ).prefetch_related("submissions__student__admin")
    context = {
        "subject": subject,
        "form": form,
        "assignments": assignments,
        "page_title": "{} Assignments".format(subject.name),
    }
    return render(
        request,
        "staff_template/subject_assignments.html",
        context,
    )


@login_required
def staff_assignment_submission_file(request, submission_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    staff = get_object_or_404(Staff, admin=request.user)
    submission = get_object_or_404(
        AssignmentSubmission,
        pk=submission_id,
        assignment__subject__staff=staff,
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
def staff_assignment_file(request, assignment_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    staff = get_object_or_404(Staff, admin=request.user)
    assignment = get_object_or_404(
        Assignment,
        pk=assignment_id,
        subject__staff=staff,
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
def staff_timetable(request):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    staff = get_object_or_404(Staff, admin=request.user)
    course_ids = set(
        Subject.objects.filter(staff=staff).values_list("course_id", flat=True)
    )
    if staff.course_id:
        course_ids.add(staff.course_id)
    courses = Course.objects.filter(pk__in=course_ids).order_by("name", "pk")
    raw_course_id = (
        request.POST.get("course_id")
        if request.method == "POST"
        else request.GET.get("course")
    )
    if request.method == "POST" and raw_course_id is None:
        raise Http404

    if raw_course_id:
        try:
            course_id = int(raw_course_id)
        except (TypeError, ValueError):
            raise Http404
        course = get_object_or_404(courses, pk=course_id)
    elif staff.course_id:
        course = courses.filter(pk=staff.course_id).first()
    else:
        course = courses.first()

    timetable = []
    form = None
    is_published = False
    if course:
        subjects = Subject.objects.filter(course=course).select_related(
            "staff"
        ).order_by("pk")
        entries = list(
            CourseTimetableEntry.objects.filter(course=course)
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
        if subject_names is None:
            initial_values = {}
        else:
            initial_values = {
                timetable_field_name(day, period_index): subject_name
                for (day, period_index), subject_name in subject_names.items()
            }

        if request.method == "POST":
            form = StaffTimetableForm(
                request.POST,
                initial_values=initial_values,
            )
            if form.is_valid():
                with transaction.atomic():
                    for day in DAYS:
                        for period_index, (_, period_type) in enumerate(PERIODS):
                            if period_type != "class":
                                continue
                            CourseTimetableEntry.objects.update_or_create(
                                course=course,
                                day=day,
                                period_index=period_index,
                                defaults={
                                    "subject_name": form.cleaned_data[
                                        timetable_field_name(day, period_index)
                                    ]
                                },
                            )
                messages.success(
                    request,
                    "Timetable published for {}.".format(course.name),
                )
                return redirect(
                    "{}?course={}".format(
                        reverse("staff_timetable"),
                        course.pk,
                    )
                )
        else:
            form = StaffTimetableForm(initial_values=initial_values)

        timetable = build_weekly_timetable(
            subjects,
            subject_names=subject_names,
        )
        for day in timetable:
            for period in day["periods"]:
                if period["type"] == "class":
                    period["form_field"] = form[
                        timetable_field_name(day["day"], period["index"])
                    ]

    context = {
        "timetable": timetable,
        "course": course,
        "courses": courses,
        "form": form,
        "can_edit": True,
        "is_published": is_published,
        "page_title": "Timetable",
    }
    return render(request, "main_app/timetable.html", context)


@login_required
def staff_manage_events(request):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    form = CollegeEventForm(
        request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event saved.")
        return redirect(reverse("staff_manage_events"))

    events = CollegeEvent.objects.annotate(
        participant_count=Count("registrations")
    )
    context = {
        "form": form,
        "events": events,
        "page_title": "Manage College Events",
    }
    return render(request, "staff_template/staff_manage_events.html", context)


@login_required
def staff_edit_event(request, event_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    event = get_object_or_404(CollegeEvent, pk=event_id)
    form = CollegeEventForm(
        request.POST if request.method == "POST" else None,
        instance=event,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event updated.")
        return redirect(reverse("staff_manage_events"))

    context = {
        "form": form,
        "event": event,
        "page_title": "Edit Event",
    }
    return render(request, "staff_template/staff_edit_event.html", context)


@login_required
@require_POST
def staff_delete_event(request, event_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    event = get_object_or_404(CollegeEvent, pk=event_id)
    event.delete()
    messages.success(request, "Event deleted.")
    return redirect(reverse("staff_manage_events"))


@login_required
def staff_event_participants(request, event_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    event = get_object_or_404(CollegeEvent, pk=event_id)
    registrations = EventRegistration.objects.filter(event=event).select_related(
        "student__admin"
    )
    context = {
        "event": event,
        "registrations": registrations,
        "page_title": "Event Participants",
    }
    return render(request, "hod_template/event_participants.html", context)


@login_required
def staff_lost_and_found_reports(request):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    reports = LostAndFoundReport.objects.select_related("posted_by__admin")
    context = {
        "reports": reports,
        "page_title": "Lost & Found Reports",
    }
    return render(
        request,
        "staff_template/lost_and_found_reports.html",
        context,
    )


@login_required
def staff_lost_and_found_image(request, report_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    get_object_or_404(Staff, admin=request.user)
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


@login_required
@require_POST
def staff_delete_lost_and_found_report(request, report_id):
    if request.user.user_type != "2":
        return HttpResponseForbidden()

    get_object_or_404(Staff, admin=request.user)
    report = get_object_or_404(LostAndFoundReport, pk=report_id)
    image_name = report.image.name
    image_storage = report.image.storage
    report.delete()
    if image_name:
        image_storage.delete(image_name)

    messages.success(request, "Lost and found report deleted.")
    return redirect(reverse("staff_lost_and_found_reports"))


def staff_home(request):
    staff = get_object_or_404(Staff, admin=request.user)
    total_students = Student.objects.filter(course=staff.course).count()
    total_leave = LeaveReportStaff.objects.filter(staff=staff).count()
    subjects = Subject.objects.filter(staff=staff)
    total_subject = subjects.count()
    attendance_list = Attendance.objects.filter(subject__in=subjects)
    total_attendance = attendance_list.count()
    attendance_list = []
    subject_list = []
    for subject in subjects:
        attendance_count = Attendance.objects.filter(subject=subject).count()
        subject_list.append(subject.name)
        attendance_list.append(attendance_count)
    context = {
        'page_title': 'Staff Panel - ' + str(staff.admin.first_name) + ' ' + str(staff.admin.last_name[0]) + '' + ' (' + str(staff.course) + ')',
        'total_students': total_students,
        'total_attendance': total_attendance,
        'total_leave': total_leave,
        'total_subject': total_subject,
        'subject_list': subject_list,
        'attendance_list': attendance_list
    }
    return render(request, "staff_template/erpnext_staff_home.html", context)


def staff_take_attendance(request):
    staff = get_object_or_404(Staff, admin=request.user)
    subjects = Subject.objects.filter(staff_id=staff)
    sessions = Session.objects.all()
    context = {
        'subjects': subjects,
        'sessions': sessions,
        'page_title': 'Take Attendance'
    }

    return render(request, 'staff_template/staff_take_attendance.html', context)


@csrf_exempt
def get_students(request):
    subject_id = request.POST.get('subject')
    session_id = request.POST.get('session')
    try:
        subject = get_object_or_404(Subject, id=subject_id)
        session = get_object_or_404(Session, id=session_id)
        students = Student.objects.filter(
            course_id=subject.course.id, session=session)
        student_data = []
        for student in students:
            data = {
                    "id": student.id,
                    "name": student.admin.last_name + " " + student.admin.first_name
                    }
            student_data.append(data)
        return JsonResponse(json.dumps(student_data), content_type='application/json', safe=False)
    except Exception as e:
        return e


@csrf_exempt
def save_attendance(request):
    student_data = request.POST.get('student_ids')
    date = request.POST.get('date')
    subject_id = request.POST.get('subject')
    session_id = request.POST.get('session')
    students = json.loads(student_data)
    try:
        session = get_object_or_404(Session, id=session_id)
        subject = get_object_or_404(Subject, id=subject_id)
        attendance = Attendance(session=session, subject=subject, date=date)
        attendance.save()

        for student_dict in students:
            student = get_object_or_404(Student, id=student_dict.get('id'))
            attendance_report = AttendanceReport(student=student, attendance=attendance, status=student_dict.get('status'))
            attendance_report.save()
    except Exception as e:
        return None

    return HttpResponse("OK")


def staff_update_attendance(request):
    staff = get_object_or_404(Staff, admin=request.user)
    subjects = Subject.objects.filter(staff_id=staff)
    sessions = Session.objects.all()
    context = {
        'subjects': subjects,
        'sessions': sessions,
        'page_title': 'Update Attendance'
    }

    return render(request, 'staff_template/staff_update_attendance.html', context)


@csrf_exempt
def get_student_attendance(request):
    attendance_date_id = request.POST.get('attendance_date_id')
    try:
        date = get_object_or_404(Attendance, id=attendance_date_id)
        attendance_data = AttendanceReport.objects.filter(attendance=date)
        student_data = []
        for attendance in attendance_data:
            data = {"id": attendance.student.admin.id,
                    "name": attendance.student.admin.last_name + " " + attendance.student.admin.first_name,
                    "status": attendance.status}
            student_data.append(data)
        return JsonResponse(json.dumps(student_data), content_type='application/json', safe=False)
    except Exception as e:
        return e


@csrf_exempt
def update_attendance(request):
    student_data = request.POST.get('student_ids')
    date = request.POST.get('date')
    students = json.loads(student_data)
    try:
        attendance = get_object_or_404(Attendance, id=date)

        for student_dict in students:
            student = get_object_or_404(
                Student, admin_id=student_dict.get('id'))
            attendance_report = get_object_or_404(AttendanceReport, student=student, attendance=attendance)
            attendance_report.status = student_dict.get('status')
            attendance_report.save()
    except Exception as e:
        return None

    return HttpResponse("OK")


def staff_apply_leave(request):
    form = LeaveReportStaffForm(request.POST or None)
    staff = get_object_or_404(Staff, admin_id=request.user.id)
    context = {
        'form': form,
        'leave_history': LeaveReportStaff.objects.filter(staff=staff),
        'page_title': 'Apply for Leave'
    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                obj = form.save(commit=False)
                obj.staff = staff
                obj.save()
                messages.success(
                    request, "Application for leave has been submitted for review")
                return redirect(reverse('staff_apply_leave'))
            except Exception:
                messages.error(request, "Could not apply!")
        else:
            messages.error(request, "Form has errors!")
    return render(request, "staff_template/staff_apply_leave.html", context)


def staff_feedback(request):
    form = FeedbackStaffForm(request.POST or None)
    staff = get_object_or_404(Staff, admin_id=request.user.id)
    context = {
        'form': form,
        'feedbacks': FeedbackStaff.objects.filter(staff=staff),
        'page_title': 'Add Feedback'
    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                obj = form.save(commit=False)
                obj.staff = staff
                obj.save()
                messages.success(request, "Feedback submitted for review")
                return redirect(reverse('staff_feedback'))
            except Exception:
                messages.error(request, "Could not Submit!")
        else:
            messages.error(request, "Form has errors!")
    return render(request, "staff_template/staff_feedback.html", context)


def staff_view_profile(request):
    staff = get_object_or_404(Staff, admin=request.user)
    form = StaffEditForm(request.POST or None, request.FILES or None,instance=staff)
    context = {'form': form, 'page_title': 'View/Update Profile'}
    if request.method == 'POST':
        try:
            if form.is_valid():
                first_name = form.cleaned_data.get('first_name')
                last_name = form.cleaned_data.get('last_name')
                password = form.cleaned_data.get('password') or None
                address = form.cleaned_data.get('address')
                gender = form.cleaned_data.get('gender')
                passport = request.FILES.get('profile_pic') or None
                admin = staff.admin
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
                staff.save()
                messages.success(request, "Profile Updated!")
                return redirect(reverse('staff_view_profile'))
            else:
                messages.error(request, "Invalid Data Provided")
                return render(request, "staff_template/staff_view_profile.html", context)
        except Exception as e:
            messages.error(
                request, "Error Occured While Updating Profile " + str(e))
            return render(request, "staff_template/staff_view_profile.html", context)

    return render(request, "staff_template/staff_view_profile.html", context)


@csrf_exempt
def staff_fcmtoken(request):
    token = request.POST.get('token')
    try:
        staff_user = get_object_or_404(CustomUser, id=request.user.id)
        staff_user.fcm_token = token
        staff_user.save()
        return HttpResponse("True")
    except Exception as e:
        return HttpResponse("False")


def staff_view_notification(request):
    staff = get_object_or_404(Staff, admin=request.user)
    notifications = NotificationStaff.objects.filter(staff=staff)
    context = {
        'notifications': notifications,
        'page_title': "View Notifications"
    }
    return render(request, "staff_template/staff_view_notification.html", context)


def staff_add_result(request):
    staff = get_object_or_404(Staff, admin=request.user)
    subjects = Subject.objects.filter(staff=staff)
    sessions = Session.objects.all()
    context = {
        'page_title': 'Result Upload',
        'subjects': subjects,
        'sessions': sessions
    }
    if request.method == 'POST':
        try:
            student_id = request.POST.get('student_list')
            subject_id = request.POST.get('subject')
            test = request.POST.get('test')
            exam = request.POST.get('exam')
            student = get_object_or_404(Student, id=student_id)
            subject = get_object_or_404(Subject, id=subject_id)
            try:
                data = StudentResult.objects.get(
                    student=student, subject=subject)
                data.exam = exam
                data.test = test
                data.save()
                messages.success(request, "Scores Updated")
            except:
                result = StudentResult(student=student, subject=subject, test=test, exam=exam)
                result.save()
                messages.success(request, "Scores Saved")
        except Exception as e:
            messages.warning(request, "Error Occured While Processing Form")
    return render(request, "staff_template/staff_add_result.html", context)


@csrf_exempt
def fetch_student_result(request):
    try:
        subject_id = request.POST.get('subject')
        student_id = request.POST.get('student')
        student = get_object_or_404(Student, id=student_id)
        subject = get_object_or_404(Subject, id=subject_id)
        result = StudentResult.objects.get(student=student, subject=subject)
        result_data = {
            'exam': result.exam,
            'test': result.test
        }
        return HttpResponse(json.dumps(result_data))
    except Exception as e:
        return HttpResponse('False')

#library
def add_book(request):
    if request.method == "POST":
        name = request.POST['name']
        author = request.POST['author']
        isbn = request.POST['isbn']
        category = request.POST['category']


        books = Book.objects.create(name=name, author=author, isbn=isbn, category=category )
        books.save()
        alert = True
        return render(request, "staff_template/add_book.html", {'alert':alert})
    context = {
        'page_title': "Add Book"
    }
    return render(request, "staff_template/add_book.html",context)

#issue book


def issue_book(request):
    form = forms.IssueBookForm()
    if request.method == "POST":
        form = forms.IssueBookForm(request.POST)
        if form.is_valid():
            obj = models.IssuedBook()
            obj.student_id = request.POST['name2']
            obj.isbn = request.POST['isbn2']
            obj.save()
            alert = True
            return render(request, "staff_template/issue_book.html", {'obj':obj, 'alert':alert})
    return render(request, "staff_template/issue_book.html", {'form':form})

def view_issued_book(request):
    issuedBooks = IssuedBook.objects.all()
    details = []
    for i in issuedBooks:
        days = (date.today()-i.issued_date)
        d=days.days
        fine=0
        if d>14:
            day=d-14
            fine=day*5
        books = list(models.Book.objects.filter(isbn=i.isbn))
        # students = list(models.Student.objects.filter(admin=i.admin))
        i=0
        for l in books:
            t=(books[i].name,books[i].isbn,issuedBooks[0].issued_date,issuedBooks[0].expiry_date,fine)
            i=i+1
            details.append(t)
    return render(request, "staff_template/view_issued_book.html", {'issuedBooks':issuedBooks, 'details':details})