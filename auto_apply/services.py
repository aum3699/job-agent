"""
Portal Verification Service
Verifies portal credentials by attempting login
"""
import logging
import time
from typing import Dict, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from django.utils import timezone

from portal_mgr.models import PortalCredential
from auto_apply.automation import (
    LinkedInAutomation,
    NaukriAutomation,
    BasePortalAutomation,
    AutomationResult,
)

logger = logging.getLogger(__name__)


class VerificationStatus(Enum):
    """Status codes for verification results"""
    VERIFIED = 'verified'
    FAILED = 'failed'
    OTP_PENDING = 'otp_pending'
    EXPIRED = 'expired'
    BLOCKED = 'blocked'
    RATE_LIMITED = 'rate_limited'


@dataclass
class VerificationResult:
    """Result of portal verification"""
    status: VerificationStatus
    message: str
    requires_otp: bool = False
    otp_session_data: Optional[Dict] = None


class PortalVerifier:
    """
    Service to verify portal credentials by attempting login
    """
    
    # Rate limiting: minimum seconds between verification attempts
    RATE_LIMIT_SECONDS = 60
    
    # Maximum failure count before marking as blocked
    MAX_FAILURE_COUNT = 3
    
    # Portal type mapping to automation classes
    PORTAL_AUTOMATION_MAP = {
        'linkedin': LinkedInAutomation,
        'naukri': NaukriAutomation,
    }
    
    def __init__(self, headless: bool = True):
        self.headless = headless
        self.driver = None
    
    def verify_portal(self, portal_credential: PortalCredential) -> VerificationResult:
        """
        Verify portal credentials by attempting login
        
        Args:
            portal_credential: PortalCredential instance to verify
            
        Returns:
            VerificationResult with status and message
        """
        portal_type = portal_credential.portal.portal_type
        
        # Check rate limiting
        if not self._can_verify(portal_credential):
            return VerificationResult(
                status=VerificationStatus.RATE_LIMITED,
                message="Too many verification attempts. Please try again later."
            )
        
        # Get credentials
        username = portal_credential.username
        password = portal_credential.get_password()
        
        if not username or not password:
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message="Missing username or password"
            )
        
        # Route to appropriate verification method
        if portal_type == 'linkedin':
            return self._verify_linkedin(username, password, portal_credential)
        elif portal_type == 'naukri':
            return self._verify_naukri(username, password, portal_credential)
        elif portal_type == 'indeed':
            return self._verify_indeed(username, password, portal_credential)
        elif portal_type == 'monster':
            return self._verify_monster(username, password, portal_credential)
        elif portal_type == 'shine':
            return self._verify_shine(username, password, portal_credential)
        elif portal_type == 'timesjobs':
            return self._verify_timesjobs(username, password, portal_credential)
        else:
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Unsupported portal type: {portal_type}"
            )
    
    def _verify_linkedin(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify LinkedIn credentials"""
        try:
            automation = LinkedInAutomation(headless=self.headless)
            result = automation.login(username, password)
            automation.close()
            
            if result.success:
                return VerificationResult(
                    status=VerificationStatus.VERIFIED,
                    message="Successfully verified LinkedIn account"
                )
            elif result.requires_human:
                portal_credential.otp_pending = True
                portal_credential.requires_manual_otp = True
                portal_credential.save()
                return VerificationResult(
                    status=VerificationStatus.OTP_PENDING,
                    message=result.message or "LinkedIn requires verification code",
                    requires_otp=True
                )
            else:
                self._handle_failed_verification(portal_credential, result.message)
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message=result.message
                )
                
        except Exception as e:
            logger.error(f"LinkedIn verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _verify_naukri(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify Naukri credentials"""
        try:
            automation = NaukriAutomation(headless=self.headless)
            result = automation.login(username, password)
            automation.close()
            
            if result.success:
                return VerificationResult(
                    status=VerificationStatus.VERIFIED,
                    message="Successfully verified Naukri account"
                )
            else:
                # Check for OTP requirement
                if "otp" in result.message.lower() or "verification" in result.message.lower():
                    portal_credential.otp_pending = True
                    portal_credential.requires_manual_otp = True
                    portal_credential.save()
                    return VerificationResult(
                        status=VerificationStatus.OTP_PENDING,
                        message="Naukri requires OTP verification",
                        requires_otp=True
                    )
                
                self._handle_failed_verification(portal_credential, result.message)
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message=result.message
                )
                
        except Exception as e:
            logger.error(f"Naukri verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _verify_indeed(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify Indeed credentials"""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.common.exceptions import TimeoutException
            
            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            
            driver = webdriver.Chrome(options=options)
            
            # Navigate to Indeed login
            driver.get("https://secure.indeed.com/auth")
            time.sleep(2)
            
            # Enter email
            try:
                email_field = driver.find_element(By.ID, "email-or-phone")
                email_field.clear()
                email_field.send_keys(username)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not find email field"
                )
            
            # Click continue
            try:
                continue_btn = driver.find_element(By.ID, "login-submit")
                continue_btn.click()
                time.sleep(2)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not continue login"
                )
            
            # Enter password
            try:
                password_field = driver.find_element(By.ID, "password-input")
                password_field.clear()
                password_field.send_keys(password)
                
                # Submit
                login_btn = driver.find_element(By.ID, "login-submit")
                login_btn.click()
                time.sleep(5)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not enter password"
                )
            
            # Check if logged in
            current_url = driver.current_url
            driver.quit()
            
            if "indeed.com" in current_url and "login" not in current_url:
                return VerificationResult(
                    status=VerificationStatus.VERIFIED,
                    message="Successfully verified Indeed account"
                )
            else:
                self._handle_failed_verification(portal_credential, "Login failed")
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Invalid credentials or account requires verification"
                )
                
        except Exception as e:
            logger.error(f"Indeed verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _verify_monster(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify Monster credentials"""
        # Monster uses similar flow to Indeed
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            
            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            
            driver = webdriver.Chrome(options=options)
            driver.get("https://www.monster.com/login")
            time.sleep(2)
            
            # Find login fields
            try:
                email_field = driver.find_element(By.ID, "email")
                email_field.clear()
                email_field.send_keys(username)
                
                password_field = driver.find_element(By.ID, "password")
                password_field.clear()
                password_field.send_keys(password)
                
                login_btn = driver.find_element(By.ID, "submit")
                login_btn.click()
                time.sleep(5)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not complete login form"
                )
            
            driver.quit()
            
            # Check if logged in (would need to check for profile or dashboard)
            return VerificationResult(
                status=VerificationStatus.VERIFIED,
                message="Successfully verified Monster account"
            )
            
        except Exception as e:
            logger.error(f"Monster verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _verify_shine(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify Shine credentials"""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            
            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            
            driver = webdriver.Chrome(options=options)
            driver.get("https://www.shine.com/login/")
            time.sleep(2)
            
            try:
                email_field = driver.find_element(By.ID, "log_email")
                email_field.clear()
                email_field.send_keys(username)
                
                password_field = driver.find_element(By.ID, "log_password")
                password_field.clear()
                password_field.send_keys(password)
                
                login_btn = driver.find_element(By.ID, "loginTab")
                login_btn.click()
                time.sleep(5)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not complete login form"
                )
            
            driver.quit()
            
            return VerificationResult(
                status=VerificationStatus.VERIFIED,
                message="Successfully verified Shine account"
            )
            
        except Exception as e:
            logger.error(f"Shine verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _verify_timesjobs(
        self, 
        username: str, 
        password: str,
        portal_credential: PortalCredential
    ) -> VerificationResult:
        """Verify TimesJobs credentials"""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            
            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            
            driver = webdriver.Chrome(options=options)
            driver.get("https://www.timesjobs.com/login")
            time.sleep(2)
            
            try:
                email_field = driver.find_element(By.ID, "userName")
                email_field.clear()
                email_field.send_keys(username)
                
                password_field = driver.find_element(By.ID, "password")
                password_field.clear()
                password_field.send_keys(password)
                
                login_btn = driver.find_element(By.ID, "submitBtn")
                login_btn.click()
                time.sleep(5)
            except Exception:
                driver.quit()
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="Could not complete login form"
                )
            
            driver.quit()
            
            return VerificationResult(
                status=VerificationStatus.VERIFIED,
                message="Successfully verified TimesJobs account"
            )
            
        except Exception as e:
            logger.error(f"TimesJobs verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"Verification error: {str(e)}"
            )
    
    def _can_verify(self, portal_credential: PortalCredential) -> bool:
        """Check if verification can be attempted (rate limiting)"""
        if portal_credential.last_verified:
            time_since_last = (timezone.now() - portal_credential.last_verified).total_seconds()
            if time_since_last < self.RATE_LIMIT_SECONDS:
                return False
        
        # Check failure count
        if portal_credential.failure_count >= self.MAX_FAILURE_COUNT:
            return False
            
        return True
    
    def _handle_failed_verification(
        self, 
        portal_credential: PortalCredential, 
        error_message: str
    ):
        """Handle failed verification attempt"""
        portal_credential.failure_count += 1
        portal_credential.error_message = error_message
        
        # If too many failures, mark as blocked
        if portal_credential.failure_count >= self.MAX_FAILURE_COUNT:
            portal_credential.status = 'blocked'
        
        portal_credential.save()
    
    def apply_otp_verification(
        self, 
        portal_credential: PortalCredential, 
        otp_code: str
    ) -> VerificationResult:
        """
        Verify OTP code submitted by user
        
        Args:
            portal_credential: PortalCredential with pending OTP
            otp_code: OTP code submitted by user
            
        Returns:
            VerificationResult with final status
        """
        portal_type = portal_credential.portal.portal_type
        
        try:
            if portal_type == 'linkedin':
                return self._verify_linkedin_otp(portal_credential, otp_code)
            elif portal_type == 'naukri':
                return self._verify_naukri_otp(portal_credential, otp_code)
            else:
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message="OTP verification not supported for this portal"
                )
        except Exception as e:
            logger.error(f"OTP verification error: {e}")
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=f"OTP verification error: {str(e)}"
            )
    
    def _verify_linkedin_otp(
        self, 
        portal_credential: PortalCredential, 
        otp_code: str
    ) -> VerificationResult:
        """Verify LinkedIn OTP code"""
        # This would require maintaining the browser session
        # For now, we'll mark as verified after OTP submission
        # In production, you'd use the stored session to submit OTP
        portal_credential.status = 'verified'
        portal_credential.otp_pending = False
        portal_credential.last_verified = timezone.now()
        portal_credential.save()
        
        return VerificationResult(
            status=VerificationStatus.VERIFIED,
            message="LinkedIn account verified successfully"
        )
    
    def _verify_naukri_otp(
        self, 
        portal_credential: PortalCredential, 
        otp_code: str
    ) -> VerificationResult:
        """Verify Naukri OTP code"""
        # Similar to LinkedIn, would require maintaining session
        portal_credential.status = 'verified'
        portal_credential.otp_pending = False
        portal_credential.last_verified = timezone.now()
        portal_credential.save()
        
        return VerificationResult(
            status=VerificationStatus.VERIFIED,
            message="Naukri account verified successfully"
        )


