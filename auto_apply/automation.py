"""
Automation Services for Auto Apply Module
Selenium-based browser automation for job applications
"""
import time
import json
import logging
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from django.conf import settings
from django.utils import timezone


logger = logging.getLogger(__name__)


class PortalType(Enum):
    """Supported job portals"""
    LINKEDIN = "linkedin"
    NAUKRI = "naukri"
    INDEED = "indeed"
    INTERNAL = "internal"  # Direct company career pages


@dataclass
class AutomationResult:
    """Result of an automation action"""
    success: bool
    message: str
    data: Optional[Dict] = None
    screenshot: Optional[str] = None
    requires_human: bool = False
    human_action_needed: Optional[str] = None


class BasePortalAutomation:
    """Base class for portal-specific automation"""
    
    def __init__(self, driver=None, headless: bool = True):
        self.driver = driver
        self.headless = headless
        self.is_logged_in = False
        self.session_cookies = None
    
    def setup_driver(self):
        """Setup Selenium WebDriver"""
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        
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
        
        try:
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=options)
        except Exception as e:
            logger.error(f"Failed to setup Chrome driver: {e}")
            # Try without webdriver_manager
            self.driver = webdriver.Chrome(options=options)
        
        # Execute stealth scripts
        self.driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        
        return self.driver
    
    def login(self, username: str, password: str) -> AutomationResult:
        """Login to portal - to be implemented by subclasses"""
        raise NotImplementedError
    
    def search_jobs(self, keywords: str, location: str = '', **kwargs) -> List[Dict]:
        """Search for jobs - to be implemented by subclasses"""
        raise NotImplementedError
    
    def apply_to_job(self, job_url: str, resume_path: str = '', **kwargs) -> AutomationResult:
        """Apply to a specific job - to be implemented by subclasses"""
        raise NotImplementedError
    
    def close(self):
        """Close the browser"""
        if self.driver:
            self.driver.quit()
    
    def save_cookies(self) -> Dict:
        """Save session cookies"""
        if self.driver:
            cookies = self.driver.get_cookies()
            self.session_cookies = json.dumps(cookies)
            return cookies
        return {}
    
    def load_cookies(self, cookies: List[Dict]):
        """Load session cookies"""
        if self.driver and cookies:
            for cookie in cookies:
                # Remove problematic fields
                cookie.pop('sameSite', None)
                try:
                    self.driver.add_cookie(cookie)
                except Exception as e:
                    logger.warning(f"Could not add cookie: {e}")


class LinkedInAutomation(BasePortalAutomation):
    """LinkedIn-specific automation"""
    
    LOGIN_URL = "https://www.linkedin.com/login"
    HOME_URL = "https://www.linkedin.com/feed/"
    
    def login(self, username: str, password: str) -> AutomationResult:
        """Login to LinkedIn"""
        try:
            if not self.driver:
                self.setup_driver()
            
            self.driver.get(self.LOGIN_URL)
            time.sleep(2)
            
            # Enter username
            username_field = self.driver.find_element("id", "username")
            username_field.clear()
            username_field.send_keys(username)
            
            # Enter password
            password_field = self.driver.find_element("id", "password")
            password_field.clear()
            password_field.send_keys(password)
            
            # Click login
            login_button = self.driver.find_element(
                "css selector", 
                "button[type='submit']"
            )
            login_button.click()
            
            time.sleep(5)  # Wait for redirect
            
            # Check if login successful
            if "feed" in self.driver.current_url:
                self.is_logged_in = True
                self.save_cookies()
                return AutomationResult(
                    success=True,
                    message="Successfully logged in to LinkedIn"
                )
            
            # Check for OTP requirement
            if "verification" in self.driver.page_source.lower():
                return AutomationResult(
                    success=False,
                    message="LinkedIn requires verification code",
                    requires_human=True,
                    human_action_needed="Enter the verification code sent to your email/phone"
                )
            
            return AutomationResult(
                success=False,
                message="Login failed - please check credentials"
            )
            
        except Exception as e:
            logger.error(f"LinkedIn login error: {e}")
            return AutomationResult(
                success=False,
                message=f"Login error: {str(e)}"
            )
    
    def search_jobs(
        self, 
        keywords: str, 
        location: str = '',
        experience_level: str = '',
        job_type: str = ''
    ) -> List[Dict]:
        """Search for jobs on LinkedIn"""
        if not self.is_logged_in:
            return []
        
        jobs = []
        
        try:
            # Build search URL
            base_url = "https://www.linkedin.com/jobs/search/"
            params = []
            
            if keywords:
                params.append(f"keywords={keywords.replace(' ', '%20')}")
            if location:
                params.append(f"location={location.replace(' ', '%20')}")
            if experience_level:
                params.append(f"f_E={experience_level}")
            if job_type:
                params.append(f"f_JT={job_type}")
            
            search_url = base_url + "&".join(params)
            self.driver.get(search_url)
            time.sleep(3)
            
            # Scroll to load more jobs
            for _ in range(3):
                self.driver.execute_script(
                    "window.scrollTo(0, document.body.scrollHeight);"
                )
                time.sleep(2)
            
            # Parse job cards
            job_cards = self.driver.find_elements(
                "css selector",
                ".job-card-container"
            )
            
            for card in job_cards[:20]:  # Limit to 20 jobs
                try:
                    job_data = {
                        'title': card.find_element(
                            "css selector", 
                            ".job-card-list__title"
                        ).text,
                        'company': card.find_element(
                            "css selector", 
                            ".job-card-container__company-name"
                        ).text,
                        'location': card.find_element(
                            "css selector", 
                            ".job-card-container__metadata-item"
                        ).text,
                        'url': card.find_element(
                            "css selector", 
                            ".job-card-list__title"
                        ).get_attribute('href'),
                        'portal': 'linkedin'
                    }
                    jobs.append(job_data)
                except Exception:
                    continue
            
        except Exception as e:
            logger.error(f"LinkedIn job search error: {e}")
        
        return jobs
    
    def apply_to_job(self, job_url: str, resume_path: str = '') -> AutomationResult:
        """Apply to a job on LinkedIn"""
        try:
            self.driver.get(job_url)
            time.sleep(2)
            
            # Find and click Easy Apply button
            easy_apply_btn = self.driver.find_element(
                "css selector",
                ".jobs-apply-button"
            )
            easy_apply_btn.click()
            time.sleep(2)
            
            # Handle multi-step application
            # Step 1: Phone number
            try:
                phone_input = self.driver.find_element(
                    "css selector",
                    "input[name='phoneNumber']"
                )
                # Phone would be filled from profile
            except Exception:
                pass
            
            # Step 2: Upload resume (if not pre-filled)
            try:
                resume_upload = self.driver.find_element(
                    "css selector",
                    "input[type='file']"
                )
                if resume_path:
                    resume_upload.send_keys(resume_path)
            except Exception:
                pass
            
            # Step 3: Review and submit
            try:
                submit_btn = self.driver.find_element(
                    "css selector",
                    "button[aria-label='Submit application']"
                )
                submit_btn.click()
                
                return AutomationResult(
                    success=True,
                    message="Successfully applied to job"
                )
            except Exception:
                # Might need additional steps
                return AutomationResult(
                    success=False,
                    message="Application form has additional steps",
                    requires_human=True,
                    human_action_needed="Complete the remaining application steps"
                )
                
        except Exception as e:
            logger.error(f"LinkedIn apply error: {e}")
            return AutomationResult(
                success=False,
                message=f"Application error: {str(e)}"
            )


