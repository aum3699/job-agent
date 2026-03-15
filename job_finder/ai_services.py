"""
AI Services for Job Finder Module
Includes skill matching, fake job detection, and job analysis
"""
import re
import json
from typing import List, Dict, Tuple, Optional
from django.conf import settings
import spacy


class SkillMatcher:
    """AI-powered skill matching between resume and job requirements"""
    
    # Common skill variations mapping
    SKILL_ALIASES = {
        'python': ['python', 'python programming', 'python3'],
        'java': ['java', 'java programming', 'java development'],
        'javascript': ['javascript', 'js', 'ecmascript'],
        'machine learning': ['machine learning', 'ml', 'ml algorithms'],
        'deep learning': ['deep learning', 'dl', 'neural networks'],
        'data analysis': ['data analysis', 'data analytics', 'analyzing data'],
        'sql': ['sql', 'structured query language', 'mysql', 'postgresql'],
        'react': ['react', 'reactjs', 'react.js'],
        'angular': ['angular', 'angularjs', 'angular.js'],
        'vue': ['vue', 'vuejs', 'vue.js'],
        'node.js': ['node', 'nodejs', 'node.js', 'express'],
        'docker': ['docker', 'docker container', 'containerization'],
        'kubernetes': ['kubernetes', 'k8s', 'kubenetes'],
        'aws': ['aws', 'amazon web services', 'amazon aws'],
        'gcp': ['gcp', 'google cloud platform', 'google cloud'],
        'azure': ['azure', 'microsoft azure', 'azure cloud'],
        'nlp': ['nlp', 'natural language processing', 'text processing'],
        'computer vision': ['computer vision', 'cv', 'image processing'],
        'tableau': ['tableau', 'tableau visualization', 'tableau dashboard'],
        'power bi': ['power bi', 'powerbi', 'microsoft power bi'],
    }
    
    def __init__(self):
        """Load NLP model"""
        try:
            self.nlp = spacy.load('en_core_web_sm')
        except Exception as e:
            print(f"Warning: Could not load spaCy model: {e}")
            self.nlp = None
    
    def extract_skills_from_text(self, text: str) -> List[str]:
        """Extract skills from text using NLP"""
        if not text:
            return []
        
        text = text.lower()
        skills = set()
        
        # Use pattern matching for known skills
        for skill, aliases in self.SKILL_ALIASES.items():
            for alias in aliases:
                if alias in text:
                    skills.add(skill)
                    break
        
        # Use NLP for additional extraction
        if self.nlp:
            doc = self.nlp(text)
            # Extract noun chunks that might be skills
            for chunk in doc.noun_chunks:
                chunk_text = chunk.text.lower().strip()
                if len(chunk_text) > 2 and len(chunk_text) < 50:
                    # Check if it's likely a skill
                    if any(tech in chunk_text for tech in 
                           ['python', 'java', 'sql', 'aws', 'react', 'node', 
                            'docker', 'kubernetes', 'machine learning', 'data']):
                        skills.add(chunk_text)
        
        return list(skills)
    
    def calculate_match_score(
        self, 
        resume_skills: List[str], 
        job_skills: List[str]
    ) -> Tuple[float, List[str], List[str]]:
        """
        Calculate skill match score between resume and job
        Returns: (match_percentage, matched_skills, missing_skills)
        """
        if not job_skills:
            return 100.0, [], []
        
        # Normalize skills
        resume_skills_lower = [s.lower().strip() for s in resume_skills]
        job_skills_lower = [s.lower().strip() for s in job_skills]
        
        matched = []
        missing = []
        
        for job_skill in job_skills_lower:
            job_skill_normalized = job_skill.lower().strip()
            found = False
            
            # Check aliases
            aliases = self.SKILL_ALIASES.get(job_skill_normalized, [job_skill_normalized])
            
            for resume_skill in resume_skills_lower:
                for alias in aliases:
                    if alias in resume_skill or resume_skill in alias:
                        matched.append(job_skill)
                        found = True
                        break
                if found:
                    break
            
            if not found:
                missing.append(job_skill)
        
        # Calculate percentage
        total_required = len(job_skills)
        if total_required == 0:
            return 100.0, [], []
        
        match_percentage = (len(matched) / total_required) * 100
        match_percentage = min(100.0, match_percentage)  # Cap at 100
        
        return round(match_percentage, 2), matched, missing
    
    def get_recommended_skills(
        self, 
        job_skills: List[str], 
        resume_skills: List[str]
    ) -> List[str]:
        """Recommend skills to learn based on job requirements"""
        job_skills_lower = [s.lower() for s in job_skills]
        resume_skills_lower = [s.lower() for s in resume_skills]
        
        recommendations = []
        
        for job_skill in job_skills_lower:
            # Find related skills
            aliases = self.SKILL_ALIASES.get(job_skill, [job_skill])
            
            # Check if user has any of the aliases
            has_skill = any(
                any(alias in rs for rs in resume_skills_lower)
                for alias in aliases
            )
            
            if not has_skill:
                # Add this skill as recommendation
                if job_skill not in recommendations:
                    recommendations.append(job_skill)
        
        return recommendations[:5]  # Return top 5


