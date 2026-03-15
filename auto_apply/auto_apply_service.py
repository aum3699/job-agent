"""
Auto Apply Service
Real Selenium-based automation for job applications across portals
"""
import time
import logging
import os
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from django.conf import settings
from django.utils import timezone
from django.contrib.auth.models import User

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service

from auto_apply.models import JobApplication, ApplicationTask, ApplicationTimeline
from auto_apply.automation import (
    LinkedInAutomation,
    NaukriAutomation,
    BasePortalAutomation,
    AutomationResult,
    PortalType,
)
from profile_mgr.models import UserProfile, Skill, Education, WorkExperience
from portal_mgr.models import PortalCredential, JobPortal
from job_finder.models import JobListing
from job_finder.ai_services import CoverLetterGenerator
from job_finder.ai_integration import CoverLetterService

logger = logging.getLogger(__name__)


class ApplicationStatus(Enum):
    """Application status codes"""
    SUCCESS = 'success'
    FAILED = 'failed'
    REQUIRES_HUMAN = 'requires_human'
    RATE_LIMITED = 'rate_limited'


@dataclass
class ApplicationResult:
    """Result of an application attempt"""
    status: ApplicationStatus
    message: str
    application_id: Optional[str] = None
    requires_human: bool = False
    human_action_needed: Optional[str] = None
    screenshot_path: Optional[str] = None


@dataclass
class UserProfileData:
    """User profile data for applications"""
    full_name: str
    email: str
    phone: str
    location: str
    resume_path: str
    resume_text: str
    headline: str
    summary: str
    years_of_experience: int
    skills: List[str]
    education: List[Dict]
    experience: List[Dict]


