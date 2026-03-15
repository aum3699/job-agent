"""
Job Scraper Service
Selenium-based job scraping for LinkedIn, Naukri, and Indeed
"""
import time
import logging
from typing import List, Dict, Optional
from datetime import datetime
import hashlib

from django.utils import timezone
from django.db import IntegrityError

from auto_apply.automation import LinkedInAutomation, PortalType
from job_finder.models import JobListing
from job_finder.ai_services import FakeJobDetector, JobAnalyzer, SkillMatcher
from job_finder.ai_integration import JobAnalysisService
from portal_mgr.models import JobPortal, PortalCredential

logger = logging.getLogger(__name__)


class BaseJobScraper:
    """Base class for job scrapers"""
    
    def __init__(self, headless: bool = True):
        self.headless = headless
        self.driver = None
        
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
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        
        try:
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=options)
        except Exception as e:
            logger.error(f"Failed to setup Chrome driver: {e}")
            self.driver = webdriver.Chrome(options=options)
        
        # Execute stealth scripts
        self.driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        
        return self.driver
    
    def close(self):
        """Close the browser"""
        if self.driver:
            self.driver.quit()
            self.driver = None
    
    def scrape_jobs(self, keywords: str, location: str, credentials: Optional[Dict] = None) -> List[Dict]:
        """Scrape jobs - to be implemented by subclasses"""
        raise NotImplementedError


class LinkedInJobScraper(BaseJobScraper):
    """LinkedIn job scraper using Selenium"""
    
    def __init__(self, headless: bool = True):
        super().__init__(headless)
        self.portal_type = 'linkedin'
    
    def scrape_jobs(self, keywords: str, location: str, credentials: Optional[Dict] = None) -> List[Dict]:
        """Scrape jobs from LinkedIn"""
        jobs = []
        
        try:
            # Try to use existing LinkedInAutomation
            from auto_apply.automation import LinkedInAutomation
            
            scraper = LinkedInAutomation(headless=self.headless)
            
            # Login if credentials provided
            if credentials and credentials.get('username') and credentials.get('password'):
                result = scraper.login(
                    username=credentials['username'],
                    password=credentials['password']
                )
                
                if not result.success:
                    logger.warning(f"LinkedIn login failed: {result.message}")
                    scraper.close()
                    return jobs
            
            # Search jobs
            job_list = scraper.search_jobs(keywords=keywords, location=location)
            
            # Convert to our format
            for job in job_list:
                jobs.append({
                    'title': job.get('title', ''),
                    'company': job.get('company', ''),
                    'location': job.get('location', ''),
                    'description': '',
                    'url': job.get('url', ''),
                    'portal': 'linkedin',
                    'is_easy_apply': True  # LinkedIn mostly has easy apply
                })
            
            scraper.close()
            
        except Exception as e:
            logger.error(f"LinkedIn scraping error: {e}")
            if self.driver:
                self.close()
        
        return jobs


class NaukriJobScraper(BaseJobScraper):
    """Naukri job scraper using Selenium"""
    
    def __init__(self, headless: bool = True):
        super().__init__(headless)
        self.portal_type = 'naukri'
    
    def scrape_jobs(self, keywords: str, location: str, credentials: Optional[Dict] = None) -> List[Dict]:
        """Scrape jobs from Naukri"""
        jobs = []
        
        try:
            if not self.driver:
                self.setup_driver()
            
            # Build search URL
            base_url = "https://www.naukri.com/jobs-in-"
            if location:
                search_location = location.replace(' ', '-').lower()
                if len(search_location) > 50:
                    search_location = search_location[:50]
                base_url += search_location
            else:
                base_url += "bangalore"
            
            if keywords:
                kw = keywords.replace(' ', '-').lower()[:30]
                base_url += f"-{kw}"
            
            self.driver.get(base_url)
            time.sleep(3)
            
            # Scroll to load jobs
            for _ in range(2):
                self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
            
            # Find job cards
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            
            try:
                job_cards = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_all_elements_located((By.CSS_SELECTOR, ".jobTuple"))
                )
            except Exception:
                job_cards = self.driver.find_elements(By.CSS_SELECTOR, ".jobTuple")[:20]
            
            for card in job_cards[:20]:
                try:
                    # Extract job details
                    title_elem = card.find_element(By.CSS_SELECTOR, ".title")
                    title = title_elem.text.strip() if title_elem else ''
                    
                    company_elem = card.find_element(By.CSS_SELECTOR, ".companyInfo")
                    company = company_elem.text.strip() if company_elem else 'Unknown'
                    
                    location_elem = card.find_element(By.CSS_SELECTOR, ".location")
                    location_text = location_elem.text.strip() if location_elem else ''
                    
                    url = title_elem.get_attribute('href') if title_elem else ''
                    
                    # Check if Easy Apply
                    try:
                        easy_apply_btn = card.find_element(By.CSS_SELECTOR, ".easyApply")
                        is_easy_apply = True
                    except Exception:
                        is_easy_apply = False
                    
                    if title and url:
                        jobs.append({
                            'title': title,
                            'company': company,
                            'location': location_text,
                            'description': '',
                            'url': url,
                            'portal': 'naukri',
                            'is_easy_apply': is_easy_apply
                        })
                        
                except Exception as e:
                    logger.debug(f"Error parsing Naukri job card: {e}")
                    continue
            
        except Exception as e:
            logger.error(f"Naukri scraping error: {e}")
        
        finally:
            self.close()
        
        return jobs


