from io import BytesIO
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import (
    Assignment,
    AssignmentSubmission,
    BlogPost,
    CollegeEvent,
    Course,
    CourseTimetableEntry,
    EventRegistration,
    LostAndFoundReport,
    MarketplaceListing,
    Staff,
    StudyMaterial,
    StudentResult,
    Subject,
)
from .forms import LostAndFoundReportForm
from .timetable import build_weekly_timetable


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class StudentResultChartTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="BCA")
        self.student_user = self.create_user("result-student@example.com", 3)
        self.student = self.student_user.student
        self.student.course = self.course
        self.student.save()
        staff_user = self.create_user("result-staff@example.com", 2)
        staff = Staff.objects.get(admin=staff_user)
        staff.course = self.course
        staff.save()
        self.subject = Subject.objects.create(
            name="Mathematics",
            staff=staff,
            course=self.course,
        )

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def test_student_result_page_contains_chart_data_for_each_subject(self):
        StudentResult.objects.create(
            student=self.student,
            subject=self.subject,
            test=30,
            exam=50,
        )
        self.client.force_login(self.student_user)

        response = self.client.get(reverse("student_view_result"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["chart_data"],
            [{"subject": "Mathematics", "total": 80}],
        )
        self.assertContains(response, "Progress Chart")
        self.assertContains(response, 'id="result-progress-chart"')

    def test_student_result_page_shows_empty_chart_state_without_results(self):
        self.client.force_login(self.student_user)

        response = self.client.get(reverse("student_view_result"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["chart_data"], [])
        self.assertContains(response, "No results are available to chart yet.")
        self.assertNotContains(response, 'id="result-progress-chart"')


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class StudyMaterialFeatureTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="Course A")
        self.staff_user = self.create_user("staff@example.com", "2")
        self.staff = Staff.objects.get(admin=self.staff_user)
        self.staff.course = self.course
        self.staff.save()
        self.subject = Subject.objects.create(
            name="Mathematics",
            staff=self.staff,
            course=self.course,
        )

        self.other_course = Course.objects.create(name="Course B")
        self.other_staff_user = self.create_user("other-staff@example.com", "2")
        self.other_staff = Staff.objects.get(admin=self.other_staff_user)
        self.other_staff.course = self.other_course
        self.other_staff.save()
        self.other_subject = Subject.objects.create(
            name="Physics",
            staff=self.other_staff,
            course=self.other_course,
        )

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=int(user_type),
            gender="M",
            profile_pic="",
            address="",
        )

    def test_staff_uploads_pdf_only_for_assigned_subject(self):
        self.client.force_login(self.staff_user)
        upload = SimpleUploadedFile(
            "notes.pdf",
            b"%PDF-1.4\n%%EOF",
            content_type="application/pdf",
        )
        storage = StudyMaterial._meta.get_field("file").storage

        with patch.object(storage, "save", return_value="study_materials/notes.pdf"):
            response = self.client.post(
                reverse(
                    "staff_subject_study_materials",
                    args=[self.subject.pk],
                ),
                {
                    "title": "Lecture Notes",
                    "file": upload,
                },
            )

        self.assertEqual(response.status_code, 302)
        material = StudyMaterial.objects.get()
        self.assertEqual(material.subject, self.subject)
        self.assertEqual(material.uploaded_by, self.staff)

    def test_staff_cannot_upload_for_another_staff_subject(self):
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse(
                "staff_subject_study_materials",
                args=[self.other_subject.pk],
            ),
            {
                "title": "Unauthorized Notes",
                "file": SimpleUploadedFile(
                    "notes.pdf",
                    b"%PDF-1.4\n%%EOF",
                    content_type="application/pdf",
                ),
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(StudyMaterial.objects.exists())

    def test_upload_rejects_non_pdf_and_oversized_files(self):
        self.client.force_login(self.staff_user)
        url = reverse(
            "staff_subject_study_materials",
            args=[self.subject.pk],
        )

        invalid_pdf = self.client.post(
            url,
            {
                "title": "Invalid PDF",
                "file": SimpleUploadedFile(
                    "notes.pdf",
                    b"not a PDF",
                    content_type="application/pdf",
                ),
            },
        )
        self.assertContains(invalid_pdf, "The uploaded file is not a valid PDF.")

        oversized_pdf = self.client.post(
            url,
            {
                "title": "Large PDF",
                "file": SimpleUploadedFile(
                    "large.pdf",
                    b"%PDF-" + b"x" * (10 * 1024 * 1024),
                    content_type="application/pdf",
                ),
            },
        )
        self.assertContains(oversized_pdf, "PDF files must be 10 MB or smaller.")
        self.assertFalse(StudyMaterial.objects.exists())

    def test_student_file_access_is_limited_to_their_course(self):
        student_user = self.create_user("student@example.com", "3")
        student_user.student.course = self.course
        student_user.student.save()
        material = StudyMaterial.objects.create(
            title="Course Notes",
            subject=self.subject,
            uploaded_by=self.staff,
            file="study_materials/course-notes.pdf",
        )
        self.client.force_login(student_user)
        storage = material.file.storage

        with patch.object(storage, "exists", return_value=True), patch.object(
            storage,
            "open",
            side_effect=lambda name, mode: BytesIO(b"%PDF-1.4\n%%EOF"),
        ):
            allowed = self.client.get(
                reverse("student_study_material_file", args=[material.pk])
            )
            download = self.client.get(
                reverse("student_study_material_file", args=[material.pk]),
                {"download": "1"},
            )

        self.assertEqual(allowed.status_code, 200)
        self.assertIn("inline", allowed["Content-Disposition"])
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])

        material.subject = self.other_subject
        material.save()
        forbidden = self.client.get(
            reverse("student_study_material_file", args=[material.pk])
        )
        self.assertEqual(forbidden.status_code, 404)

    def test_student_materials_are_scoped_to_selected_subject(self):
        student_user = self.create_user("materials-student@example.com", "3")
        student_user.student.course = self.course
        student_user.student.save()
        other_subject = Subject.objects.create(
            name="Database Systems",
            staff=self.staff,
            course=self.course,
        )
        StudyMaterial.objects.create(
            title="Operating Systems Notes",
            subject=self.subject,
            uploaded_by=self.staff,
            file="study_materials/os.pdf",
        )
        StudyMaterial.objects.create(
            title="DBMS Notes",
            subject=other_subject,
            uploaded_by=self.staff,
            file="study_materials/dbms.pdf",
        )
        self.client.force_login(student_user)

        response = self.client.get(
            reverse(
                "student_subject_study_materials",
                args=[self.subject.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Operating Systems Notes")
        self.assertNotContains(response, "DBMS Notes")
        self.assertContains(response, "Database Systems")

    def test_timetable_rotates_only_course_subjects_through_weekdays(self):
        second_subject = Subject.objects.create(
            name="Algebra",
            staff=self.staff,
            course=self.course,
        )
        subjects = Subject.objects.filter(course=self.course).order_by("pk")
        timetable = build_weekly_timetable(subjects)

        self.assertEqual(
            [day["day"] for day in timetable],
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        )
        self.assertEqual(len(timetable[0]["periods"]), 5)

        class_subjects = [
            period
            for day in timetable
            for period in day["periods"]
            if period["type"] == "class"
        ]
        self.assertEqual(len(class_subjects), 20)
        self.assertEqual(timetable[0]["periods"][2]["type"], "lunch")
        self.assertEqual(timetable[0]["periods"][3]["type"], "class")

    def test_staff_and_student_timetable_views_use_their_course_subjects(self):
        Subject.objects.create(
            name="Chemistry",
            staff=self.other_staff,
            course=self.course,
        )
        self.client.force_login(self.staff_user)
        staff_response = self.client.get(reverse("staff_timetable"))
        self.assertEqual(staff_response.status_code, 200)
        self.assertNotContains(staff_response, "Physics")

        student_user = self.create_user("student@example.com", "3")
        student_user.student.course = self.course
        student_user.student.save()
        self.client.force_login(student_user)
        student_response = self.client.get(reverse("student_timetable"))
        self.assertEqual(student_response.status_code, 200)
        self.assertContains(student_response, "Unscheduled")
        self.assertContains(student_response, "This timetable has not been published")
        self.assertNotContains(student_response, "Physics")

    def test_staff_can_publish_typed_subject_names_for_assigned_course(self):
        Subject.objects.create(
            name="Physics",
            staff=self.staff,
            course=self.other_course,
        )
        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse("staff_timetable"),
            {
                "course_id": self.other_course.pk,
                "slot_monday_0": "Quantum Mechanics",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "{}?course={}".format(
                reverse("staff_timetable"),
                self.other_course.pk,
            ),
        )
        self.assertEqual(
            CourseTimetableEntry.objects.filter(course=self.other_course).count(),
            20,
        )
        monday_first_period = CourseTimetableEntry.objects.get(
            course=self.other_course,
            day="Monday",
            period_index=0,
        )
        self.assertEqual(monday_first_period.subject_name, "Quantum Mechanics")

        student_user = self.create_user("other-course-student@example.com", "3")
        student_user.student.course = self.other_course
        student_user.student.save()
        self.client.force_login(student_user)
        student_response = self.client.get(reverse("student_timetable"))

        self.assertEqual(student_response.status_code, 200)
        self.assertContains(student_response, "Quantum Mechanics")
        student_subject_names = [
            period["subject_name"]
            for day in student_response.context["timetable"]
            for period in day["periods"]
            if period["type"] == "class"
        ]
        self.assertNotIn("Physics", student_subject_names)
        self.assertContains(student_response, "11:00 AM - 1:00 PM")
        self.assertContains(student_response, "Lunch")
        self.assertNotContains(student_response, "Publish Timetable")

    def test_staff_cannot_edit_course_without_assignment(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("staff_timetable"),
            {"course": self.other_course.pk},
        )

        self.assertEqual(response.status_code, 404)

    def test_non_staff_role_cannot_upload(self):
        admin_user = self.create_user("admin@example.com", "1")
        self.client.force_login(admin_user)

        response = self.client.get(
            reverse("staff_subject_study_materials", args=[self.subject.pk])
        )

        self.assertEqual(response.status_code, 403)


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class AssignmentSubmissionTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="Course A")
        self.other_course = Course.objects.create(name="Course B")
        self.staff_user = self.create_user("assignment-staff@example.com", 2)
        self.staff = Staff.objects.get(admin=self.staff_user)
        self.other_staff_user = self.create_user("other-assignment-staff@example.com", 2)
        self.other_staff = Staff.objects.get(admin=self.other_staff_user)
        self.subject = Subject.objects.create(
            name="Operating Systems",
            staff=self.staff,
            course=self.course,
        )
        self.other_subject = Subject.objects.create(
            name="Database Systems",
            staff=self.other_staff,
            course=self.other_course,
        )
        self.student_user = self.create_user("assignment-student@example.com", 3)
        self.student_user.first_name = "Alex"
        self.student_user.last_name = "Student"
        self.student_user.save()
        self.student = self.student_user.student
        self.student.course = self.course
        self.student.save()
        self.other_student_user = self.create_user("other-student@example.com", 3)
        self.other_student = self.other_student_user.student
        self.other_student.course = self.other_course
        self.other_student.save()

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def pdf_upload(self, name, content=b"%PDF-1.4\n%%EOF"):
        return SimpleUploadedFile(
            name,
            content,
            content_type="application/pdf",
        )

    def create_assignment(self):
        return Assignment.objects.create(
            subject=self.subject,
            title="Process Scheduling",
            description="Explain the scheduling algorithms.",
            created_by=self.staff,
        )

    def test_staff_creates_assignment_and_sees_submission_count_and_details(self):
        self.client.force_login(self.staff_user)
        assignment_storage = Assignment._meta.get_field("file").storage
        with patch.object(
            assignment_storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            response = self.client.post(
                reverse(
                    "staff_subject_assignments",
                    args=[self.subject.pk],
                ),
                {
                    "title": "Process Scheduling",
                    "description": "Explain the scheduling algorithms.",
                    "due_at": "2026-12-10T23:59",
                    "file": self.pdf_upload("scheduling-assignment.pdf"),
                },
            )
        self.assertEqual(response.status_code, 302)
        assignment = Assignment.objects.get(title="Process Scheduling")
        self.assertEqual(assignment.due_at.strftime("%Y-%m-%d"), "2026-12-10")
        self.assertEqual(
            assignment.file.name.replace("\\", "/"),
            "assignments/scheduling-assignment.pdf",
        )
        assignment_storage = assignment.file.storage

        self.client.force_login(self.student_user)
        storage = AssignmentSubmission._meta.get_field("file").storage
        with patch.object(
            storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            submission_response = self.client.post(
                reverse(
                    "student_subject_assignments",
                    args=[self.subject.pk],
                ),
                {
                    "assignment_id": assignment.pk,
                    "file": self.pdf_upload("scheduling.pdf"),
                },
            )
        self.assertEqual(submission_response.status_code, 302)

        self.client.force_login(self.staff_user)
        staff_page = self.client.get(
            reverse(
                "staff_subject_assignments",
                args=[self.subject.pk],
            )
        )
        self.assertEqual(staff_page.status_code, 200)
        self.assertContains(staff_page, "1 submission")
        self.assertContains(staff_page, "Alex Student")
        self.assertContains(staff_page, "Dec 10, 2026")
        self.assertContains(staff_page, "View assignment PDF")
        self.assertEqual(
            staff_page.context["assignments"][0].submission_count,
            1,
        )

        self.client.force_login(self.student_user)
        student_page = self.client.get(
            reverse(
                "student_subject_assignments",
                args=[self.subject.pk],
            )
        )
        self.assertContains(student_page, "Dec 10, 2026")
        self.assertContains(student_page, "View assignment PDF")
        with patch.object(
            assignment_storage,
            "exists",
            return_value=True,
        ), patch.object(
            assignment_storage,
            "open",
            return_value=BytesIO(b"%PDF-1.4\n%%EOF"),
        ):
            assignment_pdf = self.client.get(
                reverse("student_assignment_file", args=[assignment.pk])
            )
        self.assertEqual(assignment_pdf.status_code, 200)
        self.assertEqual(assignment_pdf["Content-Type"], "application/pdf")
        self.assertEqual(
            b"".join(assignment_pdf.streaming_content),
            b"%PDF-1.4\n%%EOF",
        )

    def test_student_resubmission_replaces_latest_file_and_timestamp(self):
        assignment = self.create_assignment()
        self.client.force_login(self.student_user)
        storage = AssignmentSubmission._meta.get_field("file").storage
        with patch.object(
            storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            first_response = self.client.post(
                reverse(
                    "student_subject_assignments",
                    args=[self.subject.pk],
                ),
                {
                    "assignment_id": assignment.pk,
                    "file": self.pdf_upload("first.pdf"),
                },
            )
        self.assertEqual(first_response.status_code, 302)
        submission = AssignmentSubmission.objects.get(
            assignment=assignment,
            student=self.student,
        )
        first_file_name = submission.file.name
        AssignmentSubmission.objects.filter(pk=submission.pk).update(
            submitted_at=submission.submitted_at.replace(year=2020)
        )
        submission.refresh_from_db()
        old_submitted_at = submission.submitted_at

        with patch.object(
            storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ), patch.object(storage, "delete") as delete_old_file:
            second_response = self.client.post(
                reverse(
                    "student_subject_assignments",
                    args=[self.subject.pk],
                ),
                {
                    "assignment_id": assignment.pk,
                    "file": self.pdf_upload("revised.pdf"),
                },
            )

        self.assertEqual(second_response.status_code, 302)
        submission.refresh_from_db()
        self.assertNotEqual(submission.file.name, first_file_name)
        self.assertGreater(submission.submitted_at, old_submitted_at)
        delete_old_file.assert_called_once_with(first_file_name)
        self.assertEqual(AssignmentSubmission.objects.count(), 1)

    def test_staff_and_students_are_limited_to_their_subjects(self):
        assignment = self.create_assignment()
        self.client.force_login(self.other_staff_user)
        staff_response = self.client.get(
            reverse(
                "staff_subject_assignments",
                args=[self.subject.pk],
            )
        )
        self.assertEqual(staff_response.status_code, 404)

        self.client.force_login(self.other_student_user)
        student_response = self.client.get(
            reverse(
                "student_subject_assignments",
                args=[self.subject.pk],
            )
        )
        self.assertEqual(student_response.status_code, 404)
        self.assertTrue(Assignment.objects.filter(pk=assignment.pk).exists())

    def test_submission_rejects_non_pdf_files(self):
        assignment = self.create_assignment()
        self.client.force_login(self.student_user)

        response = self.client.post(
            reverse(
                "student_subject_assignments",
                args=[self.subject.pk],
            ),
            {
                "assignment_id": assignment.pk,
                "file": self.pdf_upload("answer.docx", b"not a pdf"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Only PDF files are allowed.")
        self.assertFalse(AssignmentSubmission.objects.exists())


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class BlogFeatureTests(TestCase):
    def setUp(self):
        self.student_user = self.create_user("blog-student@example.com", 3)
        self.staff_user = self.create_user("blog-staff@example.com", 2)

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def image_upload(self):
        image_bytes = BytesIO()
        Image.new("RGB", (1, 1), color="blue").save(image_bytes, format="PNG")
        return SimpleUploadedFile(
            "blog-image.png",
            image_bytes.getvalue(),
            content_type="image/png",
        )

    def test_student_blog_details_and_image_are_visible_to_staff(self):
        image_storage = BlogPost._meta.get_field("image").storage
        self.client.force_login(self.student_user)
        with patch.object(
            image_storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            response = self.client.post(
                reverse("blog_feed"),
                {
                    "title": "Campus life",
                    "message": "A story from campus.",
                    "author_name": "Student One",
                    "student_prn": "PRN-1024",
                    "branch": "BCA",
                    "image": self.image_upload(),
                },
            )
        self.assertEqual(response.status_code, 302)
        post = BlogPost.objects.get()
        self.assertEqual(post.author_type, "student")
        self.assertEqual(post.author_user, self.student_user)
        self.assertEqual(post.student_prn, "PRN-1024")
        self.assertEqual(post.branch, "BCA")

        self.client.force_login(self.staff_user)
        feed = self.client.get(reverse("blog_feed"))
        self.assertContains(feed, "Campus life")
        self.assertContains(feed, "Student One")
        self.assertContains(feed, "PRN-1024")
        self.assertContains(feed, "BCA")
        self.assertContains(feed, "Uploaded:")
        with patch.object(
            post.image.storage,
            "exists",
            return_value=True,
        ), patch.object(
            post.image.storage,
            "open",
            return_value=BytesIO(b"image-bytes"),
        ):
            image_response = self.client.get(
                reverse("blog_image", args=[post.pk])
            )
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/png")

    def test_staff_can_publish_blog_without_optional_image(self):
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse("blog_feed"),
            {
                "title": "Staff update",
                "message": "A note from the teacher.",
                "author_name": "Teacher One",
                "author_email": "teacher@example.com",
            },
        )
        self.assertEqual(response.status_code, 302)
        post = BlogPost.objects.get()
        self.assertEqual(post.author_type, "staff")
        self.assertFalse(post.image)

        self.client.force_login(self.student_user)
        feed = self.client.get(reverse("blog_feed"))
        self.assertContains(feed, "Staff update")
        self.assertContains(feed, "Teacher One")
        self.assertContains(feed, "teacher@example.com")

    def test_admin_cannot_access_blog_feed(self):
        admin_user = self.create_user("blog-admin@example.com", 1)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("blog_feed"))

        self.assertEqual(response.status_code, 403)


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class MarketplaceFeatureTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="BCA")
        self.seller_user = self.create_user("seller@example.com", 3)
        self.seller_user.student.course = self.course
        self.seller_user.student.save()
        self.seller = self.seller_user.student
        self.student_user = self.create_user("buyer@example.com", 3)
        self.student_user.student.course = self.course
        self.student_user.student.save()
        self.staff_user = self.create_user("staff@example.com", 2)

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def image_upload(self):
        image_bytes = BytesIO()
        Image.new("RGB", (1, 1), color="green").save(image_bytes, format="PNG")
        return SimpleUploadedFile(
            "product.png",
            image_bytes.getvalue(),
            content_type="image/png",
        )

    def listing_data(self):
        return {
            "title": "Used textbook",
            "description": "Good condition.",
            "price": "250.00",
            "image": self.image_upload(),
            "seller_name": "Seller One",
            "branch": "BCA",
            "phone_number": "555-0123",
            "email": "seller@example.com",
        }

    def create_listing(self, seller=None):
        return MarketplaceListing.objects.create(
            seller=seller or self.seller,
            seller_name="Seller One",
            branch="BCA",
            phone_number="555-0123",
            email="seller@example.com",
            title="Used textbook",
            description="Good condition.",
            price=Decimal("250.00"),
            image="marketplace/product.png",
        )

    def test_student_can_create_listing_and_staff_can_only_view(self):
        image_storage = MarketplaceListing._meta.get_field("image").storage
        self.client.force_login(self.seller_user)
        with patch.object(
            image_storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            response = self.client.post(
                reverse("marketplace_create_listing"),
                self.listing_data(),
            )
        self.assertEqual(response.status_code, 302)
        listing = MarketplaceListing.objects.get()
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.price, Decimal("250.00"))

        self.client.force_login(self.student_user)
        feed = self.client.get(reverse("marketplace_feed"))
        self.assertContains(feed, "Used textbook")
        self.assertContains(feed, "Seller One")
        self.assertContains(feed, "BCA")
        self.assertContains(feed, "555-0123")
        self.assertContains(feed, "seller@example.com")
        self.assertNotContains(feed, "Like")
        self.assertNotContains(feed, "Comment")
        with patch.object(
            listing.image.storage,
            "exists",
            return_value=True,
        ), patch.object(
            listing.image.storage,
            "open",
            return_value=BytesIO(b"image-bytes"),
        ):
            image_response = self.client.get(
                reverse("marketplace_image", args=[listing.pk])
            )
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/png")

        self.assertNotContains(feed, "Delete Listing")
        self.client.force_login(self.seller_user)
        owner_feed = self.client.get(reverse("marketplace_feed"))
        self.assertContains(owner_feed, "Delete Listing")

        self.client.force_login(self.staff_user)
        staff_feed = self.client.get(reverse("marketplace_feed"))
        self.assertContains(staff_feed, "Used textbook")
        self.assertNotContains(staff_feed, "Publish Product")
        self.assertNotContains(staff_feed, "Delete Listing")

    def test_only_listing_owner_can_delete(self):
        listing = self.create_listing()
        delete_url = reverse("marketplace_delete_listing", args=[listing.pk])

        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(delete_url).status_code, 404)
        self.assertTrue(MarketplaceListing.objects.filter(pk=listing.pk).exists())

        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.assertTrue(MarketplaceListing.objects.filter(pk=listing.pk).exists())

        self.client.force_login(self.seller_user)
        with patch.object(listing.image.storage, "delete") as delete_image:
            response = self.client.post(delete_url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(MarketplaceListing.objects.filter(pk=listing.pk).exists())
        delete_image.assert_called_once_with("marketplace/product.png")

    def test_marketplace_requires_contact_and_product_information(self):
        self.client.force_login(self.seller_user)
        response = self.client.post(
            reverse("marketplace_create_listing"),
            {
                "title": "Missing details",
                "description": "Incomplete listing",
                "price": "0",
                "seller_name": "Seller One",
                "branch": "BCA",
                "email": "not-an-email",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MarketplaceListing.objects.exists())
        self.assertContains(response, "Contact phone number")

    def test_admin_cannot_access_student_marketplace(self):
        admin_user = self.create_user("admin@example.com", 1)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("marketplace_feed"))

        self.assertEqual(response.status_code, 403)


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class CollegeEventRegistrationTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="Course A")
        self.admin_user = self.create_user("admin@example.com", 1)
        self.staff_user = self.create_user("staff@example.com", 2)
        self.student_user = self.create_user("student@example.com", 3)
        self.student = self.student_user.student
        self.student.course = self.course
        self.student.save()

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def create_event(self, title, is_published=True):
        return CollegeEvent.objects.create(
            title=title,
            description="College event details",
            eligibility="BCA",
            start_at="2026-12-01T10:00:00+05:30",
            end_at="2026-12-01T12:00:00+05:30",
            venue="Main Hall",
            helpline_contact="1234567890",
            is_published=is_published,
        )

    def test_admin_event_page_is_read_only_but_lists_participants(self):
        event = self.create_event("Annual Day")
        self.client.force_login(self.admin_user)
        response = self.client.post(reverse("manage_events"), {"title": "Changed"})
        self.assertEqual(response.status_code, 405)
        self.assertEqual(event.title, "Annual Day")
        EventRegistration.objects.create(event=event, student=self.student)

        participants = self.client.get(
            reverse("event_participants", args=[event.pk])
        )
        self.assertEqual(participants.status_code, 200)
        self.assertContains(participants, "student@example.com")
        self.assertContains(participants, "Registered")

    def test_staff_can_create_publish_edit_and_delete_events(self):
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse("staff_manage_events"),
            {
                "title": "Annual Day",
                "description": "Performances and awards",
                "eligibility": "MCA",
                "start_at": "2026-12-01T10:00",
                "end_at": "2026-12-01T12:00",
                "venue": "Main Hall",
                "helpline_contact": "1234567890",
                "is_published": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        event = CollegeEvent.objects.get(title="Annual Day")
        self.assertTrue(event.is_published)
        self.assertEqual(event.eligibility, "MCA")
        self.assertEqual(event.helpline_contact, "1234567890")

        response = self.client.post(
            reverse("staff_edit_event", args=[event.pk]),
            {
                "title": "Annual Day Updated",
                "description": "Updated details",
                "eligibility": "BCA",
                "start_at": "2026-12-02T10:00",
                "end_at": "2026-12-02T12:00",
                "venue": "Auditorium",
                "helpline_contact": "9876543210",
            },
        )
        self.assertEqual(response.status_code, 302)
        event.refresh_from_db()
        self.assertFalse(event.is_published)
        self.assertEqual(event.title, "Annual Day Updated")

        response = self.client.post(
            reverse("staff_delete_event", args=[event.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CollegeEvent.objects.filter(pk=event.pk).exists())

    def test_staff_event_form_requires_end_after_start(self):
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse("staff_manage_events"),
            {
                "title": "Invalid Event",
                "eligibility": "BCA",
                "start_at": "2026-12-01T12:00",
                "end_at": "2026-12-01T10:00",
                "venue": "Main Hall",
                "helpline_contact": "1234567890",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(CollegeEvent.objects.exists())
        self.assertContains(response, "must be after the start")

    def test_staff_can_set_event_eligibility_to_all(self):
        self.client.force_login(self.staff_user)
        response = self.client.post(
            reverse("staff_manage_events"),
            {
                "title": "Open Event",
                "description": "Open to every course",
                "eligibility": "all",
                "start_at": "2026-12-01T10:00",
                "end_at": "2026-12-01T12:00",
                "venue": "Main Hall",
                "helpline_contact": "1234567890",
                "is_published": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        event = CollegeEvent.objects.get(title="Open Event")
        self.assertEqual(event.eligibility, "all")
        self.assertEqual(event.get_eligibility_display(), "All")

    def test_non_staff_cannot_manage_events(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(reverse("staff_manage_events"))
        self.assertIn(response.status_code, (302, 403))
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("staff_manage_events"))
        self.assertIn(response.status_code, (302, 403))

    def test_student_only_sees_published_events_regardless_of_eligibility(self):
        published_event = self.create_event("Science Fair")
        self.create_event("Draft Event", is_published=False)
        self.client.force_login(self.student_user)

        response = self.client.get(reverse("student_events"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Science Fair")
        self.assertContains(response, "BCA")
        self.assertContains(response, "Main Hall")
        self.assertContains(response, "1234567890")
        self.assertNotContains(response, "Draft Event")
        self.assertContains(response, "Not registered")

        registered = self.client.post(
            reverse("student_register_event", args=[published_event.pk])
        )
        self.assertEqual(registered.status_code, 302)
        self.assertEqual(EventRegistration.objects.count(), 1)

        duplicate = self.client.post(
            reverse("student_register_event", args=[published_event.pk])
        )
        self.assertEqual(duplicate.status_code, 302)
        self.assertEqual(EventRegistration.objects.count(), 1)
        self.assertContains(self.client.get(reverse("student_events")), "Registered")

    def test_student_cannot_register_for_unpublished_event(self):
        draft_event = self.create_event("Draft Event", is_published=False)
        self.client.force_login(self.student_user)

        response = self.client.post(
            reverse("student_register_event", args=[draft_event.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(EventRegistration.objects.exists())


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"
)
class LostAndFoundFeatureTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="BCA")
        self.student_user = self.create_user("student@example.com", 3)
        self.student = self.student_user.student
        self.other_student_user = self.create_user("other@example.com", 3)
        self.other_student = self.other_student_user.student

    def create_user(self, email, user_type):
        return get_user_model().objects.create_user(
            email=email,
            password="test-password",
            user_type=user_type,
            gender="M",
            profile_pic="",
            address="",
        )

    def image_upload(self, name):
        image_bytes = BytesIO()
        Image.new("RGB", (1, 1), color="red").save(image_bytes, format="PNG")
        return SimpleUploadedFile(
            name,
            image_bytes.getvalue(),
            content_type="image/png",
        )

    def test_students_can_post_lost_and_found_reports_and_see_labeled_feed(self):
        self.client.force_login(self.student_user)
        image_storage = LostAndFoundReport._meta.get_field("image").storage
        with patch.object(
            image_storage,
            "save",
            side_effect=lambda name, content, **kwargs: name,
        ):
            lost_response = self.client.post(
                reverse("student_lost_and_found"),
                {
                    "report_type": "lost",
                    "item_name": "Blue water bottle",
                    "image": self.image_upload("lost.png"),
                    "reporter_name": "Student One",
                    "phone_number": "555-0101",
                    "branch": "BCA",
                    "description": "Lost near the library.",
                },
            )
            found_response = self.client.post(
                reverse("student_lost_and_found"),
                {
                    "report_type": "found",
                    "item_name": "Black umbrella",
                    "image": self.image_upload("found.png"),
                    "reporter_name": "Student One",
                    "phone_number": "555-0102",
                    "branch": "BCA",
                    "description": "Found outside the cafeteria.",
                },
            )

        self.assertEqual(lost_response.status_code, 302)
        self.assertEqual(found_response.status_code, 302)
        self.assertEqual(LostAndFoundReport.objects.count(), 2)

        feed = self.client.get(reverse("student_lost_and_found"))
        self.assertContains(feed, "Blue water bottle")
        self.assertContains(feed, "Black umbrella")
        self.assertContains(feed, "LOST")
        self.assertContains(feed, "FOUND")
        self.assertContains(feed, "555-0101")
        self.assertContains(feed, "Found outside the cafeteria.")
        self.assertContains(feed, "Delete report")

    def test_signed_in_students_can_view_other_students_reports(self):
        report = LostAndFoundReport.objects.create(
            report_type="found",
            item_name="Keys",
            image="lost_and_found/keys.png",
            reporter_name="Student One",
            phone_number="555-0103",
            branch="BCA",
            posted_by=self.student,
        )
        self.client.force_login(self.other_student_user)

        response = self.client.get(reverse("student_lost_and_found"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Keys")
        self.assertContains(response, "555-0103")
        self.assertNotContains(response, "Delete report")

        with patch.object(
            report.image.storage,
            "exists",
            return_value=True,
        ), patch.object(
            report.image.storage,
            "open",
            return_value=BytesIO(b"image-bytes"),
        ):
            image_response = self.client.get(
                reverse("student_lost_and_found_image", args=[report.pk])
            )
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/png")
        self.assertEqual(b"".join(image_response.streaming_content), b"image-bytes")

    def test_only_report_owner_can_delete_own_report(self):
        report = LostAndFoundReport.objects.create(
            report_type="lost",
            item_name="Wallet",
            image="lost_and_found/wallet.png",
            reporter_name="Student One",
            phone_number="555-0106",
            branch="BCA",
            posted_by=self.student,
        )
        delete_url = reverse(
            "student_delete_lost_and_found_report",
            args=[report.pk],
        )

        self.client.force_login(self.other_student_user)
        unauthorized_response = self.client.post(delete_url)
        self.assertEqual(unauthorized_response.status_code, 404)
        self.assertTrue(LostAndFoundReport.objects.filter(pk=report.pk).exists())

        self.client.force_login(self.student_user)
        with patch.object(report.image.storage, "delete") as delete_image:
            response = self.client.post(delete_url)

        self.assertEqual(response.status_code, 302)
        self.assertFalse(LostAndFoundReport.objects.filter(pk=report.pk).exists())
        delete_image.assert_called_once_with("lost_and_found/wallet.png")

    def test_non_student_cannot_access_lost_and_found(self):
        admin_user = self.create_user("admin@example.com", 1)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("student_lost_and_found"))

        self.assertIn(response.status_code, (302, 403))

    def test_image_size_limit_is_enforced(self):
        form = LostAndFoundReportForm()
        form.cleaned_data = {
            "image": SimpleUploadedFile(
                "oversized.png",
                b"x" * (LostAndFoundReportForm.MAX_IMAGE_SIZE + 1),
                content_type="image/png",
            )
        }

        with self.assertRaises(ValidationError):
            form.clean_image()

    def test_staff_can_view_reports_and_delete_them(self):
        staff_user = self.create_user("staff@example.com", 2)
        Staff.objects.get(admin=staff_user)
        report = LostAndFoundReport.objects.create(
            report_type="lost",
            item_name="Student ID card",
            image="lost_and_found/id-card.png",
            reporter_name="Student One",
            phone_number="555-0104",
            branch="BCA",
            posted_by=self.student,
        )
        self.client.force_login(staff_user)

        listing = self.client.get(reverse("staff_lost_and_found_reports"))
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "Student ID card")
        self.assertContains(listing, "LOST")
        self.assertContains(listing, "555-0104")
        self.assertContains(listing, "Delete report")
        self.assertNotContains(listing, "Post Lost Report")
        self.assertNotContains(listing, "Edit report")

        with patch.object(
            report.image.storage,
            "exists",
            return_value=True,
        ), patch.object(
            report.image.storage,
            "open",
            return_value=BytesIO(b"image-bytes"),
        ):
            image_response = self.client.get(
                reverse("staff_lost_and_found_image", args=[report.pk])
            )
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(b"".join(image_response.streaming_content), b"image-bytes")

        with patch.object(report.image.storage, "delete") as delete_image:
            deleted = self.client.post(
                reverse("staff_delete_lost_and_found_report", args=[report.pk])
            )
        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(LostAndFoundReport.objects.filter(pk=report.pk).exists())
        delete_image.assert_called_once_with("lost_and_found/id-card.png")

    def test_students_cannot_access_staff_reports_or_delete_reports(self):
        report = LostAndFoundReport.objects.create(
            report_type="found",
            item_name="Notebook",
            image="lost_and_found/notebook.png",
            reporter_name="Student One",
            phone_number="555-0105",
            branch="BCA",
            posted_by=self.student,
        )
        self.client.force_login(self.other_student_user)

        listing = self.client.get(reverse("staff_lost_and_found_reports"))
        deletion = self.client.post(
            reverse("staff_delete_lost_and_found_report", args=[report.pk])
        )

        self.assertIn(listing.status_code, (302, 403))
        self.assertIn(deletion.status_code, (302, 403))
        self.assertTrue(LostAndFoundReport.objects.filter(pk=report.pk).exists())

# Create your tests here.
