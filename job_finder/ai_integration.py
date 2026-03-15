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
        analysis.missing_critical_skills = analysis_data.get('missing_skills', [])
        analysis.recommended_skills = analysis_data.get('match_info', {}).get('recommended_skills', [])
        
        # Summary
        analysis.ai_summary = analysis_data.get('ai_summary', '')
        
        # Fake detection
        fake_detection = analysis_data.get('fake_detection', {})
        analysis.authenticity_score = 1.0 - fake_detection.get('risk_score', 0)
        
        # Pros and cons
        analysis.pros = self._generate_pros(analysis_data)
        analysis.cons = self._generate_cons(analysis_data)
        
        # Completeness score
        analysis.completeness_score = self._calculate_completeness(job)
        
        analysis.save()
        
        return analysis
    
    def _generate_pros(self, analysis_data: Dict) -> List[str]:
        """Generate list of pros"""
        pros = []
        
        match_info = analysis_data.get('match_info', {})
        if match_info.get('match_score', 0) >= 70:
            pros.append("High skill match")
        
        if match_info.get('match_score', 0) >= 50:
            pros.append("Moderate skill match")
        
        fake_detection = analysis_data.get('fake_detection', {})
        if fake_detection.get('is_safe'):
            pros.append("Verified/legitimate posting")
        
        extracted = analysis_data.get('extracted_experience', {})
        if extracted.get('min_years', 0) <= 3:
            pros.append("Entry-level friendly")
        
        return pros[:5]
    
    def _generate_cons(self, analysis_data: Dict) -> List[str]:
        """Generate list of cons"""
        cons = []
        
        match_info = analysis_data.get('match_info', {})
        missing_skills = match_info.get('missing_skills', [])
        if len(missing_skills) > 3:
            cons.append(f"Missing {len(missing_skills)} key skills")
        
        fake_detection = analysis_data.get('fake_detection', {})
        if fake_detection.get('risk_level') in ['medium', 'high']:
            cons.append("Potential red flags")
        
        if match_info.get('match_score', 0) < 30:
            cons.append("Low skill match")
        
        return cons[:5]
    
    def _calculate_completeness(self, job: JobListing) -> float:
        """Calculate job posting completeness score"""
        score = 0
        total = 10
        
        if job.title:
            score += 1
        if job.company:
            score += 1
        if job.location:
            score += 1
        if job.description and len(job.description) > 200:
            score += 2
        if job.requirements:
            score += 1
        if job.responsibilities:
            score += 1
        if job.skills_required:
            score += 1
        if job.is_salary_disclosed:
            score += 1
        if job.posted_date:
            score += 1
        
        return (score / total) * 100


class CoverLetterService:
    """
    Generate personalized cover letters for job applications
    """
    
    def __init__(self):
        self.generator = CoverLetterGenerator()
    
    def generate_cover_letter(
        self, 
        user: User, 
        job: JobListing,
        template_type: str = 'general'
    ) -> str:
        """
        Generate a tailored cover letter for the user and job
        """
        # Get user profile data
        try:
            profile = user.profile
        except UserProfile.DoesNotExist:
            return self._generate_generic_letter(job)
        
        # Get skills
        skills = list(profile.skills.values_list('name', flat=True))
        
        # Get experience years
        experience_years = profile.years_of_experience or 0
        
        # Get education
        education = profile.educations.first()
        education_text = ""
        if education:
            education_text = f"{education.degree} in {education.field_of_study}"
        
        # Determine template type based on experience
        if experience_years < 1:
            template_type = 'fresher'
        elif skills and any(s.lower() in ['python', 'java', 'javascript', 'react', 'node']
                            for s in skills):
            template_type = 'tech'
        
        # Extract job skills for the letter
        job_skills = job.skills_list
        if not job_skills:
            matcher = SkillMatcher()
            job_skills = matcher.extract_skills_from_text(
                f"{job.description} {job.requirements}"
            )
        
        # Merge user skills with job requirements
        relevant_skills = [s for s in skills if s.lower() in 
                          [js.lower() for js in job_skills]] if job_skills else skills
        
        # Generate the letter
        letter = self.generator.generate(
            job_title=job.title,
            company=job.company,
            skills=relevant_skills[:5] if relevant_skills else skills[:3],
            experience_years=experience_years,
            education=education_text,
            template_type=template_type
        )
        
        # Add personalized opening
        personalized_opening = f"Dear Hiring Manager,\n\n"
        
        # Try to get recruiter name if available
        # For now, use generic greeting
        
        return personalized_opening + letter
    
    def _generate_generic_letter(self, job: JobListing) -> str:
        """Generate a basic cover letter if no user profile"""
        return f"""Dear Hiring Manager,

I am writing to express my strong interest in the {job.title} position at {job.company}. With my background and skills, I believe I would be a valuable addition to your team.

I am excited about this opportunity and would welcome the chance to discuss how my abilities align with your requirements.

Sincerely,
[Your Name]"""
    
    def generate_and_save(
        self, 
        user: User, 
        job: JobListing
    ) -> Tuple[str, 'UserDocument']:
        """
        Generate cover letter and save as user document
        """
        letter = self.generate_cover_letter(user, job)
        
        # Optionally save as document
        # This would require file handling which can be added later
        
        return letter, None