class FakeJobDetector:
    """Detect fake job postings"""
    
    # Warning keywords (more comprehensive list)
    SCAM_KEYWORDS = {
        'high': [
            'registration fee', 'registration charges', 'processing fee',
            'security deposit', 'training fee', 'training charges',
            'advance payment', 'pay before interview', 'money refundable',
            'guaranteed job', 'no interview required', 'instant job',
            'pay to get job', 'pay for job', 'investment required',
            'business opportunity', 'work from home earning',
            'daily payment', 'weekly payment', 'easy money',
        ],
        'medium': [
            'urgent hiring', 'immediate joining', 'no experience needed',
            'age limit', 'freshers can apply', 'students only',
            'part time', 'free training', 'certificate provided',
            'contact immediately', 'whatsapp', 'telegram channel',
        ],
        'low': [
            'unlimited earning', 'fast track', 'quick results',
            'best in industry', 'great opportunity', 'amazing opportunity',
        ]
    }
    
    # Suspicious company patterns
    SUSPICIOUS_PATTERNS = [
        r'@gmail\.com$',  # Personal email instead of company
        r'@yahoo\.com$',
        r'@hotmail\.com$',
        r'^\d{10,}$',  # Phone numbers only
    ]
    
    def __init__(self):
        self.severity_weights = {
            'high': 1.0,
            'medium': 0.5,
            'low': 0.25
        }
    
    def analyze_job(
        self, 
        title: str, 
        description: str, 
        company: str = '',
        requirements: str = '',
        salary_min: int = None,
        salary_max: int = None
    ) -> Dict:
        """
        Analyze if a job is potentially fake
        Returns: dict with is_fake, risk_level, reasons
        """
        reasons = []
        risk_score = 0.0
        
        # Combine all text
        full_text = f"{title} {description} {requirements}".lower()
        
        # Check for scam keywords
        for severity, keywords in self.SCAM_KEYWORDS.items():
            for keyword in keywords:
                if keyword.lower() in full_text:
                    reasons.append(f"Found suspicious keyword: '{keyword}'")
                    risk_score += self.severity_weights[severity]
        
        # Check salary (too good to be true)
        if salary_min and salary_max:
            if salary_max > 200000:  # Over $200k for entry level might be suspicious
                reasons.append("Unusually high salary for typical position")
                risk_score += 0.3
        
        # Check for missing details
        if not company:
            reasons.append("No company name provided")
            risk_score += 0.2
        
        if len(description) < 100:
            reasons.append("Job description is too short")
            risk_score += 0.2
        
        # Check for vague requirements
        vague_terms = ['any graduate', 'freshers welcome', 'no skills needed']
        for term in vague_terms:
            if term in full_text:
                reasons.append(f"Vague requirement: '{term}'")
                risk_score += 0.15
        
        # Determine if fake
        is_fake = risk_score >= 0.5
        
        if risk_score >= 1.0:
            risk_level = 'critical'
        elif risk_score >= 0.7:
            risk_level = 'high'
        elif risk_score >= 0.4:
            risk_level = 'medium'
        else:
            risk_level = 'low'
        
        return {
            'is_fake': is_fake,
            'risk_level': risk_level,
            'risk_score': round(risk_score, 2),
            'reasons': reasons,
            'is_safe': not is_fake and risk_score < 0.3
        }
    
    def check_company_email(self, email: str) -> bool:
        """Check if company email looks suspicious"""
        if not email:
            return False
        
        email = email.lower()
        
        # Check against suspicious patterns
        for pattern in self.SUSPICIOUS_PATTERNS:
            if re.search(pattern, email):
                return True
        
        return False


