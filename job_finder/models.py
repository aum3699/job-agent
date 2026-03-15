"""
Job Finder Module
Handles job scraping, fake job detection, and skill matching
"""
import uuid
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.conf import settings
import hashlib


class JobListing(models.Model):
    """
    Job listing from various sources
    """
    JOB_TYPE = [
        ('full_time', 'Full Time'),
        ('part_time', 'Part Time'),
        ('contract', 'Contract'),
        ('internship', 'Internship'),
        ('freelance', 'Freelance'),
        ('temporary', 'Temporary'),
    ]
    
    WORK_MODE = [
        ('remote', 'Remote'),
        ('hybrid', 'Hybrid'),
        ('onsite', 'On-site'),
        ('flexible', 'Flexible'),
    ]
    
    EXPERIENCE_LEVEL = [
        ('entry', 'Entry Level'),
        ('mid', 'Mid Level'),
        ('senior', 'Senior Level'),
        ('lead', 'Lead'),
        ('manager', 'Manager'),
        ('executive', 'Executive'),
    ]
    
    STATUS = [
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('closed', 'Closed'),
        ('draft', 'Draft'),
    ]
    
    # Unique identifier
    job_id = models.CharField(max_length=100, unique=True, blank=True)
    url_hash = models.CharField(max_length=64, unique=True)
    
    # Source
    portal = models.ForeignKey(
        'portal_mgr.JobPortal', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='job_listings'
    )
    company_career = models.ForeignKey(
        'portal_mgr.CompanyCareerPage', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='job_listings'
    )
    
    # Job Details
    title = models.CharField(max_length=300)
    company = models.CharField(max_length=200)
    company_logo = models.URLField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    remote_type = models.CharField(max_length=20, choices=WORK_MODE, blank=True)
    job_type = models.CharField(max_length=20, choices=JOB_TYPE, blank=True)
    experience_level = models.CharField(max_length=20, choices=EXPERIENCE_LEVEL, blank=True)
    
    # Description & Requirements
    description = models.TextField()
    requirements = models.TextField(blank=True)
    responsibilities = models.TextField(blank=True)
    skills_required = models.TextField(blank=True, help_text="Comma-separated skills")
    
    # Salary
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=10, default='USD')
    salary_period = models.CharField(
        max_length=20, 
        choices=[
            ('yearly', 'Yearly'),
            ('monthly', 'Monthly'),
            ('hourly', 'Hourly'),
        ],
        default='yearly'
    )
    is_salary_disclosed = models.BooleanField(default=False)
    
    # Application
    apply_url = models.URLField()
    is_easy_apply = models.BooleanField(default=False)
    application_deadline = models.DateField(null=True, blank=True)
    
    # Status & Verification
    status = models.CharField(max_length=20, choices=STATUS, default='active')
    is_fake = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    fake_job_reason = models.TextField(blank=True)
    
    # AI Analysis
    match_score = models.FloatField(null=True, blank=True)
    missing_skills = models.TextField(blank=True)
    ai_summary = models.TextField(blank=True)
    
    # Metadata
    posted_date = models.DateField(null=True, blank=True)
    scraped_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_listings'
        ordering = ['-scraped_at']
        indexes = [
            models.Index(fields=['status', 'is_fake']),
            models.Index(fields=['company', 'title']),
            models.Index(fields=['-scraped_at']),
        ]
    
    def __str__(self):
        return f"{self.title} at {self.company}"
    
    def save(self, *args, **kwargs):
        if not self.job_id:
            self.job_id = str(uuid.uuid4())[:12]
        if not self.url_hash and self.apply_url:
            self.url_hash = hashlib.sha256(
                self.apply_url.encode()
            ).hexdigest()[:64]
        super().save(*args, **kwargs)
    
    @property
    def skills_list(self):
        """Return skills as a list"""
        if self.skills_required:
            return [s.strip() for s in self.skills_required.split(',')]
        return []
    
    @property
    def salary_range(self):
        """Return formatted salary range"""
        if not self.is_salary_disclosed:
            return "Not disclosed"
        currency_symbols = {'USD': '$', 'INR': '₹', 'EUR': '€', 'GBP': '£'}
        symbol = currency_symbols.get(self.salary_currency, self.salary_currency)
        if self.salary_min and self.salary_max:
            return f"{symbol}{self.salary_min:,} - {symbol}{self.salary_max:,} {self.salary_period}"
        elif self.salary_min:
            return f"{symbol}{self.salary_min:,}+ {self.salary_period}"
        return "Not disclosed"


