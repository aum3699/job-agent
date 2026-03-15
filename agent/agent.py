"""
Job Search AI Agent
Autonomous AI agent for job search and auto-apply
"""
import logging
import time
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum

from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import Q

from agent.models import AgentConfig, AgentRun, AgentLog, JobMatchScore
from job_finder.models import JobListing, JobSearchProfile
from job_finder.scraper import JobScraperService, LinkedInJobScraper, NaukriJobScraper
from job_finder.ai_integration import AIJobMatcher, JobAnalysisService
from job_finder.ai_services import FakeJobDetector
from auto_apply.models import JobApplication, AutomationSession
from auto_apply.auto_apply_service import AutoApplyService
from auto_apply.services import verify_portal_credentials
from portal_mgr.models import PortalCredential, JobPortal

logger = logging.getLogger(__name__)


class AgentStatus(Enum):
    """Agent status codes"""
    IDLE = 'idle'
    SEARCHING = 'searching'
    FILTERING = 'filtering'
    APPLYING = 'applying'
    PAUSED = 'paused'
    ERROR = 'error'


@dataclass
class JobMatch:
    """Job match result with scoring"""
    job: JobListing
    match_score: float
    matched_skills: List[str]
    missing_skills: List[str]
    freshness_score: float
    ease_apply_score: float
    final_score: float


@dataclass
class AgentResult:
    """Result of agent operation"""
    success: bool
    message: str
    jobs_found: int = 0
    jobs_applied: int = 0
    errors: List[str] = None
    
    def __post_init__(self):
        if self.errors is None:
            self.errors = []


