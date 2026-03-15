"""
Auto Apply Agent Module
Handles job applications, tracking, and automation
"""
import uuid
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class JobApplication(models.Model):
    """
    Job application tracking
    """
    STATUS = [
        ('draft', 'Draft'),
        ('applying', 'Applying'),
        ('applied', 'Applied'),
        ('viewed', 'Viewed by Recruiter'),
        ('shortlisted', 'Shortlisted'),
        ('interview_scheduled', 'Interview Scheduled'),
        ('interviewing', 'Interviewing'),
        ('offer', 'Offer Received'),
        ('rejected', 'Rejected'),
        ('withdrawn', 'Withdrawn'),
        ('expired', 'Expired'),
    ]
    
    PRIORITY = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]
    
    # Unique identifier
    application_id = models.CharField(max_length=50, unique=True, blank=True)
    
    # User and Job
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='applications'
    )
    job = models.ForeignKey(
        'job_finder.JobListing', 
        on_delete=models.CASCADE, 
        related_name='applications'
    )
    
    # Portal used
    portal_credential = models.ForeignKey(
        'portal_mgr.PortalCredential', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='applications'
    )
    
    # Application details
    status = models.CharField(max_length=30, choices=STATUS, default='draft')
    priority = models.CharField(max_length=10, choices=PRIORITY, default='medium')
    
    # Application content
    cover_letter = models.TextField(blank=True)
    customized_resume = models.FileField(upload_to='customized_resumes/', blank=True, null=True)
    
    # Tracking
    applied_at = models.DateTimeField(null=True, blank=True)
    last_updated = models.DateTimeField(auto_now=True)
    next_follow_up = models.DateField(null=True, blank=True)
    
    # Results
    recruiter_name = models.CharField(max_length=200, blank=True)
    recruiter_email = models.EmailField(blank=True)
    interview_date = models.DateTimeField(null=True, blank=True)
    interview_time = models.TimeField(null=True, blank=True)
    interview_mode = models.CharField(
        max_length=50, 
        choices=[
            ('phone', 'Phone'),
            ('video', 'Video'),
            ('onsite', 'On-site'),
        ],
        blank=True
    )
    notes = models.TextField(blank=True)
    
    # AI Insights
    match_score_at_apply = models.FloatField(null=True, blank=True)
    ai_recommendation = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_applications'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['-applied_at']),
        ]
    
    def __str__(self):
        return f"{self.user.username} - {self.job.title} ({self.status})"
    
    def save(self, *args, **kwargs):
        if not self.application_id:
            self.application_id = f"APP-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)
    
    @property
    def days_since_applied(self):
        if self.applied_at:
            return (timezone.now() - self.applied_at).days
        return None


class ApplicationTask(models.Model):
    """
    Tasks needed for application (to-do items)
    """
    TASK_TYPES = [
        ('verify_profile', 'Verify Profile'),
        ('upload_resume', 'Upload Resume'),
        ('fill_form', 'Fill Application Form'),
        ('complete_otp', 'Complete OTP'),
        ('solve_captcha', 'Solve Captcha'),
        ('upload_document', 'Upload Document'),
        ('other', 'Other'),
    ]
    
    STATUS = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('skipped', 'Skipped'),
    ]
    
    application = models.ForeignKey(
        JobApplication, 
        on_delete=models.CASCADE, 
        related_name='tasks'
    )
    task_type = models.CharField(max_length=30, choices=TASK_TYPES)
    description = models.TextField()
    
    # Automation status
    can_auto_do = models.BooleanField(default=True)
    requires_human = models.BooleanField(default=False)
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    error_message = models.TextField(blank=True)
    
    # Human input
    user_input = models.TextField(blank=True)
    user_completed = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'application_tasks'
        ordering = ['created_at']
    
    def __str__(self):
        return f"{self.task_type} - {self.application.application_id}"


class ApplicationTimeline(models.Model):
    """
    Timeline of application events
    """
    application = models.ForeignKey(
        JobApplication, 
        on_delete=models.CASCADE, 
        related_name='timeline'
    )
    
    EVENT_TYPES = [
        ('applied', 'Applied'),
        ('viewed', 'Viewed by Recruiter'),
        ('status_changed', 'Status Changed'),
        ('interview_scheduled', 'Interview Scheduled'),
        ('interview_completed', 'Interview Completed'),
        ('offer_received', 'Offer Received'),
        ('rejected', 'Rejected'),
        ('note_added', 'Note Added'),
        ('follow_up', 'Follow-up Sent'),
    ]
    
    event_type = models.CharField(max_length=30, choices=EVENT_TYPES)
    description = models.TextField()
    old_status = models.CharField(max_length=30, blank=True)
    new_status = models.CharField(max_length=30, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'application_timeline'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.event_type} - {self.application.application_id}"


