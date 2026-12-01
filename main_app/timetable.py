DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")

PERIODS = (
    ("9:00 AM - 11:00 AM", "class"),
    ("11:00 AM - 1:00 PM", "class"),
    ("1:00 PM - 2:00 PM", "lunch"),
    ("2:00 PM - 3:00 PM", "class"),
    ("3:00 PM - 5:00 PM", "class"),
)


def timetable_field_name(day, period_index):
    return "slot_{}_{}".format(day.lower(), period_index)


def build_weekly_timetable(subjects, subject_names=None):
    timetable = []

    for day in DAYS:
        periods = []
        for period_index, (label, period_type) in enumerate(PERIODS):
            subject = None
            subject_name = ""
            staff_name = ""
            if period_type == "class":
                if subject_names is not None:
                    subject_name = subject_names.get((day, period_index), "")
            periods.append({
                "label": label,
                "type": period_type,
                "index": period_index,
                "subject": subject,
                "subject_name": subject_name,
                "staff_name": staff_name,
            })
        timetable.append({"day": day, "periods": periods})

    return timetable
