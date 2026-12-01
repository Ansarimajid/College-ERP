import os

from django import forms
from django.forms.widgets import DateInput, TextInput

from .models import *
from . import models
from .timetable import DAYS, PERIODS, timetable_field_name


class FormSettings(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super(FormSettings, self).__init__(*args, **kwargs)
        # Here make some changes such as:
        for field in self.visible_fields():
            field.field.widget.attrs['class'] = 'form-control'


def validate_pdf_upload(uploaded_file, max_size):
    if uploaded_file is None:
        return uploaded_file

    if uploaded_file.size > max_size:
        raise forms.ValidationError("PDF files must be 10 MB or smaller.")

    if os.path.splitext(uploaded_file.name)[1].lower() != ".pdf":
        raise forms.ValidationError("Only PDF files are allowed.")

    header = uploaded_file.read(1024)
    uploaded_file.seek(0)
    if b"%PDF-" not in header:
        raise forms.ValidationError("The uploaded file is not a valid PDF.")

    return uploaded_file


def validate_image_upload(image, max_size):
    if image and image.size > max_size:
        raise forms.ValidationError(
            "Image files must be {} MB or smaller.".format(
                max_size // (1024 * 1024)
            )
        )
    return image


class CustomUserForm(FormSettings):
    email = forms.EmailField(required=True)
    gender = forms.ChoiceField(choices=[('M', 'Male'), ('F', 'Female')])
    first_name = forms.CharField(required=True)
    last_name = forms.CharField(required=True)
    address = forms.CharField(widget=forms.Textarea)
    password = forms.CharField(widget=forms.PasswordInput)
    widget = {
        'password': forms.PasswordInput(),
    }
    profile_pic = forms.ImageField()

    def __init__(self, *args, **kwargs):
        super(CustomUserForm, self).__init__(*args, **kwargs)

        if kwargs.get('instance'):
            instance = kwargs.get('instance').admin.__dict__
            self.fields['password'].required = False
            for field in CustomUserForm.Meta.fields:
                self.fields[field].initial = instance.get(field)
            if self.instance.pk is not None:
                self.fields['password'].widget.attrs['placeholder'] = "Fill this only if you wish to update password"

    def clean_email(self, *args, **kwargs):
        formEmail = self.cleaned_data['email'].lower()
        if self.instance.pk is None:  # Insert
            if CustomUser.objects.filter(email=formEmail).exists():
                raise forms.ValidationError(
                    "The given email is already registered")
        else:  # Update
            dbEmail = self.Meta.model.objects.get(
                id=self.instance.pk).admin.email.lower()
            if dbEmail != formEmail:  # There has been changes
                if CustomUser.objects.filter(email=formEmail).exists():
                    raise forms.ValidationError("The given email is already registered")

        return formEmail

    class Meta:
        model = CustomUser
        fields = ['first_name', 'last_name', 'email', 'gender',  'password','profile_pic', 'address' ]


class StudentForm(CustomUserForm):
    def __init__(self, *args, **kwargs):
        super(StudentForm, self).__init__(*args, **kwargs)

    class Meta(CustomUserForm.Meta):
        model = Student
        fields = CustomUserForm.Meta.fields + \
            ['course', 'session']


class AdminForm(CustomUserForm):
    def __init__(self, *args, **kwargs):
        super(AdminForm, self).__init__(*args, **kwargs)

    class Meta(CustomUserForm.Meta):
        model = Admin
        fields = CustomUserForm.Meta.fields


class StaffForm(CustomUserForm):
    def __init__(self, *args, **kwargs):
        super(StaffForm, self).__init__(*args, **kwargs)

    class Meta(CustomUserForm.Meta):
        model = Staff
        fields = CustomUserForm.Meta.fields + \
            ['course' ]


class CourseForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(CourseForm, self).__init__(*args, **kwargs)

    class Meta:
        fields = ['name']
        model = Course


class SubjectForm(FormSettings):

    def __init__(self, *args, **kwargs):
        super(SubjectForm, self).__init__(*args, **kwargs)

    class Meta:
        model = Subject
        fields = ['name', 'staff', 'course']


class StudyMaterialForm(FormSettings):
    MAX_FILE_SIZE = 10 * 1024 * 1024

    def clean_file(self):
        return validate_pdf_upload(
            self.cleaned_data.get("file"),
            self.MAX_FILE_SIZE,
        )

    class Meta:
        model = StudyMaterial
        fields = ["title", "file"]


class AssignmentForm(FormSettings):
    MAX_FILE_SIZE = 10 * 1024 * 1024
    due_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
        label="Deadline",
    )
    file = forms.FileField(
        required=False,
        label="Assignment PDF (optional)",
    )

    def clean_file(self):
        return validate_pdf_upload(
            self.cleaned_data.get("file"),
            self.MAX_FILE_SIZE,
        )

    class Meta:
        model = Assignment
        fields = ["title", "description", "due_at", "file"]