class IndeedJobScraper(BaseJobScraper):
    """Indeed job scraper using Selenium"""
    
    def __init__(self, headless: bool = True):
        super().__init__(headless)
        self.portal_type = 'indeed'
    
    def scrape_jobs(self, keywords: str, location: str, credentials: Optional[Dict] = None) -> List[Dict]:
        """Scrape jobs from Indeed"""
        jobs = []
        
        try:
            if not self.driver:
                self.setup_driver()
            
            # Build search URL
            base_url = "https://www.indeed.com/jobs"
            params = []
            
            if keywords:
                params.append(f"q={keywords.replace(' ', '+')}")
            if location:
                params.append(f"l={location.replace(' ', '+')}")
            
            if params:
                base_url += "?" + "&".join(params)
            
            self.driver.get(base_url)
            time.sleep(3)
            
            # Scroll to load jobs
            for _ in range(2):
                self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
            
            # Find job cards
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            
            try:
                job_cards = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_all_elements_located((By.CSS_SELECTOR, ".jobsearch-ResultsList > li"))
                )
            except Exception:
                job_cards = self.driver.find_elements(By.CSS_SELECTOR, ".jobsearch-ResultsList > li")[:20]
            
            for card in job_cards[:20]:
                try:
                    # Extract job details
                    title_elem = card.find_element(By.CSS_SELECTOR, ".jobTitle")
                    title = title_elem.text.strip() if title_elem else ''
                    
                    company_elem = card.find_element(By.CSS_SELECTOR, ".companyName")
                    company = company_elem.text.strip() if company_elem else 'Unknown'
                    
                    location_elem = card.find_element(By.CSS_SELECTOR, ".companyLocation")
                    location_text = location_elem.text.strip() if location_elem else ''
                    
                    link_elem = card.find_element(By.CSS_SELECTOR, "a")
                    url = "https://www.indeed.com" + link_elem.get_attribute('href') if link_elem else ''
                    
                    if title and url:
                        jobs.append({
                            'title': title,
                            'company': company,
                            'location': location_text,
                            'description': '',
                            'url': url,
                            'portal': 'indeed',
                            'is_easy_apply': False
                        })
                        
                except Exception as e:
                    logger.debug(f"Error parsing Indeed job card: {e}")
                    continue
            
        except Exception as e:
            logger.error(f"Indeed scraping error: {e}")
        
        finally:
            self.close()
        
        return jobs