class FakeJobDetection(models.Model):
    """
    Fake job detection rules and history
    """
    SEVERITY = [
        ('low', 'Low Risk'),
        ('medium', 'Medium Risk'),
        ('high', 'High Risk'),
        ('critical', 'Critical - Scam'),
    ]
    
    # Detection criteria
    keyword = models.CharField(max_length=200, unique=True)
    category = models.CharField(
        max_length=50,
        choices=[
            ('fee', 'Payment/Fee'),
            ('urgent', 'Urgency'),
            ('vague', 'Vague Details'),
            ('contact', 'Suspicious Contact'),
            ('other', 'Other'),
        ]
    )
    severity = models.CharField(max_length=20, choices=SEVERITY, default='medium')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    
    # Statistics
    times_triggered = models.PositiveIntegerField(default=0)
    false_positive_count = models.PositiveIntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'fake_job_keywords'
        ordering = ['-times_triggered']
    
    def __str__(self):
        return f"{self.keyword} ({self.severity})"


class JobAnalysis(models.Model):
    """
    AI analysis of job listings
    """
    job = models.OneToOneField(
        JobListing, 
        on_delete=models.CASCADE, 
        related_name='ai_analysis'
    )
    
    # Extracted information
    extracted_skills = models.JSONField(default=list)
    extracted_education = models.JSONField(default=list)
    extracted_experience = models.JSONField(default=list)
    
    # Analysis results
    match_score = models.FloatField(null=True, blank=True)
    skill_match_details = models.JSONField(default=dict)
    missing_critical_skills = models.JSONField(default=list)
    recommended_skills = models.JSONField(default=list)
    
    # Summary
    ai_summary = models.TextField(blank=True)
    pros = models.JSONField(default=list)
    cons = models.JSONField(default=list)
    
    # Quality metrics
    completeness_score = models.FloatField(default=0)
    authenticity_score = models.FloatField(null=True, blank=True)
    
    analyzed_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_analyses'
    
    def __str__(self):
        return f"Analysis: {self.job.title}"


class Skill(models.Model):
    """
    Master skill database for matching
    """
    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(
        max_length=50,
        choices=[
            ('programming', 'Programming Language'),
            ('framework', 'Framework'),
            ('tool', 'Tool'),
            ('database', 'Database'),
            ('cloud', 'Cloud'),
            ('soft', 'Soft Skill'),
            ('domain', 'Domain'),
            ('other', 'Other'),
        ]
    )
    keywords = models.JSONField(default=list, help_text="Alternative names")
    is_verified = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'master_skills'
        ordering = ['name']
    
    def __str__(self):
        return self.name


class JobSearchProfile(models.Model):
    """
    Saved job search configurations
    """
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='job_searches'
    )
    
    name = models.CharField(max_length=100)
    keywords = models.CharField(max_length=500)
    locations = models.CharField(max_length=500, blank=True)
    job_types = models.JSONField(default=list)
    remote_only = models.BooleanField(default=False)
    experience_min = models.PositiveIntegerField(null=True, blank=True)
    experience_max = models.PositiveIntegerField(null=True, blank=True)
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    
    # Portal filters
    portals = models.JSONField(default=list)
    exclude_portals = models.JSONField(default=list)
    
    # Automation
    auto_apply = models.BooleanField(default=False)
    max_applications_per_day = models.PositiveIntegerField(default=10)
    
    is_active = models.BooleanField(default=True)
    last_run = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_search_profiles'
        ordering = ['-updated_at']
    
    def __str__(self):
        return f"{self.name} - {self.user.username}"


class SavedJob(models.Model):
    """
    Jobs saved by users for later
    """
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='saved_jobs'
    )
    job = models.ForeignKey(
        JobListing, 
        on_delete=models.CASCADE, 
        related_name='saved_by'
    )
    notes = models.TextField(blank=True)
    priority = models.CharField(
        max_length=20,
        choices=[
            ('high', 'High'),
            ('medium', 'Medium'),
            ('low', 'Low'),
        ],
        default='medium'
    )
    saved_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'saved_jobs'
        unique_together = ['user', 'job']
    
    def __str__(self):
        return f"{self.user.username} - {self.job.title}"