class JobAnalyzer:
    """AI-powered job description analyzer"""
    
    def __init__(self):
        try:
            self.nlp = spacy.load('en_core_web_sm')
        except Exception:
            self.nlp = None
    
    def extract_requirements(self, job_description: str) -> Dict:
        """Extract structured requirements from job description"""
        if not job_description:
            return {}
        
        text = job_description.lower()
        
        # Extract skills (using SkillMatcher)
        skill_matcher = SkillMatcher()
        skills = skill_matcher.extract_skills_from_text(text)
        
        # Extract experience
        experience = self._extract_experience(text)
        
        # Extract education
        education = self._extract_education(text)
        
        # Extract keywords
        keywords = self._extract_keywords(text)
        
        return {
            'skills': skills,
            'experience': experience,
            'education': education,
            'keywords': keywords
        }
    
    def _extract_experience(self, text: str) -> Dict:
        """Extract experience requirements"""
        experience = {'min_years': 0, 'max_years': None}
        
        # Pattern for "X years" or "X-Y years"
        patterns = [
            r'(\d+)\+?\s*years?\s*(?:of\s*)?experience',
            r'(\d+)\s*-\s*(\d+)\s*years?\s*(?:of\s*)?experience',
            r'minimum\s*(\d+)\s*years?',
            r'(\d+)\s*years?\s*(?:of\s*)?(?:relevant|related)?\s*experience',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                groups = match.groups()
                if len(groups) == 1:
                    experience['min_years'] = int(groups[0])
                elif len(groups) == 2:
                    experience['min_years'] = int(groups[0])
                    experience['max_years'] = int(groups[1])
                break
        
        return experience
    
    def _extract_education(self, text: str) -> List[str]:
        """Extract education requirements"""
        education_levels = [
            'phd', "ph.d", 'doctorate',
            'masters', "master's", 'm.sc', 'mba',
            'bachelors', "bachelor's", 'b.sc', 'b.tech', 'be', 'b.e',
            'diploma',
            'high school', '12th', '10th'
        ]
        
        found = []
        for edu in education_levels:
            if edu in text:
                found.append(edu)
        
        return found
    
    def _extract_keywords(self, text: str) -> List[str]:
        """Extract important keywords"""
        if not self.nlp:
            return []
        
        doc = self.nlp(text)
        
        # Extract nouns and proper nouns
        keywords = []
        for token in doc:
            if token.pos_ in ['NOUN', 'PROPN'] and len(token.text) > 3:
                keywords.append(token.text)
        
        # Return most common
        from collections import Counter
        common = Counter(keywords).most_common(20)
        return [word for word, count in common]
    
    def generate_summary(self, job_data: Dict) -> str:
        """Generate AI summary of the job"""
        summary_parts = []
        
        # Role overview
        if job_data.get('title'):
            summary_parts.append(f"Role: {job_data['title']}")
        
        if job_data.get('company'):
            summary_parts.append(f"Company: {job_data['company']}")
        
        # Experience
        exp = job_data.get('experience', {})
        if exp.get('min_years'):
            if exp.get('max_years'):
                summary_parts.append(
                    f"Experience: {exp['min_years']}-{exp['max_years']} years"
                )
            else:
                summary_parts.append(f"Experience: {exp['min_years']}+ years")
        
        # Skills
        skills = job_data.get('skills', [])
        if skills:
            summary_parts.append(f"Key Skills: {', '.join(skills[:5])}")
        
        return " | ".join(summary_parts)


class CoverLetterGenerator:
    """Generate customized cover letters"""
    
    def __init__(self):
        self.templates = {
            'general': "I am writing to express my strong interest in the {position} role at {company}. With my background in {skills}, I am confident that I would be a valuable addition to your team.",
            
            'tech': "As a skilled {primary_skill} developer with {experience} years of experience, I am excited to apply for the {position} position at {company}. My technical expertise in {skills} aligns well with your requirements.",
            
            'fresher': "I am a recent {education} graduate eager to start my career as a {position} at {company}. Though I am at the beginning of my professional journey, I am passionate about {industry} and committed to continuous learning.",
        }
    
    def generate(
        self,
        job_title: str,
        company: str,
        skills: List[str],
        experience_years: int = 0,
        education: str = '',
        template_type: str = 'general'
    ) -> str:
        """Generate a customized cover letter"""
        
        # Select template
        template = self.templates.get(template_type, self.templates['general'])
        
        # Prepare variables
        primary_skill = skills[0] if skills else 'technical'
        skills_text = ', '.join(skills[:3]) if skills else 'various technologies'
        
        # Format template
        letter = template.format(
            position=job_title,
            company=company,
            primary_skill=primary_skill,
            experience=experience_years,
            skills=skills_text,
            education=education,
            industry='technology'
        )
        
        # Add closing
        closing = "\n\nI would welcome the opportunity to discuss how my skills and enthusiasm can contribute to your team's success.\n\nSincerely,\n[Your Name]"
        
        return letter + closing