class JobSearchAgent:
    """
    Autonomous AI Agent for job search and auto-apply
    
    Coordinates job scraping, AI-powered filtering, and auto-application
    """
    
    # Default configuration
    DEFAULT_MIN_MATCH_SCORE = 60
    DEFAULT_MAX_APPLICATIONS = 10
    DEFAULT_DELAY_BETWEEN_APPLICATIONS = 30
    
    def __init__(self, user: User):
        self.user = user
        self.config = self._get_or_create_config()
        self.current_run: Optional[AgentRun] = None
        self.job_matcher = AIJobMatcher(user)
        self.fake_job_detector = FakeJobDetector()
        
        # Services
        self.scraper_service = None
        self.auto_apply_service = None
    
    def _get_or_create_config(self) -> AgentConfig:
        """Get or create agent configuration for user"""
        config, created = AgentConfig.objects.get_or_create(
            user=self.user,
            defaults={
                'keywords': '',
                'locations': '',
                'status': 'idle'
            }
        )
        return config
    
    def get_status(self) -> Dict:
        """Return agent status and statistics"""
        return {
            'is_enabled': self.config.is_enabled,
            'status': self.config.status,
            'is_running': self.config.is_running,
            'total_runs': self.config.total_runs,
            'total_applications': self.config.total_applications,
            'current_streak': self.config.current_streak,
            'longest_streak': self.config.longest_streak,
            'last_run': self.config.last_run,
            'last_error': self.config.last_error,
            'schedule': self.config.schedule,
            'keywords': self.config.keywords,
            'locations': self.config.locations,
            'max_applications_per_run': self.config.max_applications_per_run,
            'min_match_score': self.config.min_match_score,
            'applications_today': self.config.get_applications_today(),
        }
    
    def start_agent(self) -> AgentResult:
        """Start the agent"""
        if not self.config.keywords:
            return AgentResult(
                success=False,
                message="Please configure search keywords first"
            )
        
        self.config.is_enabled = True
        self.config.status = 'idle'
        self.config.save()
        
        self._log('info', 'Agent started', 'start')
        
        return AgentResult(
            success=True,
            message="Agent started successfully"
        )
    
    def stop_agent(self) -> AgentResult:
        """Stop the agent"""
        self.config.is_enabled = False
        self.config.status = 'idle'
        self.config.save()
        
        self._log('info', 'Agent stopped', 'stop')
        
        return AgentResult(
            success=True,
            message="Agent stopped successfully"
        )
    
    def run_full_cycle(self) -> AgentResult:
        """
        Complete job search + apply cycle
        
        This is the main method that runs the entire agent workflow:
        1. Search for jobs
        2. Filter and rank jobs
        3. Apply to best matches
        """
        # Check if agent is enabled
        if not self.config.is_enabled:
            return AgentResult(
                success=False,
                message="Agent is not enabled"
            )
        
        # Check if already running
        if self.config.is_running:
            return AgentResult(
                success=False,
                message="Agent is already running"
            )
        
        # Check business hours
        if not self.config.can_apply_now() and self.config.apply_during_business_hours:
            self._log('warning', 'Outside business hours, skipping application phase', 'schedule')
            # Still run search but skip apply
        
        # Create new run
        self.current_run = AgentRun.objects.create(
            agent_config=self.config,
            keywords=self.config.keywords,
            location=self.config.locations,
            status='started'
        )
        
        self.config.status = 'searching'
        self.config.save()
        
        try:
            # Step 1: Search for jobs
            self._log('info', f'Starting job search for: {self.config.keywords}', 'search')
            jobs = self.search_for_jobs(
                self.user,
                self.config.keywords,
                self.config.locations
            )
            
            self.current_run.jobs_found = len(jobs)
            self.current_run.status = 'searching'
            self.current_run.save()
            
            if not jobs:
                self._log('warning', 'No jobs found', 'search')
                self._complete_run('completed')
                return AgentResult(
                    success=True,
                    message="No jobs found",
                    jobs_found=0
                )
            
            # Step 2: Filter and rank jobs
            self._log('info', f'Filtering {len(jobs)} jobs', 'filter')
            self.config.status = 'filtering'
            self.config.save()
            
            matched_jobs = self.filter_and_rank_jobs(self.user, jobs)
            
            self.current_run.jobs_filtered = len(matched_jobs)
            self.current_run.status = 'filtering'
            self.current_run.save()
            
            if not matched_jobs:
                self._log('warning', 'No matching jobs found', 'filter')
                self._complete_run('completed')
                return AgentResult(
                    success=True,
                    message="No matching jobs found",
                    jobs_found=len(jobs),
                    jobs_applied=0
                )
            
            # Step 3: Apply to best matches
            self._log('info', f'Starting applications for {len(matched_jobs)} matched jobs', 'apply')
            self.config.status = 'applying'
            self.config.save()
            
            applied_count = self.apply_to_best_matches(
                self.user,
                self.config.max_applications_per_run
            )
            
            # Update run results
            self.current_run.jobs_applied = applied_count
            self.current_run.status = 'completed'
            
            # Update config stats
            self.config.total_runs += 1
            self.config.total_applications += applied_count
            self.config.last_run = timezone.now()
            
            # Update streak
            today = timezone.now().date()
            if self.config.last_run and self.config.last_run.date() == today:
                self.config.current_streak += 1
            else:
                self.config.current_streak = 1
            
            if self.config.current_streak > self.config.longest_streak:
                self.config.longest_streak = self.config.current_streak
            
            self.config.status = 'idle'
            self.config.save()
            
            self._complete_run('completed')
            
            self._log('info', f'Run completed. Applied to {applied_count} jobs', 'complete')
            
            return AgentResult(
                success=True,
                message=f"Applied to {applied_count} jobs",
                jobs_found=len(jobs),
                jobs_applied=applied_count
            )
            
        except Exception as e:
            logger.exception(f"Agent run failed: {e}")
            self.config.status = 'error'
            self.config.last_error = str(e)
            self.config.save()
            
            if self.current_run:
                self.current_run.add_error(str(e))
                self.current_run.complete('failed')
            
            self._log('error', f'Agent run failed: {str(e)}', 'error')
            
            return AgentResult(
                success=False,
                message=f"Agent run failed: {str(e)}",
                errors=[str(e)]
            )
    
    def search_for_jobs(self, user: User, keywords: str, location: str) -> List[JobListing]:
        """
        Search for jobs using configured portals
        
        Args:
            user: User to search for
            keywords: Job search keywords
            location: Job location
            
        Returns:
            List of JobListing objects
        """
        jobs = []
        
        # Get user's search profile if exists
        search_profile = JobSearchProfile.objects.filter(
            user=user,
            is_active=True
        ).first()
        
        # Determine which portals to search
        portals_to_search = self._get_portals_to_search()
        
        self._log('info', f'Searching portals: {portals_to_search}', 'search')
        
        # Search each portal
        for portal_name in portals_to_search:
            try:
                portal_jobs = self._search_portal(portal_name, keywords, location)
                jobs.extend(portal_jobs)
                self._log('info', f'Found {len(portal_jobs)} jobs from {portal_name}', 'search')
            except Exception as e:
                self._log('error', f'Error searching {portal_name}: {str(e)}', 'search')
                if self.current_run:
                    self.current_run.add_error(f"Portal {portal_name}: {str(e)}")
        
        # Remove duplicates based on URL hash
        seen_hashes = set()
        unique_jobs = []
        for job in jobs:
            if job.url_hash not in seen_hashes:
                seen_hashes.add(job.url_hash)
                unique_jobs.append(job)
        
        return unique_jobs
    
    def _get_portals_to_search(self) -> List[str]:
        """Get list of portals to search based on config"""
        preferred = self.config.preferred_portals or []
        exclude = self.config.exclude_portals or []
        
        # Default portals if none specified
        if not preferred:
            return ['linkedin', 'naukri']
        
        return [p for p in preferred if p not in exclude]
    
    def _search_portal(self, portal: str, keywords: str, location: str) -> List[JobListing]:
        """Search a specific portal and return JobListing objects"""
        jobs = []
        
        try:
            # Use the scraper service
            scraper = JobScraperService(headless=True)
            
            if portal == 'linkedin':
                # Get LinkedIn credentials
                credentials = self._get_portal_credentials('linkedin')
                scraper = LinkedInJobScraper(headless=True)
                raw_jobs = scraper.scrape_jobs(keywords, location, credentials)
            elif portal == 'naukri':
                credentials = self._get_portal_credentials('naukri')
                scraper = NaukriJobScraper(headless=True)
                raw_jobs = scraper.scrape_jobs(keywords, location, credentials)
            else:
                # Generic search
                raw_jobs = scraper.search_jobs(keywords, location)
            
            # Convert raw jobs to JobListing objects
            for raw_job in raw_jobs:
                job = self._save_job(raw_job, portal)
                if job:
                    jobs.append(job)
            
            if hasattr(scraper, 'close'):
                scraper.close()
                
        except Exception as e:
            logger.error(f"Error searching portal {portal}: {e}")
            self._log('error', f'Search error: {str(e)}', 'search')
        
        return jobs
    
    def _get_portal_credentials(self, portal_name: str) -> Optional[Dict]:
        """Get portal credentials for the user"""
        try:
            credential = PortalCredential.objects.filter(
                user=self.user,
                portal__portal_type=portal_name,
                status='verified'
            ).first()
            
            if credential:
                return {
                    'username': credential.username,
                    'password': credential.get_password()
                }
        except Exception as e:
            logger.warning(f"Could not get credentials for {portal_name}: {e}")
        
        return None
    
    def _save_job(self, raw_job: Dict, portal_name: str) -> Optional[JobListing]:
        """Save a scraped job to database"""
        try:
            portal = JobPortal.objects.filter(portal_type=portal_name).first()
            
            job, created = JobListing.objects.update_or_create(
                url_hash=raw_job.get('url_hash', ''),
                defaults={
                    'portal': portal,
                    'title': raw_job.get('title', ''),
                    'company': raw_job.get('company', ''),
                    'location': raw_job.get('location', ''),
                    'description': raw_job.get('description', ''),
                    'apply_url': raw_job.get('url', ''),
                    'is_easy_apply': raw_job.get('is_easy_apply', False),
                    'status': 'active',
                }
            )
            
            return job
            
        except Exception as e:
            logger.error(f"Error saving job: {e}")
            return None
    
    def filter_and_rank_jobs(self, user: User, jobs: List[JobListing]) -> List[JobMatch]:
        """
        AI-powered job filtering and ranking
        
        Uses AIJobMatcher to find best matching jobs based on:
        - Skills match
        - Salary range
        - Location
        - Experience level
        """
        matched_jobs = []
        
        # Get already applied jobs to skip
        applied_job_ids = set(
            JobApplication.objects.filter(
                user=user
            ).values_list('job_id', flat=True)
        )
        
        # Get companies already applied to
        if self.config.skip_applied_companies:
            applied_companies = set(
                JobApplication.objects.filter(
                    user=user
                ).values_list('job__company', flat=True)
            )
        else:
            applied_companies = set()
        
        # Get applications today per portal
        portal_applications_today = self._get_portal_applications_today()
        
        for job in jobs:
            # Skip if already applied
            if job.id in applied_job_ids:
                self._log('debug', f'Skipping already applied job: {job.title}', 'filter')
                if self.current_run:
                    self.current_run.jobs_skipped += 1
                continue
            
            # Skip if company already applied
            if job.company in applied_companies:
                self._log('debug', f'Skipping company already applied: {job.company}', 'filter')
                if self.current_run:
                    self.current_run.jobs_skipped += 1
                continue
            
            # Check portal rate limits
            if job.portal:
                portal_name = job.portal.name
                apps_today = portal_applications_today.get(portal_name, 0)
                if apps_today >= self.config.max_applications_per_portal:
                    self._log('debug', f'Portal {portal_name} at rate limit', 'filter')
                    if self.current_run:
                        self.current_run.jobs_skipped += 1
                    continue
            
            # Check if fake job
            if job.is_fake:
                if self.current_run:
                    self.current_run.jobs_skipped += 1
                continue
            
            # Calculate match score
            try:
                match_result = self.job_matcher.calculate_match_score(job)
                
                if match_result and match_result['score'] >= self.config.min_match_score:
                    # Calculate additional ranking factors
                    freshness_score = self._calculate_freshness_score(job)
                    ease_apply_score = self._calculate_ease_apply_score(job)
                    
                    # Calculate final score (weighted)
                    final_score = (
                        match_result['score'] * 0.5 +  # 50% skill match
                        freshness_score * 0.25 +           # 25% freshness
                        ease_apply_score * 0.25            # 25% ease of apply
                    )
                    
                    job_match = JobMatch(
                        job=job,
                        match_score=match_result['score'],
                        matched_skills=match_result.get('matched_skills', []),
                        missing_skills=match_result.get('missing_skills', []),
                        freshness_score=freshness_score,
                        ease_apply_score=ease_apply_score,
                        final_score=final_score
                    )
                    
                    matched_jobs.append(job_match)
                    
            except Exception as e:
                logger.error(f"Error calculating match for job {job.id}: {e}")
                continue
        
        # Sort by final score (highest first)
        matched_jobs.sort(key=lambda x: x.final_score, reverse=True)
        
        # Prioritize Easy Apply if configured
        if self.config.prioritize_easy_apply:
            matched_jobs.sort(
                key=lambda x: (x.job.is_easy_apply, x.final_score),
                reverse=True
            )
        
        self._log('info', f'Found {len(matched_jobs)} matching jobs', 'filter')
        
        return matched_jobs
    
    def _calculate_freshness_score(self, job: JobListing) -> float:
        """Calculate freshness score based on posted date (0-100)"""
        if not job.posted_date:
            return 50  # Default middle score
        
        days_old = (timezone.now().date() - job.posted_date).days
        
        if days_old <= 1:
            return 100
        elif days_old <= 3:
            return 90
        elif days_old <= 7:
            return 80
        elif days_old <= 14:
            return 60
        elif days_old <= 30:
            return 40
        else:
            return 20
    
    def _calculate_ease_apply_score(self, job: JobListing) -> float:
        """Calculate ease of apply score (0-100)"""
        if job.is_easy_apply:
            return 100
        else:
            return 50
    
    def _get_portal_applications_today(self) -> Dict[str, int]:
        """Get application counts per portal for today"""
        from django.db.models import Count
        
        today = timezone.now().date()
        
        counts = JobApplication.objects.filter(
            user=self.user,
            applied_at__date=today
        ).values(
            'portal_credential__portal__name'
        ).annotate(
            count=Count('id')
        )
        
        return {
            item['portal_credential__portal__name'] or 'Unknown': item['count']
            for item in counts
        }
    
    def apply_to_best_matches(self, user: User, max_applications: int) -> int:
        """
        Auto-apply to the best matching jobs
        
        Args:
            user: User to apply as
            max_applications: Maximum number of applications
            
        Returns:
            Number of successful applications
        """
        # Check business hours
        if not self.config.can_apply_now() and self.config.apply_during_business_hours:
            self._log('warning', 'Outside business hours, skipping applications', 'apply')
            return 0
        
        # Get today's application count
        apps_today = self.config.get_applications_today()
        
        if apps_today >= self.config.max_applications_per_day:
            self._log('warning', 'Daily application limit reached', 'apply')
            return 0
        
        # Get matched jobs
        jobs = JobListing.objects.filter(
            status='active',
            is_fake=False
        ).select_related('portal')
        
        # Filter and rank
        matched_jobs = self.filter_and_rank_jobs(user, list(jobs))
        
        # Limit applications
        remaining = min(
            max_applications,
            self.config.max_applications_per_day - apps_today
        )
        
        applied_count = 0
        applications_made = []
        
        for job_match in matched_jobs[:remaining]:
            try:
                # Apply to job
                success = self._apply_to_job(job_match.job)
                
                if success:
                    applied_count += 1
                    applications_made.append({
                        'job_id': job_match.job.id,
                        'job_title': job_match.job.title,
                        'company': job_match.job.company,
                        'score': job_match.final_score
                    })
                    
                    self._log('info', f'Applied to {job_match.job.title}', 'apply')
                    
                    # Delay between applications
                    time.sleep(self.config.delay_between_applications)
                    
                else:
                    if self.current_run:
                        self.current_run.jobs_failed += 1
                        
            except Exception as e:
                logger.error(f"Error applying to job {job_match.job.id}: {e}")
                self._log('error', f'Application failed: {str(e)}', 'apply')
                if self.current_run:
                    self.current_run.jobs_failed += 1
        
        # Save applications made
        if self.current_run:
            self.current_run.applications_made = applications_made
            self.current_run.save()
        
        return applied_count
    
    def _apply_to_job(self, job: JobListing) -> bool:
        """Apply to a single job"""
        try:
            # Initialize auto-apply service
            self.auto_apply_service = AutoApplyService(self.user)
            
            # Check if portal credentials exist
            if job.portal:
                credentials = self._get_portal_credentials(job.portal.portal_type)
                if not credentials:
                    self._log('warning', f'No credentials for {job.portal.name}', 'apply')
                    return False
            
            # Apply using the service
            result = self.auto_apply_service.apply_to_job(job)
            
            if result.status == 'success':
                # Create application record
                JobApplication.objects.create(
                    user=self.user,
                    job=job,
                    status='applied',
                    applied_at=timezone.now(),
                    match_score_at_apply=job.match_score
                )
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"Error in _apply_to_job: {e}")
            self._log('error', f'Apply error: {str(e)}', 'apply')
            return False
    
    def _log(self, level: str, message: str, step: str):
        """Log a message"""
        logger.log(
            getattr(logging, level.upper()),
            f"[Agent] {message}"
        )
        
        # Save to database
        try:
            AgentLog.objects.create(
                agent_config=self.config,
                agent_run=self.current_run,
                level=level,
                message=message,
                step=step
            )
        except Exception as e:
            logger.error(f"Error saving log: {e}")
    
    def _complete_run(self, status: str):
        """Complete the current run"""
        if self.current_run:
            self.current_run.complete(status)
        
        self.config.status = 'idle'
        self.config.save()
    
    def configure(self, **kwargs) -> AgentResult:
        """Update agent configuration"""
        allowed_fields = [
            'keywords', 'locations', 'job_types', 'remote_only',
            'experience_min', 'experience_max', 'salary_min', 'salary_max',
            'max_applications_per_run', 'max_applications_per_day',
            'schedule', 'run_time', 'preferred_portals', 'exclude_portals',
            'prioritize_easy_apply', 'min_match_score', 'skip_applied_companies',
            'delay_between_applications', 'max_applications_per_portal',
            'apply_during_business_hours', 'business_hours_start', 'business_hours_end'
        ]
        
        for key, value in kwargs.items():
            if key in allowed_fields and hasattr(self.config, key):
                setattr(self.config, key, value)
        
        self.config.save()
        
        self._log('info', 'Configuration updated', 'config')
        
        return AgentResult(
            success=True,
            message="Configuration updated"
        )
    
    def get_run_history(self, limit: int = 10) -> List[Dict]:
        """Get agent run history"""
        runs = AgentRun.objects.filter(
            agent_config=self.config
        )[:limit]
        
        return [
            {
                'run_id': run.run_id,
                'status': run.status,
                'keywords': run.keywords,
                'jobs_found': run.jobs_found,
                'jobs_applied': run.jobs_applied,
                'started_at': run.started_at,
                'completed_at': run.completed_at,
                'duration': run.duration_formatted
            }
            for run in runs
        ]


def run_agent_for_user(user_id: int) -> AgentResult:
    """Utility function to run agent for a user by ID"""
    try:
        user = User.objects.get(id=user_id)
        agent = JobSearchAgent(user)
        return agent.run_full_cycle()
    except User.DoesNotExist:
        return AgentResult(
            success=False,
            message="User not found"
        )
    except Exception as e:
        logger.exception(f"Error running agent for user {user_id}: {e}")
        return AgentResult(
            success=False,
            message=str(e),
            errors=[str(e)]
        )