class JobScraperService:
    """Main job scraper service that coordinates all scrapers"""
    
    def __init__(self):
        self.scrapers = {
            'linkedin': LinkedInJobScraper,
            'naukri': NaukriJobScraper,
            'indeed': IndeedJobScraper,
        }
        self.fake_job_detector = FakeJobDetector()
        self.job_analyzer = JobAnalyzer()
        self.skill_matcher = SkillMatcher()
    
    def get_scraper(self, portal_type: str) -> Optional[BaseJobScraper]:
        """Get the appropriate scraper for a portal"""
        scraper_class = self.scrapers.get(portal_type.lower())
        if scraper_class:
            return scraper_class()
        return None
    
    def scrape_portal(
        self,
        portal_type: str,
        keywords: str,
        location: str,
        user_credentials: Optional[PortalCredential] = None,
        max_jobs: int = 20
    ) -> List[JobListing]:
        """
        Scrape jobs from a specific portal
        
        Args:
            portal_type: Type of portal ('linkedin', 'naukri', 'indeed')
            keywords: Job search keywords
            location: Job location
            user_credentials: PortalCredential object with login details
            max_jobs: Maximum number of jobs to scrape
            
        Returns:
            List of JobListing objects
        """
        jobs_created = []
        
        try:
            # Get the scraper
            scraper = self.get_scraper(portal_type)
            if not scraper:
                logger.warning(f"Unknown portal type: {portal_type}")
                return jobs_created
            
            # Prepare credentials
            credentials = None
            if user_credentials:
                credentials = {
                    'username': user_credentials.username,
                    'password': user_credentials.get_password() if hasattr(user_credentials, 'get_password') else ''
                }
            
            # Scrape jobs
            logger.info(f"Starting job scrape for {portal_type} with keywords='{keywords}', location='{location}'")
            job_data_list = scraper.scrape_jobs(keywords=keywords, location=location, credentials=credentials)
            
            logger.info(f"Found {len(job_data_list)} jobs from {portal_type}")
            
            # Get or create portal record
            portal = JobPortal.objects.filter(portal_type=portal_type).first()
            if not portal:
                portal = JobPortal.objects.create(
                    name=portal_type.title(),
                    portal_type=portal_type,
                    website_url=f"https://www.{portal_type}.com",
                    requires_login=True
                )
            
            # Process each job
            for job_data in job_data_list[:max_jobs]:
                try:
                    job_listing = self._create_job_listing(job_data, portal)
                    if job_listing:
                        jobs_created.append(job_listing)
                except Exception as e:
                    logger.error(f"Error creating job listing: {e}")
                    continue
            
            # Update portal last_scraped timestamp
            if portal:
                portal.last_scraped = timezone.now()
                portal.save(update_fields=['last_scraped'])
            
        except Exception as e:
            logger.error(f"Error in scrape_portal: {e}")
        
        return jobs_created
    
    def _create_job_listing(self, job_data: Dict, portal: JobPortal) -> Optional[JobListing]:
        """Create a JobListing object from scraped data"""
        
        try:
            url = job_data.get('url', '')
            if not url:
                return None
            
            # Generate URL hash for deduplication
            url_hash = hashlib.sha256(url.encode()).hexdigest()[:64]
            
            # Extract skills from description using AI
            description = job_data.get('description', '')
            extracted_skills = self.skill_matcher.extract_skills_from_text(description)
            skills_text = ', '.join(extracted_skills) if extracted_skills else ''
            
            # Analyze job for fake detection
            fake_analysis = self.fake_job_detector.analyze_job(
                title=job_data.get('title', ''),
                description=description,
                company=job_data.get('company', ''),
                requirements=job_data.get('requirements', '')
            )
            
            # Create or update job listing
            job_listing, created = JobListing.objects.update_or_create(
                url_hash=url_hash,
                defaults={
                    'title': job_data.get('title', ''),
                    'company': job_data.get('company', 'Unknown'),
                    'location': job_data.get('location', ''),
                    'description': description,
                    'apply_url': url,
                    'portal': portal,
                    'is_easy_apply': job_data.get('is_easy_apply', False),
                    'skills_required': skills_text,
                    'is_fake': fake_analysis['is_fake'],
                    'fake_job_reason': '; '.join(fake_analysis['reasons']) if fake_analysis['reasons'] else '',
                    'status': 'active',
                }
            )
            
            if created:
                logger.info(f"Created new job: {job_listing.title} at {job_listing.company}")
            else:
                logger.debug(f"Updated existing job: {job_listing.title}")
            
            # Run full AI analysis and save to JobAnalysis
            try:
                analysis_service = JobAnalysisService()
                analysis = analysis_service.analyze_and_save(job_listing)
                
                # Update job listing with AI summary and match score if available
                job_listing.ai_summary = analysis.ai_summary
                if analysis.match_score:
                    job_listing.match_score = analysis.match_score
                if analysis.missing_critical_skills:
                    job_listing.missing_skills = ', '.join(analysis.missing_critical_skills)
                job_listing.save(update_fields=['ai_summary', 'match_score', 'missing_skills'])
                
                logger.debug(f"AI analysis completed for job: {job_listing.title}")
            except Exception as e:
                logger.error(f"Error in AI analysis for job {job_listing.title}: {e}")
            
            return job_listing
            
        except IntegrityError as e:
            logger.error(f"Integrity error creating job: {e}")
            return None
        except Exception as e:
            logger.error(f"Error creating job listing: {e}")
            return None
    
    def scrape_all_portals(
        self,
        keywords: str,
        location: str,
        user_credentials: List[PortalCredential],
        max_jobs_per_portal: int = 20
    ) -> Dict[str, List[JobListing]]:
        """
        Scrape jobs from all available portals
        
        Returns:
            Dict with portal type as key and list of JobListing objects as value
        """
        results = {}
        
        # Group credentials by portal type
        credentials_by_portal = {}
        for cred in user_credentials:
            portal_type = cred.portal.portal_type
            if portal_type not in credentials_by_portal:
                credentials_by_portal[portal_type] = []
            credentials_by_portal[portal_type].append(cred)
        
        # Scrape each portal
        for portal_type, creds in credentials_by_portal.items():
            # Use first valid credential for each portal
            cred = creds[0] if creds else None
            jobs = self.scrape_portal(
                portal_type=portal_type,
                keywords=keywords,
                location=location,
                user_credentials=cred,
                max_jobs=max_jobs_per_portal
            )
            results[portal_type] = jobs
        
        return results