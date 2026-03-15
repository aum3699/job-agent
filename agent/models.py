"""
Agent Models
AI Agent configuration and run history models
"""
import uuid
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class AgentConfig(models.Model):
    """
    User's AI Agent configuration settings
    """
    SCHEDULE_CHOICES = [
        ('manual', 'Manual'),
        ('hourly', 'Hourly'),
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
    ]
    
    STATUS_CHOICES = [
        ('idle', 'Idle'),
        ('searching', 'Searching'),
        ('applying', 'Applying'),
        ('paused', 'Paused'),
        ('error', 'Error'),
    ]
    
    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='agent_config'
    )
    
    # Agent settings
    is_enabled = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='idle')
    
    # Search configuration
    keywords = models.CharField(max_length=500, blank=True, help_text="Job search keywords")
    locations = models.CharField(max_length=500, blank=True, help_text="Job locations")
    job_types = models.JSONField(default=list, help_text="Job types to search")
    remote_only = models.BooleanField(default=False)
    
    # Experience and salary filters
    experience_min = models.PositiveIntegerField(null=True, blank=True)
    experience_max = models.PositiveIntegerField(null=True, blank=True)
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    
    # Application limits
    max_applications_per_run = models.PositiveIntegerField(default=10)
    max_applications_per_day = models.PositiveIntegerField(default=20)
    
    # Scheduling
    schedule = models.CharField(max_length=20, choices=SCHEDULE_CHOICES, default='manual')
    run_time = models.TimeField(null=True, blank=True, help_text="Time of day to run")
    
    # Portal preferences
    preferred_portals = models.JSONField(default=list)
    exclude_portals = models.JSONField(default=list)
    
    # Strategy settings
    prioritize_easy_apply = models.BooleanField(default=True)
    min_match_score = models.PositiveIntegerField(default=60, help_text="Minimum match score (0-100)")
    skip_applied_companies = models.BooleanField(default=True)
    
    # Rate limiting
    delay_between_applications = models.PositiveIntegerField(
        default=30, 
        help_text="Seconds between applications"
    )
    max_applications_per_portal = models.PositiveIntegerField(
        default=5,
        help_text="Max applications per portal per day"
    )
    
    # Business hours
    apply_during_business_hours = models.BooleanField(
        default=True,
        help_text="Only apply during business hours (9 AM - 6 PM)"
    )
    business_hours_start = models.TimeField(default=lambda: timezone.datetime.strptime('09:00', '%H:%M').time())
    business_hours_end = models.TimeField(default=lambda: timezone.datetime.strptime('18:00', '%H:%M').time())
    
    # Statistics
    total_runs = models.PositiveIntegerField(default=0)
    total_applications = models.PositiveIntegerField(default=0)
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_run = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'agent_configs'
        verbose_name = 'Agent Configuration'
        verbose_name_plural = 'Agent Configurations'
    
    def __str__(self):
        return f"Agent Config - {self.user.username} ({self.status})"
    
    @property
    def is_running(self):
        return self.status in ['searching', 'applying']
    
    def can_apply_now(self):
        """Check if agent can apply now (business hours check)"""
        if not self.apply_during_business_hours:
            return True
        
        now = timezone.now()
        current_time = now.time()
        
        return self.business_hours_start <= current_time <= self.business_hours_end
    
    def get_applications_today(self):
        """Get number of applications today"""
        from auto_apply.models import JobApplication
        today = timezone.now().date()
        return JobApplication.objects.filter(
            user=self.user,
            applied_at__date=today
        ).count()
    
    def get_applications_to_portal_today(self, portal_name):
        """Get applications to a specific portal today"""
        from auto_apply.models import JobApplication
        today = timezone.now().date()
        return JobApplication.objects.filter(
            user=self.user,
            portal_credential__portal__name=portal_name,
            applied_at__date=today
        ).count()


