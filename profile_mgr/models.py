"""
User Profile Management Module
Handles user accounts, profiles, resumes, and skills
"""
import os
import uuid
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import slugify


def resume_upload_path(instance, filename):
    """Generate unique path for resume uploads"""
    ext = filename.split('.')[-1]
    filename = f"{instance.user.username}_{uuid.uuid4().hex[:8]}.{ext}"
    return os.path.join('resumes/', filename)


class UserProfile(models.Model):
    """
    Extended user profile for job applications
    """
    # Link to Django's built-in User model
    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='profile'
    )
    
    # Personal Information
    phone = models.CharField(max_length=20, blank=True)
    location = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=20, 
        choices=[
            ('male', 'Male'),
            ('female', 'Female'),
            ('other', 'Other'),
            ('prefer_not_to_say', 'Prefer not to say'),
        ],
        blank=True
    )
    
    # Professional Information
    headline = models.CharField(max_length=200, blank=True)
    summary = models.TextField(blank=True)
    years_of_experience = models.PositiveIntegerField(default=0)
    
    # Resume
    resume = models.FileField(
        upload_to=resume_upload_path, 
        blank=True, 
        null=True,
        help_text="Upload your resume (PDF, DOCX)"
    )
    resume_text = models.TextField(blank=True, help_text="Extracted resume text")
    
    # Status
    is_active_search = models.BooleanField(
        default=True, 
        help_text="Are you actively looking for jobs?"
    )
    is_verified = models.BooleanField(default=False)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'user_profiles'
        ordering = ['-updated_at']
    
    def __str__(self):
        return f"{self.user.username}'s Profile"
    
    @property
    def full_name(self):
        return f"{self.user.first_name} {self.user.last_name}".strip() or self.user.username


class Education(models.Model):
    """User education history"""
    DEGREE_CHOICES = [
        ('high_school', 'High School'),
        ('diploma', 'Diploma'),
        ('bachelors', "Bachelor's Degree"),
        ('masters', "Master's Degree"),
        ('phd', 'PhD'),
        ('certificate', 'Certificate'),
        ('other', 'Other'),
    ]
    
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='educations'
    )
    degree = models.CharField(max_length=50, choices=DEGREE_CHOICES)
    field_of_study = models.CharField(max_length=200)
    institution = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    grade = models.CharField(max_length=50, blank=True)
    description = models.TextField(blank=True)
    
    class Meta:
        db_table = 'user_educations'
        ordering = ['-start_date']
    
    def __str__(self):
        return f"{self.degree} in {self.field_of_study} at {self.institution}"


class WorkExperience(models.Model):
    """User work experience"""
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='experiences'
    )
    company_name = models.CharField(max_length=200)
    job_title = models.CharField(max_length=200)
    location = models.CharField(max_length=200, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    description = models.TextField(blank=True)
    
    class Meta:
        db_table = 'user_experiences'
        ordering = ['-start_date']
    
    def __str__(self):
        return f"{self.job_title} at {self.company_name}"


class Skill(models.Model):
    """User skills with proficiency levels"""
    SKILL_LEVELS = [
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
        ('expert', 'Expert'),
    ]
    
    CATEGORIES = [
        ('technical', 'Technical'),
        ('soft', 'Soft Skills'),
        ('language', 'Language'),
        ('tool', 'Tools'),
        ('framework', 'Framework'),
        ('other', 'Other'),
    ]
    
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='skills'
    )
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=20, choices=CATEGORIES, default='technical')
    proficiency = models.CharField(max_length=20, choices=SKILL_LEVELS, default='intermediate')
    years_experience = models.PositiveIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'user_skills'
        unique_together = ['profile', 'name']
        ordering = ['category', 'name']
    
    def __str__(self):
        return f"{self.name} ({self.proficiency})"


class Project(models.Model):
    """User projects"""
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='projects'
    )
    name = models.CharField(max_length=200)
    description = models.TextField()
    technologies_used = models.CharField(max_length=500, blank=True)
    url = models.URLField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'user_projects'
        ordering = ['-start_date']
    
    def __str__(self):
        return self.name


class UserDocument(models.Model):
    """Additional user documents (certificates, etc.)"""
    DOCUMENT_TYPES = [
        ('certificate', 'Certificate'),
        ('cover_letter', 'Cover Letter'),
        ('id_proof', 'ID Proof'),
        ('other', 'Other'),
    ]
    
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='documents'
    )
    document_type = models.CharField(max_length=20, choices=DOCUMENT_TYPES)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to='documents/')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'user_documents'
        ordering = ['-uploaded_at']
    
    def __str__(self):
        return f"{self.title} ({self.document_type})"


class JobPreference(models.Model):
    """User job preferences"""
    profile = models.ForeignKey(
        UserProfile, 
        on_delete=models.CASCADE, 
        related_name='preferences'
    )
    
    # Job Type
    JOB_TYPES = [
        ('full_time', 'Full Time'),
        ('part_time', 'Part Time'),
        ('contract', 'Contract'),
        ('internship', 'Internship'),
        ('freelance', 'Freelance'),
    ]
    
    # Work Mode
    WORK_MODES = [
        ('remote', 'Remote'),
        ('hybrid', 'Hybrid'),
        ('onsite', 'On-site'),
    ]
    
    job_type = models.CharField(max_length=20, choices=JOB_TYPES, blank=True)
    work_mode = models.CharField(max_length=20, choices=WORK_MODES, blank=True)
    preferred_locations = models.CharField(max_length=500, blank=True)
    expected_salary_min = models.PositiveIntegerField(null=True, blank=True)
    expected_salary_max = models.PositiveIntegerField(null=True, blank=True)
    currency = models.CharField(max_length=10, default='USD')
    immediate_joining = models.BooleanField(default=False)
    notice_period_days = models.PositiveIntegerField(null=True, blank=True)
    
    # Skills to focus on
    keywords = models.TextField(
        blank=True, 
        help_text="Keywords to search for jobs (comma-separated)"
    )
    
    class Meta:
        db_table = 'user_preferences'
    
    def __str__(self):
        return f"Preferences for {self.profile.user.username}"
