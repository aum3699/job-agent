"""
AI Integration Services for Job Finder Module
Integrates AI services into the job application flow
"""
import logging
from typing import List, Dict, Optional, Tuple
from django.contrib.auth.models import User
from django.core.cache import cache

from job_finder.ai_services import (
    SkillMatcher,
    JobAnalyzer,
    FakeJobDetector,
    CoverLetterGenerator
)
from job_finder.models import JobListing, JobAnalysis
from profile_mgr.models import UserProfile, Skill, Education, WorkExperience, Project

logger = logging.getLogger(__name__)

# Cache timeout for AI analysis (in seconds)
CACHE_TIMEOUT = 3600  # 1 hour


class AIJobMatcher:
    """
    Match jobs to user profile based on skills and experience
    """
    
    def __init__(self, user: User):
        self.user = user
        self.skill_matcher = SkillMatcher()
        self._user_skills = None
        self._user_profile = None
    
    @property
    def user_skills(self) -> List[str]:
        """Get user's skills as a list"""
        if self._user_skills is None:
            try:
                profile = self.user.profile
                self._user_skills = list(
                    profile.skills.values_list('name', flat=True)
                )
                # Also include skills from projects
                for project in profile.projects.all():
                    if project.technologies_used:
                        techs = [t.strip() for t in project.technologies_used.split(',')]
                        self._user_skills.extend(techs)
                # Remove duplicates
                self._user_skills = list(set(self._user_skills))
            except UserProfile.DoesNotExist:
                self._user_skills = []
        return self._user_skills
    
    @property
    def user_profile(self) -> Optional[UserProfile]:
        """Get user's profile"""
        if self._user_profile is None:
            try:
                self._user_profile = self.user.profile
            except UserProfile.DoesNotExist:
                self._user_profile = None
        return self._user_profile
    
    def get_matching_jobs(
        self, 
        min_match_score: float = 60,
        limit: int = 50
    ) -> List[Tuple[JobListing, float, List[str], List[str]]]:
        """
        Find jobs matching user's skills
        
        Returns:
            List of tuples: (job, match_score, matched_skills, missing_skills)
        """
        jobs = JobListing.objects.filter(
            status='active',
            is_fake=False
        ).select_related('portal')
        
        matches = []
        
        for job in jobs:
            # Get job skills
            job_skills = job.skills_list
            
            if not job_skills:
                # Try to extract skills from description
                job_skills = self.skill_matcher.extract_skills_from_text(
                    f"{job.description} {job.requirements}"
                )
            
            # Calculate match score
            if job_skills or self.user_skills:
                match_score, matched, missing = self.skill_matcher.calculate_match_score(
                    self.user_skills,
                    job_skills
                )
                
                if match_score >= min_match_score:
                    matches.append((job, match_score, matched, missing))
        
        # Sort by match score descending
        matches.sort(key=lambda x: x[1], reverse=True)
        
        return matches[:limit]
    
    def calculate_job_match(self, job: JobListing) -> Dict:
        """
        Calculate detailed match for a specific job
        
        Returns:
            Dict with match_score, matched_skills, missing_skills, recommendations
        """
        job_skills = job.skills_list
        
        if not job_skills:
            job_skills = self.skill_matcher.extract_skills_from_text(
                f"{job.description} {job.requirements}"
            )
        
        match_score, matched, missing = self.skill_matcher.calculate_match_score(
            self.user_skills,
            job_skills
        )
        
        # Get recommended skills to learn
        recommendations = self.skill_matcher.get_recommended_skills(
            job_skills,
            self.user_skills
        ) if missing else []
        
        return {
            'match_score': match_score,
            'matched_skills': matched,
            'missing_skills': missing,
            'recommended_skills': recommendations,
            'user_skills_count': len(self.user_skills),
            'job_skills_count': len(job_skills)
        }


class JobAnalysisService:
    """
    Full AI analysis of job listings
    """
    
    def __init__(self):
        self.job_analyzer = JobAnalyzer()
        self.fake_detector = FakeJobDetector()
        self.skill_matcher = SkillMatcher()
    
    def analyze_job(
        self, 
        job: JobListing, 
        user: Optional[User] = None
    ) -> Dict:
        """
        Full AI analysis of a job
        
        Returns:
            Dict with analysis results
        """
        cache_key = f"job_analysis_{job.id}"
        
        # Check cache first
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        # Extract requirements using JobAnalyzer
        requirements = self.job_analyzer.extract_requirements(
            f"{job.description} {job.requirements}"
        )
        
        # Fake job detection
        fake_analysis = self.fake_detector.analyze_job(
            title=job.title,
            description=job.description,
            company=job.company,
            requirements=job.requirements,
            salary_min=job.salary_min,
            salary_max=job.salary_max
        )
        
        # Calculate match score if user provided
        match_info = {}
        if user:
            matcher = AIJobMatcher(user)
            match_info = matcher.calculate_job_match(job)
        
        # Generate AI summary
        job_data = {
            'title': job.title,
            'company': job.company,
            'experience': requirements.get('experience', {}),
            'skills': requirements.get('skills', [])
        }
        ai_summary = self.job_analyzer.generate_summary(job_data)
        
        # Determine recommendation
        recommendation = self._get_recommendation(
            match_score=match_info.get('match_score', 0),
            fake_analysis=fake_analysis,
            missing_skills=match_info.get('missing_skills', [])
        )
        
        result = {
            'job_id': job.id,
            'extracted_skills': requirements.get('skills', []),
            'extracted_education': requirements.get('education', []),
            'extracted_experience': requirements.get('experience', {}),
            'extracted_keywords': requirements.get('keywords', []),
            'fake_detection': fake_analysis,
            'match_info': match_info,
            'ai_summary': ai_summary,
            'recommendation': recommendation,
            'missing_skills': match_info.get('missing_skills', []),
            'matched_skills': match_info.get('matched_skills', [])
        }
        
        # Cache the result
        cache.set(cache_key, result, CACHE_TIMEOUT)
        
        return result
    
    def _get_recommendation(
        self,
        match_score: float,
        fake_analysis: Dict,
        missing_skills: List[str]
    ) -> str:
        """
        Determine apply/skip recommendation
        """
        # If job is fake, skip
        if fake_analysis.get('is_fake'):
            return 'skip'
        
        # If high risk, skip
        if fake_analysis.get('risk_level') in ['high', 'critical']:
            return 'skip'
        
        # If match score is very low, skip
        if match_score < 30:
            return 'skip'
        
        # If match score is good, recommend apply
        if match_score >= 70:
            return 'apply'
        
        # If match score is moderate, consider applying
        if match_score >= 50:
            # Check if too many missing skills
            if len(missing_skills) > 5:
                return 'skip'
            return 'consider'
        
        return 'consider'
    
    def analyze_and_save(self, job: JobListing, user: Optional[User] = None) -> JobAnalysis:
        """
        Analyze job and save to database
        """
        analysis_data = self.analyze_job(job, user)
        
        # Get or create JobAnalysis record
        analysis, created = JobAnalysis.objects.get_or_create(job=job)
        
        # Update fields
        analysis.extracted_skills = analysis_data.get('extracted_skills', [])
        analysis.extracted_education = analysis_data.get('extracted_education', [])
        analysis.extracted_experience = analysis_data.get('extracted_experience', {})
        
        # Match info
        analysis.match_score = analysis_data.get('match_info', {}).get('match_score')