class ResumeTailoringService:
    """
    Tailor resume content for specific job applications
    """
    
    def __init__(self):
        self.skill_matcher = SkillMatcher()
    
    def tailor_resume(
        self, 
        user: User, 
        job: JobListing
    ) -> Dict:
        """
        Modify resume content for a specific job
        
        Returns:
            Dict with tailored sections
        """
        # Get user profile
        try:
            profile = user.profile
        except UserProfile.DoesNotExist:
            return {'error': 'No profile found'}
        
        # Extract job keywords
        job_keywords = self._extract_job_keywords(job)
        
        # Get user's sections
        user_skills = list(profile.skills.values_list('name', flat=True))
        experiences = profile.experiences.all()
        projects = profile.projects.all()
        
        # Reorder and highlight matching skills
        matched_skills = []
        other_skills = []
        for skill in user_skills:
            skill_lower = skill.lower()
            if any(kw in skill_lower or skill_lower in kw for kw in job_keywords):
                matched_skills.append(skill)
            else:
                other_skills.append(skill)
        
        # Reorder experience by relevance
        tailored_experiences = self._tailor_experiences(
            experiences, job_keywords
        )
        
        # Reorder projects by relevance
        tailored_projects = self._tailor_projects(
            projects, job_keywords
        )
        
        # Generate tailored summary
        tailored_summary = self._generate_tailored_summary(
            profile, matched_skills, job
        )
        
        return {
            'summary': tailored_summary,
            'skills': {
                'matched': matched_skills,
                'other': other_skills
            },
            'experiences': tailored_experiences,
            'projects': tailored_projects,
            'job_keywords': job_keywords
        }
    
    def _extract_job_keywords(self, job: JobListing) -> List[str]:
        """Extract important keywords from job"""
        text = f"{job.title} {job.description} {job.requirements} {job.responsibilities}"
        
        # Use skill matcher to extract skills
        skills = self.skill_matcher.extract_skills_from_text(text)
        
        # Use job analyzer for additional keywords
        analyzer = JobAnalyzer()
        requirements = analyzer.extract_requirements(text)
        
        keywords = skills + requirements.get('keywords', [])
        
        # Add title words
        title_words = job.title.lower().split()
        keywords.extend([w for w in title_words if len(w) > 3])
        
        return list(set(keywords))
    
    def _tailor_experiences(self, experiences, job_keywords: List[str]) -> List[Dict]:
        """Reorder experiences by relevance to job"""
        tailored = []
        
        for exp in experiences:
            relevance_score = 0
            exp_text = f"{exp.description} {exp.job_title}".lower()
            
            for keyword in job_keywords:
                if keyword.lower() in exp_text:
                    relevance_score += 1
            
            tailored.append({
                'experience': exp,
                'relevance_score': relevance_score
            })
        
        # Sort by relevance
        tailored.sort(key=lambda x: x['relevance_score'], reverse=True)
        
        return tailored
    
    def _tailor_projects(self, projects, job_keywords: List[str]) -> List[Dict]:
        """Reorder projects by relevance to job"""
        tailored = []
        
        for proj in projects:
            relevance_score = 0
            proj_text = f"{proj.description} {proj.technologies_used}".lower()
            
            for keyword in job_keywords:
                if keyword.lower() in proj_text:
                    relevance_score += 1
            
            tailored.append({
                'project': proj,
                'relevance_score': relevance_score
            })
        
        # Sort by relevance
        tailored.sort(key=lambda x: x['relevance_score'], reverse=True)
        
        return tailored
    
    def _generate_tailored_summary(
        self, 
        profile: UserProfile, 
        matched_skills: List[str],
        job: JobListing
    ) -> str:
        """Generate a tailored professional summary"""
        summary_parts = []
        
        # Current role/headline
        if profile.headline:
            summary_parts.append(profile.headline)
        
        # Key skills matching the job
        if matched_skills:
            skills_text = ", ".join(matched_skills[:5])
            summary_parts.append(
                f"Proficient in {skills_text}"
            )
        
        # Experience
        if profile.years_of_experience:
            summary_parts.append(
                f"with {profile.years_of_experience} years of experience"
            )
        
        # Current summary if available
        if profile.summary:
            summary_parts.append(f"Specialized in {profile.summary[:100]}...")
        
        return ". ".join(summary_parts) + "."


def get_top_matching_jobs(user: User, limit: int = 10) -> List[Dict]:
    """
    Helper function to get top matching jobs for a user
    
    Returns list of dicts with job and match details
    """
    matcher = AIJobMatcher(user)
    matches = matcher.get_matching_jobs(min_match_score=0, limit=limit)
    
    results = []
    for job, score, matched, missing in matches:
        results.append({
            'job': job,
            'match_score': score,
            'matched_skills': matched,
            'missing_skills': missing,
            'recommendation': 'apply' if score >= 70 else ('consider' if score >= 50 else 'skip')
        })
    
    return results


def analyze_job_with_cache(job: JobListing, user: Optional[User] = None) -> Dict:
    """
    Analyze job with caching
    """
    service = JobAnalysisService()
    return service.analyze_job(job, user)
