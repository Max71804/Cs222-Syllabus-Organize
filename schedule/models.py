from django.db import models


class Course(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class ScheduleItem(models.Model):
    class ItemType(models.TextChoices):
        ASSIGNMENT = "assignment", "Assignment"
        EXAM = "exam", "Exam"
        PROJECT = "project", "Project"
        QUIZ = "quiz", "Quiz"
        CLASS = "class", "Class meeting"
        OTHER = "other", "Other"

    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="schedule_items"
    )
    title = models.CharField(max_length=200)
    date = models.DateField()
    type = models.CharField(
        max_length=20, choices=ItemType.choices, default=ItemType.ASSIGNMENT
    )
    completed = models.BooleanField(default=False)

    class Meta:
        ordering = ["date", "id"]

    def __str__(self):
        return f"{self.title} ({self.course.code}, {self.date})"


class Syllabus(models.Model):
    """Text extracted from an uploaded syllabus.

    Only the extracted text is stored. The uploaded file itself is deleted
    as soon as extraction finishes.
    """

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="syllabi")
    original_filename = models.CharField(max_length=255)
    extracted_text = models.TextField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]
        verbose_name_plural = "syllabi"

    def __str__(self):
        return f"{self.original_filename} ({self.course.code})"