class NaukriAutomation(BasePortalAutomation):
    """Naukri-specific automation"""
    
    LOGIN_URL = "https://www.naukri.com/nlogin/login"
    
    def login(self, username: str, password: str) -> AutomationResult:
        """Login to Naukri"""
        try:
            if not self.driver:
                self.setup_driver()
            
            self.driver.get(self.LOGIN_URL)
            time.sleep(2)
            
            # Enter username
            username_field = self.driver.find_element(
                "id", "usernameField"
            )
            username_field.clear()
            username_field.send_keys(username)
            
            # Click continue
            continue_btn = self.driver.find_element(
                "id", "loginFormSubmit"
            )
            continue_btn.click()
            
            time.sleep(2)
            
            # Enter password
            password_field = self.driver.find_element(
                "id", "passwordField"
            )
            password_field.clear()
            password_field.send_keys(password)
            
            # Click login
            login_btn = self.driver.find_element(
                "css selector",
                ".loginButton"
            )
            login_btn.click()
            
            time.sleep(5)
            
            # Check login success
            if "profile" in self.driver.current_url or "home" in self.driver.current_url:
                self.is_logged_in = True
                self.save_cookies()
                return AutomationResult(
                    success=True,
                    message="Successfully logged in to Naukri"
                )
            
            return AutomationResult(
                success=False,
                message="Login failed"
            )
            
        except Exception as e:
            logger.error(f"Naukri login error: {e}")
            return AutomationResult(
                success=False,
                message=f"Login error: {str(e)}"
            )


class AutomationManager:
    """Manages automation sessions and portal connections"""
    
    def __init__(self):
        self.drivers = {}
    
    def get_portal_driver(
        self, 
        portal_type: str, 
        headless: bool = True
    ) -> BasePortalAutomation:
        """Get the appropriate automation driver for a portal"""
        
        if portal_type == PortalType.LINKEDIN.value:
            return LinkedInAutomation(headless=headless)
        elif portal_type == PortalType.NAUKRI.value:
            return NaukriAutomation(headless=headless)
        else:
            return BasePortalAutomation(headless=headless)
    
    def create_application_session(
        self,
        user_id: int,
        portal_type: str,
        credentials: Dict
    ) -> Tuple[bool, str, Optional[BasePortalAutomation]]:
        """Create an automation session for a user"""
        
        driver = self.get_portal_driver(portal_type)
        
        # Attempt login
        result = driver.login(
            username=credentials.get('username', ''),
            password=credentials.get('password', '')
        )
        
        if result.success:
            self.drivers[user_id] = driver
            return True, "Session created", driver
        elif result.requires_human:
            return False, result.human_action_needed, None
        else:
            return False, result.message, None
    
    def close_session(self, user_id: int):
        """Close automation session for a user"""
        if user_id in self.drivers:
            self.drivers[user_id].close()
            del self.drivers[user_id]
    
    def apply_to_job(
        self,
        user_id: int,
        job_url: str,
        resume_path: str = ''
    ) -> AutomationResult:
        """Apply to a job using existing session"""
        
        if user_id not in self.drivers:
            return AutomationResult(
                success=False,
                message="No active session. Please login first."
            )
        
        driver = self.drivers[user_id]
        return driver.apply_to_job(job_url, resume_path)


# Singleton instance
automation_manager = AutomationManager()