class AutoApplyService:
    """
    Service for automatically applying to jobs using Selenium
    """
    
    # Rate limiting
    MIN_DELAY_BETWEEN_APPLICATIONS = 30  # seconds
    MAX_APPLICATIONS_PER_HOUR = 10
    
    def __init__(self, user: User, headless: bool = True):
        self.user = user
        self.headless = headless
        self.profile_data = None
        self.driver = None
        self.current_portal = None
        self.cover_letter_generator = CoverLetterGenerator()
        self.cover_letter_service = CoverLetterService()
        
    def get_profile_data(self) -> UserProfileData:
        """Extract user's profile data for applications"""
        profile = self.user.profile
        
        # Get skills
        skills = list(profile.skills.values_list('name', flat=True))
        
        # Get education
        education = list(profile.educations.values(
            'degree', 'field_of_study', 'institution', 'start_date', 'end_date'
        ))
        
        # Get experience
        experience = list(profile.experiences.values(
            'company_name', 'job_title', 'location', 'start_date', 'end_date', 'description'
        ))
        
        # Get resume path
        resume_path = ''
        if profile.resume:
            resume_path = profile.resume.path
        
        return UserProfileData(
            full_name=profile.full_name,
            email=self.user.email,
            phone=profile.phone or '',
            location=profile.location or '',
            resume_path=resume_path,
            resume_text=profile.resume_text or '',
            headline=profile.headline or '',
            summary=profile.summary or '',
            years_of_experience=profile.years_of_experience or 0,
            skills=skills,
            education=education,
            experience=experience
        )
    
    def setup_driver(self):
        """Setup Chrome WebDriver with anti-detection measures"""
        options = Options()
        
        if self.headless:
            options.add_argument('--headless')
        
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--disable-blink-features=AutomationControlled')
        
        # Anti-detection
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        
        # User agent
        options.add_argument(
            '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        
        try:
            from webdriver_manager.chrome import ChromeDriverManager
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=options)
        except Exception as e:
            logger.warning(f"Failed to use webdriver_manager: {e}")
            self.driver = webdriver.Chrome(options=options)
        
        # Execute stealth scripts
        self.driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self.driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
            'source': '''
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                })
            '''
        })
        
        return self.driver
    
    def close_driver(self):
        """Close the WebDriver"""
        if self.driver:
            self.driver.quit()
            self.driver = None
    
    def login_to_portal(self, portal_credential: PortalCredential) -> Tuple[bool, str]:
        """Login to a job portal using stored credentials"""
        portal_type = portal_credential.portal.portal_type
        username = portal_credential.username
        password = portal_credential.get_password()
        
        if not username or not password:
            return False, "Missing credentials"
        
        if not self.driver:
            self.setup_driver()
        
        try:
            if portal_type == 'linkedin':
                return self._login_linkedin(username, password)
            elif portal_type == 'naukri':
                return self._login_naukri(username, password)
            elif portal_type == 'indeed':
                return self._login_indeed(username, password)
            else:
                return False, f"Unsupported portal: {portal_type}"
        except Exception as e:
            logger.error(f"Portal login error: {e}")
            return False, str(e)
    
    def _login_linkedin(self, username: str, password: str) -> Tuple[bool, str]:
        """Login to LinkedIn"""
        try:
            self.driver.get("https://www.linkedin.com/login")
            time.sleep(2)
            
            # Enter username
            username_field = self.driver.find_element(By.ID, "username")
            username_field.clear()
            username_field.send_keys(username)
            
            # Enter password
            password_field = self.driver.find_element(By.ID, "password")
            password_field.clear()
            password_field.send_keys(password)
            
            # Click login
            login_button = self.driver.find_element(
                By.CSS_SELECTOR, "button[type='submit']"
            )
            login_button.click()
            
            time.sleep(5)
            
            # Check if login successful
            if "feed" in self.driver.current_url:
                self.current_portal = 'linkedin'
                return True, "Successfully logged in to LinkedIn"
            
            # Check for verification
            if "verification" in self.driver.page_source.lower():
                return False, "LinkedIn requires verification code"
            
            return False, "Login failed"
            
        except Exception as e:
            logger.error(f"LinkedIn login error: {e}")
            return False, str(e)
    
    def _login_naukri(self, username: str, password: str) -> Tuple[bool, str]:
        """Login to Naukri"""
        try:
            self.driver.get("https://www.naukri.com/nlogin/login")
            time.sleep(2)
            
            # Enter username
            username_field = self.driver.find_element(By.ID, "usernameField")
            username_field.clear()
            username_field.send_keys(username)
            
            # Click continue
            continue_btn = self.driver.find_element(By.ID, "loginFormSubmit")
            continue_btn.click()
            
            time.sleep(2)
            
            # Enter password
            password_field = self.driver.find_element(By.ID, "passwordField")
            password_field.clear()
            password_field.send_keys(password)
            
            # Click login
            login_btn = self.driver.find_element(By.CSS_SELECTOR, ".loginButton")
            login_btn.click()
            
            time.sleep(5)
            
            # Check login success
            if "profile" in self.driver.current_url or "home" in self.driver.current_url:
                self.current_portal = 'naukri'
                return True, "Successfully logged in to Naukri"
            
            return False, "Login failed"
            
        except Exception as e:
            logger.error(f"Naukri login error: {e}")
            return False, str(e)
    
    def _login_indeed(self, username: str, password: str) -> Tuple[bool, str]:
        """Login to Indeed"""
        try:
            self.driver.get("https://secure.indeed.com/auth")
            time.sleep(2)
            
            # Enter email
            email_field = self.driver.find_element(By.ID, "email-or-phone")
            email_field.clear()
            email_field.send_keys(username)
            
            # Click continue
            continue_btn = self.driver.find_element(By.ID, "login-submit")
            continue_btn.click()
            
            time.sleep(2)
            
            # Enter password
            password_field = self.driver.find_element(By.ID, "password-input")
            password_field.clear()
            password_field.send_keys(password)
            
            # Submit
            login_btn = self.driver.find_element(By.ID, "login-submit")
            login_btn.click()
            
            time.sleep(5)
            
            # Check if logged in
            if "indeed.com" in self.driver.current_url and "login" not in self.driver.current_url:
                self.current_portal = 'indeed'
                return True, "Successfully logged in to Indeed"
            
            return False, "Login failed"
            
        except Exception as e:
            logger.error(f"Indeed login error: {e}")
            return False, str(e)
    
    def apply_to_job(
        self,
        job: JobListing,
        portal_credential: PortalCredential
    ) -> ApplicationResult:
        """
        Apply to a specific job through the appropriate portal
        """
        # Get profile data if not cached
        if not self.profile_data:
            self.profile_data = self.get_profile_data()
        
        # Ensure driver is set up
        if not self.driver:
            self.setup_driver()
        
        # Login to portal if not already logged in
        if self.current_portal != portal_credential.portal.portal_type:
            success, message = self.login_to_portal(portal_credential)
            if not success:
                return ApplicationResult(
                    status=ApplicationStatus.FAILED,
                    message=f"Login failed: {message}"
                )
        
        # Apply based on portal type
        portal_type = portal_credential.portal.portal_type
        
        try:
            if portal_type == 'linkedin':
                return self._apply_linkedin(job)
            elif portal_type == 'naukri':
                return self._apply_naukri(job)
            elif portal_type == 'indeed':
                return self._apply_indeed(job)
            else:
                return ApplicationResult(
                    status=ApplicationStatus.FAILED,
                    message=f"Unsupported portal: {portal_type}"
                )
        except Exception as e:
            logger.error(f"Application error: {e}")
            return ApplicationResult(
                status=ApplicationStatus.FAILED,
                message=str(e)
            )
    
    def _apply_linkedin(self, job: JobListing) -> ApplicationResult:
        """Apply to a job on LinkedIn"""
        try:
            # Navigate to job page
            self.driver.get(job.apply_url)
            time.sleep(3)
            
            # Find and click Easy Apply button
            try:
                easy_apply_btn = WebDriverWait(self.driver, 10).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, ".jobs-apply-button"))
                )
                easy_apply_btn.click()
                time.sleep(2)
            except Exception:
                return ApplicationResult(
                    status=ApplicationStatus.FAILED,
                    message="Could not find Easy Apply button"
                )
            
            # Step 1: Fill phone number
            try:
                phone_input = self.driver.find_element(
                    By.CSS_SELECTOR, "input[name='phoneNumber']"
                )
                phone_input.clear()
                phone_input.send_keys(self.profile_data.phone)
            except Exception:
                pass  # Phone might not be required
            
            # Step 2: Upload resume if needed
            try:
                # Check if resume upload is available
                resume_upload = self.driver.find_element(
                    By.CSS_SELECTOR, "input[type='file']"
                )
                if self.profile_data.resume_path and os.path.exists(self.profile_data.resume_path):
                    resume_upload.send_keys(self.profile_data.resume_path)
                time.sleep(1)
            except Exception:
                pass  # Resume might be pre-filled
            
            # Step 3: Handle additional questions (click through)
            try:
                # Click next/continue buttons if present
                next_buttons = self.driver.find_elements(
                    By.CSS_SELECTOR, "button[aria-label='Continue']"
                )
                for btn in next_buttons:
                    btn.click()
                    time.sleep(1)
            except Exception:
                pass
            
            # Step 4: Review and submit
            try:
                submit_btn = self.driver.find_element(
                    By.CSS_SELECTOR, "button[aria-label='Submit application']"
                )
                submit_btn.click()
                time.sleep(3)
                
                # Check for success confirmation
                if "application submitted" in self.driver.page_source.lower() or \
                   "successfully" in self.driver.page_source.lower():
                    
                    # Create application record
                    application = JobApplication.objects.create(
                        user=self.user,
                        job=job,
                        portal_credential=portal_credential,
                        status='applied',
                        applied_at=timezone.now()
                    )
                    
                    # Add timeline event
                    ApplicationTimeline.objects.create(
                        application=application,
                        event_type='applied',
                        description=f'Applied via LinkedIn Easy Apply',
                        new_status='applied'
                    )
                    
                    return ApplicationResult(
                        status=ApplicationStatus.SUCCESS,
                        message="Successfully applied to job",
                        application_id=application.application_id
                    )
            except Exception as e:
                # Might need additional steps
                return ApplicationResult(
                    status=ApplicationStatus.REQUIRES_HUMAN,
                    message="Application has additional steps",
                    requires_human=True,
                    human_action_needed="Complete the remaining application steps manually"
                )
            
            return ApplicationResult(
                status=ApplicationStatus.FAILED,
                message="Could not complete application"
            )
            
        except Exception as e:
            logger.error(f"LinkedIn apply error: {e}")
            return ApplicationResult(
                status=ApplicationStatus.FAILED,
                message=str(e)
            )
    
    def _apply_naukri(self, job: JobListing) -> ApplicationResult:
        """Apply to a job on Naukri"""
        try:
            # Navigate to job page
            self.driver.get(job.apply_url)
            time.sleep(3)
            
            # Click Apply button
            try:
                apply_btn = WebDriverWait(self.driver, 10).until(
                    EC.element_to_be_clickable(
                        (By.CSS_SELECTOR, ".apply-button, .apply-button-or-link, button.apply")
                    )
                )
                apply_btn.click()
                time.sleep(2)
            except Exception:
                return ApplicationResult(
                    status=ApplicationStatus.FAILED,
                    message="Could not find Apply button"
                )
            
            # Fill application form if it appears in a new tab/window
            windows = self.driver.window_handles
            if len(windows) > 1:
                self.driver.switch_to.window(windows[-1])
                time.sleep(2)
            
            # Try to fill form fields
            try:
                # Name
                name_input = self.driver.find_element(By.ID, "name")
                name_input.clear()
                name_input.send_keys(self.profile_data.full_name)
            except Exception:
                pass
            
            try:
                # Email
                email_input = self.driver.find_element(By.ID, "email")
                email_input.clear()
                email_input.send_keys(self.profile_data.email)
            except Exception:
                pass
            
            try:
                # Phone
                phone_input = self.driver.find_element(By.ID, "phone")
                phone_input.clear()
                phone_input.send_keys(self.profile_data.phone)
            except Exception:
                pass
            
            try:
                # Resume upload
                resume_upload = self.driver.find_element(
                    By.CSS_SELECTOR, "input[type='file']"
                )
                if self.profile_data.resume_path and os.path.exists(self.profile_data.resume_path):
                    resume_upload.send_keys(self.profile_data.resume_path)
            except Exception:
                pass
            
            # Submit
            try:
                submit_btn = self.driver.find_element(
                    By.CSS_SELECTOR, "button.submit-button, button[type='submit']"
                )
                submit_btn.click()
                time.sleep(3)
                
                # Create application record
                application = JobApplication.objects.create(
                    user=self.user,
                    job=job,
                    portal_credential=portal_credential,
                    status='applied',
                    applied_at=timezone.now()
                )
                
                # Add timeline event
                ApplicationTimeline.objects.create(
                    application=application,
                    event_type='applied',
                    description=f'Applied via Naukri',
                    new_status='applied'
                )
                
                # Switch back to original window
                if len(windows) > 1:
                    self.driver.switch_to.window(windows[0])
                
                return ApplicationResult(
                    status=ApplicationStatus.SUCCESS,
                    message="Successfully applied to job",
                    application_id=application.application_id
                )
            except Exception as e:
                if len(windows) > 1:
                    self.driver.switch_to.window(windows[0])
                return ApplicationResult(
                    status=ApplicationStatus.REQUIRES_HUMAN,
                    message="Application form needs manual completion",
                    requires_human=True,
                    human_action_needed="Complete the application form manually"
                )
            
        except Exception as e:
            logger.error(f"Naukri apply error: {e}")
            return ApplicationResult(
                status=ApplicationStatus.FAILED,
                message=str(e)
            )
    
    def _apply_indeed(self, job: JobListing) -> ApplicationResult:
        """Apply to a job on Indeed"""
        try:
            # Navigate to job page
            self.driver.get(job.apply_url)
            time.sleep(3)
            
            # Click Apply button
            try:
                apply_btn = WebDriverWait(self.driver, 10).until(
                    EC.element_to_be_clickable(
                        (By.CSS_SELECTOR, ".ia-IndeedApplyButton, .indeed-apply-button, button[data-testid='apply-button']")
                    )
                )
                apply_btn.click()
                time.sleep(2)
            except Exception:
                # Try alternative selectors
                try:
                    apply_link = self.driver.find_element(
                        By.XPATH, "//a[contains(text(),'Apply')] | //button[contains(text(),'Apply')]"
                    )
                    apply_link.click()
                    time.sleep(2)
                except Exception:
                    return ApplicationResult(
                        status=ApplicationStatus.FAILED,
                        message="Could not find Apply button"
                    )
            
            # Handle new window
            windows = self.driver.window_handles
            if len(windows) > 1:
                self.driver.switch_to.window(windows[-1])
                time.sleep(2)
            
            # Fill form fields
            try:
                # Name
                name_input = self.driver.find_element(By.ID, "input[name='name']") or \
                            self.driver.find_element(By.NAME, "name")
                name_input.clear()
                name_input.send_keys(self.profile_data.full_name)
            except Exception:
                pass
            
            try:
                # Email
                email_input = self.driver.find_element(By.ID, "input[name='email']") or \
                             self.driver.find_element(By.NAME, "email")
                email_input.clear()
                email_input.send_keys(self.profile_data.email)
            except Exception:
                pass
            
            try:
                # Phone
                phone_input = self.driver.find_element(By.ID, "input[name='phone']") or \
                             self.driver.find_element(By.NAME, "phone")
                phone_input.clear()
                phone_input.send_keys(self.profile_data.phone)
            except Exception:
                pass
            
            try:
                # Resume upload
                resume_upload = self.driver.find_element(
                    By.CSS_SELECTOR, "input[type='file']"
                )
                if self.profile_data.resume_path and os.path.exists(self.profile_data.resume_path):
                    resume_upload.send_keys(self.profile_data.resume_path)
            except Exception:
                pass
            
            # Submit
            try:
                submit_btn = self.driver.find_element(
                    By.CSS_SELECTOR, "button[type='submit'], button.submit-button"
                )
                submit_btn.click()
                time.sleep(3)
                
                # Create application record
                application = JobApplication.objects.create(
                    user=self.user,
                    job=job,
                    portal_credential=portal_credential,
                    status='applied',
                    applied_at=timezone.now()
                )
                
                # Add timeline event
                ApplicationTimeline.objects.create(
                    application=application,
                    event_type='applied',
                    description=f'Applied via Indeed',
                    new_status='applied'
                )
                
                # Switch back to original window
                if len(windows) > 1:
                    self.driver.switch_to.window(windows[0])
                
                return ApplicationResult(
                    status=ApplicationStatus.SUCCESS,
                    message="Successfully applied to job",
                    application_id=application.application_id
                )
            except Exception:
                if len(windows) > 1:
                    self.driver.switch_to.window(windows[0])
                return ApplicationResult(
                    status=ApplicationStatus.REQUIRES_HUMAN,
                    message="Application form needs manual completion",
                    requires_human=True,
                    human_action_needed="Complete the application form manually"
                )
            
        except Exception as e:
            logger.error(f"Indeed apply error: {e}")
            return ApplicationResult(
                status=ApplicationStatus.FAILED,
                message=str(e)
            )
    
    def generate_cover_letter(self, job: JobListing) -> str:
        """Generate a cover letter for the job using AI integration"""
        # Use the new CoverLetterService for more personalized letters
        try:
            return self.cover_letter_service.generate_cover_letter(
                user=self.user,
                job=job
            )
        except Exception as e:
            # Fallback to the original generator if service fails
            logger.warning(f"CoverLetterService failed, using fallback: {e}")
            return self._generate_cover_letter_fallback(job)
    
    def _generate_cover_letter_fallback(self, job: JobListing) -> str:
        """Fallback cover letter generation"""
        # Determine template type based on experience
        if self.profile_data.years_of_experience < 1:
            template_type = 'fresher'
        elif any('tech' in skill.lower() or 'developer' in skill.lower() 
                 for skill in self.profile_data.skills):
            template_type = 'tech'
        else:
            template_type = 'general'
        
        # Get highest education
        education = ''
        if self.profile_data.education:
            edu = self.profile_data.education[0]
            education = edu.get('field_of_study', '')
        
        return self.cover_letter_generator.generate(
            job_title=job.title,
            company=job.company,
            skills=self.profile_data.skills,
            experience_years=self.profile_data.years_of_experience,
            education=education,
            template_type=template_type
        )
    
    def auto_apply_jobs(
        self,
        max_applications: int = 10
    ) -> Dict:
        """
        Automatically apply to multiple matching jobs
        
        Returns:
            Dict with results summary
        """
        # Get profile data
        self.profile_data = self.get_profile_data()
        
        if not self.profile_data.resume_path:
            return {
                'success': False,
                'message': 'No resume uploaded',
                'applied': 0,
                'failed': 0,
                'results': []
            }
        
        # Get active portal credentials
        credentials = PortalCredential.objects.filter(
            user=self.user,
            is_active=True,
            status='verified'
        ).select_related('portal')
        
        if not credentials:
            return {
                'success': False,
                'message': 'No verified portal connections',
                'applied': 0,
                'failed': 0,
                'results': []
            }
        
        # Find matching jobs (not yet applied)
        applied_job_ids = JobApplication.objects.filter(
            user=self.user
        ).values_list('job_id', flat=True)
        
        matching_jobs = JobListing.objects.filter(
            status='active',
            is_fake=False
        ).exclude(
            id__in=applied_job_ids
        ).select_related('portal')[:max_applications]
        
        if not matching_jobs:
            return {
                'success': True,
                'message': 'No matching jobs found',
                'applied': 0,
                'failed': 0,
                'results': []
            }
        
        # Setup driver
        self.setup_driver()
        
        applied_count = 0
        failed_count = 0
        results = []
        
        # Process each job
        for job in matching_jobs:
            # Find appropriate credential for this job's portal
            portal_type = job.portal.portal_type if job.portal else None
            credential = None
            
            if portal_type:
                credential = credentials.filter(portal__portal_type=portal_type).first()
            
            if not credential:
                # Try any available credential
                credential = credentials.first()
            
            if not credential:
                continue
            
            # Apply to job
            result = self.apply_to_job(job, credential)
            
            results.append({
                'job_id': job.id,
                'job_title': job.title,
                'company': job.company,
                'status': result.status.value,
                'message': result.message,
                'application_id': result.application_id
            })
            
            if result.status == ApplicationStatus.SUCCESS:
                applied_count += 1
            else:
                failed_count += 1
            
            # Rate limiting - delay between applications
            time.sleep(self.MIN_DELAY_BETWEEN_APPLICATIONS)
        
        # Close driver
        self.close_driver()
        
        return {
            'success': True,
            'message': f'Applied to {applied_count} jobs',
            'applied': applied_count,
            'failed': failed_count,
            'results': results
        }


def run_auto_apply(user: User, max_applications: int = 10) -> Dict:
    """
    Helper function to run auto-apply for a user
    """
    service = AutoApplyService(user)
    return service.auto_apply_jobs(max_applications)