class AutomationSession(models.Model):
    """
    Tracks automation sessions
    """
    STATUS = [
        ('running', 'Running'),
        ('paused', 'Paused'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='automation_sessions'
    )
    
    session_id = models.CharField(max_length=50, unique=True, blank=True)
    name = models.CharField(max_length=200)
    
    # Configuration
    search_profile = models.ForeignKey(
        'job_finder.JobSearchProfile', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True
    )
    portals = models.JSONField(default=list)
    max_applications = models.PositiveIntegerField(default=10)
    
    # Progress
    status = models.CharField(max_length=20, choices=STATUS, default='running')
    jobs_found = models.PositiveIntegerField(default=0)
    jobs_applied = models.PositiveIntegerField(default=0)
    jobs_failed = models.PositiveIntegerField(default=0)
    
    # Current job
    current_job = models.ForeignKey(
        'job_finder.JobListing', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True
    )
    current_step = models.CharField(max_length=100, blank=True)
    
    # Timing
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)
    
    # Results
    error_log = models.TextField(blank=True)
    success_log = models.JSONField(default=list)
    
    class Meta:
        db_table = 'automation_sessions'
        ordering = ['-started_at']
    
    def __str__(self):
        return f"Session: {self.name} ({self.status})"
    
    def save(self, *args, **kwargs):
        if not self.session_id:
            self.session_id = f"SES-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)


class AutomationLog(models.Model):
    """
    Detailed automation logs
    """
    LEVELS = [
        ('debug', 'Debug'),
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('error', 'Error'),
        ('critical', 'Critical'),
    ]
    
    session = models.ForeignKey(
        AutomationSession, 
        on_delete=models.CASCADE, 
        related_name='logs'
    )
    level = models.CharField(max_length=10, choices=LEVELS, default='info')
    message = models.TextField()
    
    # Context
    job = models.ForeignKey(
        'job_finder.JobListing', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True
    )
    step = models.CharField(max_length=100, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'automation_logs'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"[{self.level}] {self.message[:50]}"


class Interview(models.Model):
    """
    Interview scheduling and tracking
    """
    STAGES = [
        ('screening', 'Screening'),
        ('technical', 'Technical'),
        ('manager', 'Manager'),
        ('hr', 'HR'),
        ('final', 'Final'),
    ]
    
    MODES = [
        ('phone', 'Phone'),
        ('video', 'Video Call'),
        ('onsite', 'On-site'),
        ('assignment', 'Assignment'),
    ]
    
    STATUS = [
        ('scheduled', 'Scheduled'),
        ('confirmed', 'Confirmed'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('rescheduled', 'Rescheduled'),
        ('no_show', 'No Show'),
    ]
    
    application = models.ForeignKey(
        JobApplication, 
        on_delete=models.CASCADE, 
        related_name='interviews'
    )
    
    stage = models.CharField(max_length=20, choices=STAGES)
    round_number = models.PositiveIntegerField(default=1)
    mode = models.CharField(max_length=20, choices=MODES)
    
    scheduled_date = models.DateField()
    scheduled_time = models.TimeField()
    duration_minutes = models.PositiveIntegerField(default=60)
    
    # Interviewer details
    interviewer_name = models.CharField(max_length=200, blank=True)
    interviewer_email = models.EmailField(blank=True)
    meeting_link = models.URLField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS, default='scheduled')
    
    # Notes
    notes = models.TextField(blank=True)
    preparation_tips = models.TextField(blank=True)
    questions_to_ask = models.JSONField(default=list)
    
    # Reminders
    reminder_sent = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'interviews'
        ordering = ['scheduled_date', 'scheduled_time']
    
    def __str__(self):
        return f"{self.stage} - {self.application.job.title}"


class ApplicationStats(models.Model):
    """
    Aggregated application statistics
    """
    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='application_stats'
    )
    
    # Counts
    total_applications = models.PositiveIntegerField(default=0)
    successful_applications = models.PositiveIntegerField(default=0)
    pending_applications = models.PositiveIntegerField(default=0)
    rejected_applications = models.PositiveIntegerField(default=0)
    
    # Interview stats
    total_interviews = models.PositiveIntegerField(default=0)
    upcoming_interviews = models.PositiveIntegerField(default=0)
    completed_interviews = models.PositiveIntegerField(default=0)
    
    # Portal breakdown
    applications_by_portal = models.JSONField(default=dict)
    
    # Streaks
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_application_date = models.DateField(null=True, blank=True)
    
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'application_stats'
    
    def __str__(self):
        return f"Stats for {self.user.username}"
    
    def update_stats(self):
        """Recalculate all statistics"""
        from django.db.models import Count, Q
        
        applications = JobApplication.objects.filter(user=self.user)
        
        self.total_applications = applications.count()
        self.pending_applications = applications.filter(
            status__in=['draft', 'applying', 'applied', 'viewed', 'shortlisted']
        ).count()
        self.rejected_applications = applications.filter(status='rejected').count()
        self.successful_applications = applications.filter(
            status__in=['interview_scheduled', 'interviewing', 'offer']
        ).count()
        
        interviews = Interview.objects.filter(
            application__user=self.user
        )
        self.total_interviews = interviews.count()
        self.upcoming_interviews = interviews.filter(
            status='scheduled',
            scheduled_date__gte=timezone.now().date()
        ).count()
        self.completed_interviews = interviews.filter(status='completed').count()
        
        # Portal breakdown
        portal_counts = applications.values(
            'portal_credential__portal__name'
        ).annotate(count=Count('id'))
        self.applications_by_portal = {
            item['portal_credential__portal__name'] or 'Direct': item['count']
            for item in portal_counts
        }
        
        self.save()
