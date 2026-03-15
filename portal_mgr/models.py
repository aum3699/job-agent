"""
Portal Connector Module
Handles job portal connections, credentials, and sessions
"""
import os
import uuid
import json
import base64
from datetime import timedelta
from django.db import models
from django.conf import settings
from django.contrib.auth.models import User
from django.utils import timezone
from cryptography.fernet import Fernet


class JobPortal(models.Model):
    """
    Job portal configuration
    """
    PORTAL_TYPES = [
        ('linkedin', 'LinkedIn'),
        ('naukri', 'Naukri'),
        ('indeed', 'Indeed'),
        ('monster', 'Monster'),
        ('shine', 'Shine'),
        ('timesjobs', 'TimesJobs'),
        ('amazon', 'Amazon Careers'),
        ('flipkart', 'Flipkart Careers'),
        ('wipro', 'Wipro Careers'),
        ('infosys', 'Infosys Careers'),
        ('tcs', 'TCS Careers'),
        ('other', 'Other'),
    ]
    
    PORTAL_STATUS = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('maintenance', 'Under Maintenance'),
        ('blocked', 'Blocked'),
    ]
    
    name = models.CharField(max_length=100, unique=True)
    portal_type = models.CharField(max_length=20, choices=PORTAL_TYPES)
    website_url = models.URLField()
    logo = models.ImageField(upload_to='portal_logos/', blank=True, null=True)
    description = models.TextField(blank=True)
    
    # Configuration
    requires_login = models.BooleanField(default=True)
    supports_easy_apply = models.BooleanField(default=False)
    requires_otp = models.BooleanField(default=False)
    requires_captcha = models.BooleanField(default=False)
    rate_limit_per_hour = models.PositiveIntegerField(default=10)
    
    # Status
    status = models.CharField(max_length=20, choices=PORTAL_STATUS, default='active')
    last_scraped = models.DateTimeField(null=True, blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'job_portals'
        ordering = ['name']
        verbose_name_plural = 'Job Portals'
    
    def __str__(self):
        return self.name


class PortalCredential(models.Model):
    """
    Stores encrypted portal credentials for each user
    """
    AUTH_TYPES = [
        ('email', 'Email/Password'),
        ('phone', 'Phone/OTP'),
        ('api_key', 'API Key'),
        ('cookie', 'Session Cookie'),
    ]
    
    STATUS = [
        ('pending', 'Pending Verification'),
        ('verified', 'Verified'),
        ('expired', 'Expired'),
        ('failed', 'Failed'),
        ('blocked', 'Account Blocked'),
    ]
    
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='portal_credentials'
    )
    portal = models.ForeignKey(
        JobPortal, 
        on_delete=models.CASCADE, 
        related_name='credentials'
    )
    
    # Encrypted credentials
    username = models.CharField(max_length=200)
    password = models.TextField(blank=True)  # Will be encrypted
    auth_type = models.CharField(max_length=20, choices=AUTH_TYPES, default='email')
    
    # Session data
    session_cookie = models.TextField(blank=True)
    session_expires = models.DateTimeField(null=True, blank=True)
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    is_active = models.BooleanField(default=True)
    last_verified = models.DateTimeField(null=True, blank=True)
    last_used = models.DateTimeField(null=True, blank=True)
    
    # OTP handling
    requires_manual_otp = models.BooleanField(default=False)
    otp_pending = models.BooleanField(default=False)
    
    # Error tracking
    error_message = models.TextField(blank=True)
    failure_count = models.PositiveIntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'portal_credentials'
        unique_together = ['user', 'portal']
        ordering = ['-updated_at']
    
    def __str__(self):
        return f"{self.user.username} - {self.portal.name}"
    
    def set_password(self, password):
        """Encrypt and set password"""
        if password:
            # Generate key from settings secret
            key = settings.SECRET_KEY.encode()[:32]
            f = Fernet(base64.urlsafe_b64encode(key))
            self.password = f.encrypt(password.encode()).decode()
    
    def get_password(self):
        """Decrypt and return password"""
        if self.password:
            try:
                key = settings.SECRET_KEY.encode()[:32]
                f = Fernet(base64.urlsafe_b64encode(key))
                return f.decrypt(self.password.encode()).decode()
            except Exception:
                return None
        return None
    
    def set_session(self, cookie_dict):
        """Store session cookie"""
        self.session_cookie = json.dumps(cookie_dict)
        self.session_expires = timezone.now() + timedelta(days=7)
    
    def get_session(self):
        """Retrieve session cookie"""
        if self.session_cookie:
            try:
                return json.loads(self.session_cookie)
            except Exception:
                return None
        return None
    
    @property
    def is_session_valid(self):
        """Check if session is still valid"""
        if not self.session_expires:
            return False
        return timezone.now() < self.session_expires


class PortalRegistration(models.Model):
    """
    Tracks portal registration attempts
    """
    STATUS = [
        ('in_progress', 'In Progress'),
        ('awaiting_otp', 'Awaiting OTP'),
        ('awaiting_captcha', 'Awaiting Captcha'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    user = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='portal_registrations'
    )
    portal = models.ForeignKey(
        JobPortal, 
        on_delete=models.CASCADE, 
        related_name='registrations'
    )
    
    # Registration details
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    password = models.TextField(blank=True)
    
    # Progress
    status = models.CharField(max_length=20, choices=STATUS, default='in_progress')
    current_step = models.PositiveIntegerField(default=1)
    total_steps = models.PositiveIntegerField(default=3)
    
    # Verification
    otp_code = models.CharField(max_length=10, blank=True)
    otp_sent_at = models.DateTimeField(null=True, blank=True)
    captcha_token = models.TextField(blank=True)
    
    # Results
    is_success = models.BooleanField(default=False)
    error_message = models.TextField(blank=True)
    created_credentials = models.ForeignKey(
        PortalCredential, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='registration'
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'portal_registrations'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"Registration: {self.user.username} - {self.portal.name}"


class PortalSession(models.Model):
    """
    Active portal sessions for automation
    """
    credential = models.OneToOneField(
        PortalCredential, 
        on_delete=models.CASCADE, 
        related_name='session'
    )
    
    # Browser session data
    user_agent = models.CharField(max_length=500, blank=True)
    session_token = models.TextField(blank=True)
    
    # Timing
    started_at = models.DateTimeField(auto_now_add=True)
    last_activity = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()
    
    # Status
    is_active = models.BooleanField(default=True)
    is_busy = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'portal_sessions'
    
    def __str__(self):
        return f"Session: {self.credential.user.username} - {self.credential.portal.name}"


class CompanyCareerPage(models.Model):
    """
    Company career page URLs for direct applications
    """
    name = models.CharField(max_length=200)
    website = models.URLField()
    careers_url = models.URLField()
    logo = models.ImageField(upload_to='company_logos/', blank=True, null=True)
    
    # Company details
    industry = models.CharField(max_length=100, blank=True)
    company_size = models.CharField(max_length=50, blank=True)
    location = models.CharField(max_length=200, blank=True)
    
    # Tracking
    is_verified = models.BooleanField(default=False)
    last_scraped = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'company_career_pages'
        ordering = ['name']
    
    def __str__(self):
        return self.name