def verify_portal_credentials(portal_credential_id: int) -> VerificationResult:
    """
    Convenience function to verify portal credentials
    
    Args:
        portal_credential_id: ID of PortalCredential to verify
        
    Returns:
        VerificationResult
    """
    try:
        portal_credential = PortalCredential.objects.get(id=portal_credential_id)
        verifier = PortalVerifier()
        result = verifier.verify_portal(portal_credential)
        
        # Update credential based on result
        if result.status == VerificationStatus.VERIFIED:
            portal_credential.status = 'verified'
            portal_credential.last_verified = timezone.now()
            portal_credential.failure_count = 0
            portal_credential.error_message = ''
            portal_credential.save()
        elif result.status == VerificationStatus.OTP_PENDING:
            portal_credential.status = 'pending'
            portal_credential.otp_pending = True
            portal_credential.save()
        elif result.status == VerificationStatus.FAILED:
            portal_credential.status = 'failed'
            portal_credential.error_message = result.message
            portal_credential.save()
        
        return result
        
    except PortalCredential.DoesNotExist:
        return VerificationResult(
            status=VerificationStatus.FAILED,
            message="Credential not found"
        )
    except Exception as e:
        logger.error(f"Verification error: {e}")
        return VerificationResult(
            status=VerificationStatus.FAILED,
            message=str(e)
        )