class AgentRun(models.Model):
    """
    History of agent runs with results
    """
    STATUS_CHOICES = [
        ('started', 'Started'),
        ('searching', 'Searching Jobs'),
        ('filtering', 'Filtering & Ranking'),
        ('applying', 'Applying to Jobs'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    ]
    
    run_id = models.CharField(max_length=50, unique=True, blank=True)
    agent_config = models.ForeignKey(
        AgentConfig, 
        on_delete=models.CASCADE, 
        related_name='runs'
    )
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='started')
    
    # Search parameters used
    keywords = models.CharField(max_length=500)
    location = models.CharField(max_length=500, blank=True)
    
    # Results
    jobs_found = models.PositiveIntegerField(default=0)
    jobs_filtered = models.PositiveIntegerField(default=0)
    jobs_applied = models.PositiveIntegerField(default=0)
    jobs_failed = models.PositiveIntegerField(default=0)
    jobs_skipped = models.PositiveIntegerField(default=0)
    
    # Applications made (stored as JSON)
    applications_made = models.JSONField(default=list)
    
    # Errors
    errors = models.JSONField(default=list)
    
    # Timing
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    
    class Meta:
        db_table = 'agent_runs'
        ordering = ['-started_at']
        verbose_name = 'Agent Run'
        verbose_name_plural = 'Agent Runs'
    
    def __str__(self):
        return f"Run {self.run_id} - {self.status}"
    
    def save(self, *args, **kwargs):
        if not self.run_id:
            self.run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
        
        if self.completed_at and self.started_at:
            self.duration_seconds = int((self.completed_at - self.started_at).total_seconds())
        
        super().save(*args, **kwargs)
    
    @property
    def duration_formatted(self):
        """Return formatted duration"""
        if self.duration_seconds < 60:
            return f"{self.duration_seconds}s"
        elif self.duration_seconds < 3600:
            return f"{self.duration_seconds // 60}m {self.duration_seconds % 60}s"
        else:
            hours = self.duration_seconds // 3600
            minutes = (self.duration_seconds % 3600) // 60
            return f"{hours}h {minutes}m"
    
    def complete(self, status='completed'):
        """Mark run as completed"""
        self.status = status
        self.completed_at = timezone.now()
        self.save()
    
    def add_error(self, error_message, job_title=None):
        """Add an error to the run"""
        error = {
            'message': error_message,
            'job_title': job_title,
            'timestamp': timezone.now().isoformat()
        }
        errors = self.errors or []
        errors.append(error)
        self.errors = errors
        self.save()


class AgentLog(models.Model):
    """
    Detailed logs for agent operations
    """
    LEVEL_CHOICES = [
        ('debug', 'Debug'),
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('error', 'Error'),
    ]
    
    agent_config = models.ForeignKey(
        AgentConfig,
        on_delete=models.CASCADE,
        related_name='logs'
    )
    agent_run = models.ForeignKey(
        AgentRun,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='logs'
    )
    
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES, default='info')
    message = models.TextField()
    
    # Context
    step = models.CharField(max_length=100, blank=True)
    job_title = models.CharField(max_length=300, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'agent_logs'
        ordering = ['-created_at']
        verbose_name = 'Agent Log'
        verbose_name_plural = 'Agent Logs'
    
    def __str__(self):
        return f"[{self.level}] {self.message[:50]}"


class JobMatchScore(models.Model):
    """
    Cached job match scores for quick lookups
    """
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='job_match_scores'
    )
    job = models.ForeignKey(
        'job_finder.JobListing',
        on_delete=models.CASCADE,
        related_name='match_scores'
    )
    
    # Match details
    match_score = models.FloatField()
    matched_skills = models.JSONField(default=list)
    missing_skills = models.JSONField(default=list)
    
    # Rank factors
    freshness_score = models.FloatField(default=0)
    ease_apply_score = models.FloatField(default=0)
    final_score = models.FloatField()
    
    # Status
    is_applied = models.BooleanField(default=False)
    applied_at = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_match_scores'
        unique_together = ['user', 'job']
        ordering = ['-final_score']
    
    def __str__(self):
        return f"{self.user.username} - {self.job.title} ({self.final_score:.1f}%)"