class AssignmentSubmissionForm(FormSettings):
    MAX_FILE_SIZE = 10 * 1024 * 1024
    file = forms.FileField(required=True)

    def clean_file(self):
        return validate_pdf_upload(
            self.cleaned_data.get("file"),
            self.MAX_FILE_SIZE,
        )

    class Meta:
        model = AssignmentSubmission
        fields = ["file"]


class BlogPostForm(FormSettings):
    MAX_IMAGE_SIZE = 5 * 1024 * 1024
    image = forms.ImageField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/*"}),
    )

    def clean_image(self):
        return validate_image_upload(
            self.cleaned_data.get("image"),
            self.MAX_IMAGE_SIZE,
        )

    class Meta:
        model = BlogPost
        fields = ["title", "message", "image"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5}),
        }


class StudentBlogPostForm(BlogPostForm):
    author_name = forms.CharField(max_length=150, label="Your name")
    student_prn = forms.CharField(max_length=50, label="PRN")
    branch = forms.CharField(max_length=120, label="Branch")

    class Meta(BlogPostForm.Meta):
        fields = [
            "title",
            "message",
            "image",
            "author_name",
            "student_prn",
            "branch",
        ]


class StaffBlogPostForm(BlogPostForm):
    author_name = forms.CharField(max_length=150, label="Teacher name")
    author_email = forms.EmailField(label="Email")

    class Meta(BlogPostForm.Meta):
        fields = [
            "title",
            "message",
            "image",
            "author_name",
            "author_email",
        ]


class MarketplaceListingForm(FormSettings):
    MAX_IMAGE_SIZE = 5 * 1024 * 1024
    image = forms.ImageField(
        widget=forms.ClearableFileInput(attrs={"accept": "image/*"})
    )

    def clean_image(self):
        return validate_image_upload(
            self.cleaned_data.get("image"),
            self.MAX_IMAGE_SIZE,
        )

    class Meta:
        model = MarketplaceListing
        fields = [
            "title",
            "description",
            "price",
            "image",
            "seller_name",
            "branch",
            "phone_number",
            "email",
        ]
        labels = {
            "title": "Product title",
            "description": "Product description",
            "price": "Price (INR)",
            "seller_name": "Your name",
            "branch": "Branch",
            "phone_number": "Contact phone number",
            "email": "Contact email",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }


class LostAndFoundReportForm(FormSettings):
    MAX_IMAGE_SIZE = 5 * 1024 * 1024
    report_type = forms.ChoiceField(
        choices=LostAndFoundReport.REPORT_TYPE_CHOICES,
        widget=forms.HiddenInput(),
    )
    image = forms.ImageField(
        widget=forms.ClearableFileInput(attrs={"accept": "image/*"})
    )

    def clean_image(self):
        return validate_image_upload(
            self.cleaned_data.get("image"),
            self.MAX_IMAGE_SIZE,
        )

    class Meta:
        model = LostAndFoundReport
        fields = [
            "report_type",
            "item_name",
            "image",
            "reporter_name",
            "phone_number",
            "branch",
            "description",
        ]
        labels = {
            "item_name": "Item name",
            "reporter_name": "Your name",
            "phone_number": "Phone number",
            "branch": "Branch",
            "description": "Description (optional)",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class CollegeEventForm(FormSettings):
    eligibility = forms.ChoiceField(
        choices=[("", "Select eligibility")] + list(
            CollegeEvent.ELIGIBILITY_CHOICES
        ),
        label="Eligibility",
    )
    start_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
        label="From (date and time)",
    )
    end_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
        label="To (date and time)",
    )

    def clean(self):
        cleaned_data = super(CollegeEventForm, self).clean()
        start_at = cleaned_data.get("start_at")
        end_at = cleaned_data.get("end_at")
        if start_at and end_at and end_at <= start_at:
            self.add_error("end_at", "The end date and time must be after the start.")
        return cleaned_data

    class Meta:
        model = CollegeEvent
        fields = [
            "title",
            "description",
            "eligibility",
            "start_at",
            "end_at",
            "venue",
            "helpline_contact",
            "is_published",
        ]
        labels = {
            "title": "Event name",
        }


class StaffTimetableForm(forms.Form):
    def __init__(self, *args, **kwargs):
        initial_values = kwargs.pop("initial_values", None)
        super(StaffTimetableForm, self).__init__(
            *args,
            initial=initial_values,
            **kwargs
        )
        for day in DAYS:
            for period_index, (label, period_type) in enumerate(PERIODS):
                if period_type != "class":
                    continue
                field_name = timetable_field_name(day, period_index)
                self.fields[field_name] = forms.CharField(
                    max_length=120,
                    required=False,
                    label="{}: {}".format(day, label),
                    widget=forms.TextInput(
                        attrs={
                            "class": "form-control",
                            "placeholder": "Enter subject name",
                        }
                    ),
                )


class SessionForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(SessionForm, self).__init__(*args, **kwargs)

    class Meta:
        model = Session
        fields = '__all__'
        widgets = {
            'start_year': DateInput(attrs={'type': 'date'}),
            'end_year': DateInput(attrs={'type': 'date'}),
        }


class LeaveReportStaffForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(LeaveReportStaffForm, self).__init__(*args, **kwargs)

    class Meta:
        model = LeaveReportStaff
        fields = ['date', 'message']
        widgets = {
            'date': DateInput(attrs={'type': 'date'}),
        }


class FeedbackStaffForm(FormSettings):

    def __init__(self, *args, **kwargs):
        super(FeedbackStaffForm, self).__init__(*args, **kwargs)

    class Meta:
        model = FeedbackStaff
        fields = ['feedback']


class LeaveReportStudentForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(LeaveReportStudentForm, self).__init__(*args, **kwargs)

    class Meta:
        model = LeaveReportStudent
        fields = ['date', 'message']
        widgets = {
            'date': DateInput(attrs={'type': 'date'}),
        }


class FeedbackStudentForm(FormSettings):

    def __init__(self, *args, **kwargs):
        super(FeedbackStudentForm, self).__init__(*args, **kwargs)

    class Meta:
        model = FeedbackStudent
        fields = ['feedback']


class StudentEditForm(CustomUserForm):
    def __init__(self, *args, **kwargs):
        super(StudentEditForm, self).__init__(*args, **kwargs)

    class Meta(CustomUserForm.Meta):
        model = Student
        fields = CustomUserForm.Meta.fields 


class StaffEditForm(CustomUserForm):
    def __init__(self, *args, **kwargs):
        super(StaffEditForm, self).__init__(*args, **kwargs)

    class Meta(CustomUserForm.Meta):
        model = Staff
        fields = CustomUserForm.Meta.fields


class EditResultForm(FormSettings):
    session_list = Session.objects.all()
    session_year = forms.ModelChoiceField(
        label="Session Year", queryset=session_list, required=True)

    def __init__(self, *args, **kwargs):
        super(EditResultForm, self).__init__(*args, **kwargs)

    class Meta:
        model = StudentResult
        fields = ['session_year', 'subject', 'student', 'test', 'exam']

#todos
# class TodoForm(forms.ModelForm):
#     class Meta:
#         model=Todo
#         fields=["title","is_finished"]

#issue book

class IssueBookForm(forms.Form):
    isbn2 = forms.ModelChoiceField(queryset=models.Book.objects.all(), empty_label="Book Name [ISBN]", to_field_name="isbn", label="Book (Name and ISBN)")
    name2 = forms.ModelChoiceField(queryset=models.Student.objects.all(), empty_label="Name ", to_field_name="", label="Student Details")
    
    isbn2.widget.attrs.update({'class': 'form-control'})
    name2.widget.attrs.update({'class':'form-control'})
