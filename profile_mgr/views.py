"""
Views for Profile Manager Module
Handles user profile, skills, education, experience management
"""
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from django.core.paginator import Paginator
from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from .models import (
    UserProfile, Education, WorkExperience, Skill, Project, 
    UserDocument, JobPreference
)
from portal_mgr.models import JobPortal, PortalCredential
from job_finder.models import JobListing, SavedJob
from job_finder.scraper import JobScraperService
from job_finder.ai_integration import AIJobMatcher, get_top_matching_jobs
from auto_apply.models import JobApplication
from auto_apply.services import verify_portal_credentials, VerificationStatus
import requests
from bs4 import BeautifulSoup
import time
import hashlib

logger = logging.getLogger(__name__)


def home(request):
    """Home page"""
    return render(request, 'profile_mgr/home.html')


def register(request):
    """User registration"""
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password1 = request.POST.get('password1')
        password2 = request.POST.get('password2')
        
        if password1 != password2:
            messages.error(request, "Passwords don't match")
            return redirect('register')
        
        from django.contrib.auth.models import User
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect('register')
        
        if User.objects.filter(email=email).exists():
            messages.error(request, "Email already registered")
            return redirect('register')
        
        # Create user
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password1
        )
        
        login(request, user)
        messages.success(request, "Registration successful!")
        return redirect('dashboard')
    
    return render(request, 'profile_mgr/register.html')


@login_required
def dashboard(request):
    """User dashboard"""
    profile = request.user.profile
    
    # Get stats
    from auto_apply.models import ApplicationStats
    
    try:
        stats = request.user.application_stats
    except ApplicationStats.DoesNotExist:
        stats = None
    
    # Get recent applications
    recent_applications = JobApplication.objects.filter(
        user=request.user
    )[:5]
    
    # Get saved jobs count
    saved_jobs_count = SavedJob.objects.filter(user=request.user).count()
    
    # Get top matching jobs using AI
    top_matching_jobs = get_top_matching_jobs(request.user, limit=5)
    
    # Get recent jobs
    recent_jobs = JobListing.objects.filter(status='active')[:5]
    
    # Get agent status
    try:
        from agent.agent import JobSearchAgent
        agent = JobSearchAgent(request.user)
        agent_status = agent.get_status()
    except Exception as e:
        logger.warning(f"Could not get agent status: {e}")
        agent_status = {
            'status': 'idle',
            'is_enabled': False,
            'total_runs': 0,
            'total_applications': 0,
            'current_streak': 0,
            'applications_today': 0,
            'keywords': '',
            'schedule': 'manual'
        }
    
    context = {
        'profile': profile,
        'stats': stats,
        'recent_applications': recent_applications,
        'saved_jobs_count': saved_jobs_count,
        'recent_jobs': recent_jobs,
        'top_matching_jobs': top_matching_jobs,
        'agent_status': agent_status,
    }
    
    return render(request, 'profile_mgr/dashboard.html', context)


@login_required
def profile_edit(request):
    """Edit user profile"""
    profile = request.user.profile
    
    if request.method == 'POST':
        # Update user
        user = request.user
        user.first_name = request.POST.get('first_name', '')
        user.last_name = request.POST.get('last_name', '')
        user.email = request.POST.get('email', '')
        user.save()
        
        # Update profile
        profile.phone = request.POST.get('phone', '')
        profile.location = request.POST.get('location', '')
        profile.headline = request.POST.get('headline', '')
        profile.summary = request.POST.get('summary', '')
        profile.years_of_experience = request.POST.get('years_of_experience', 0)
        profile.save()
        
        messages.success(request, "Profile updated!")
        return redirect('profile_edit')
    
    return render(request, 'profile_mgr/profile_edit.html', {'profile': profile})


@login_required
def upload_resume(request):
    """Upload user resume"""
    if request.method == 'POST':
        profile = request.user.profile
        if 'resume' in request.FILES:
            profile.resume = request.FILES['resume']
            profile.save()
            messages.success(request, "Resume uploaded!")
        return redirect('profile_edit')
    return redirect('profile_edit')


@login_required
def get_profile_json(request):
    """Get profile as JSON"""
    profile = request.user.profile
    data = {
        'name': profile.full_name,
        'email': request.user.email,
        'phone': profile.phone,
        'location': profile.location,
        'headline': profile.headline,
        'summary': profile.summary,
        'skills': list(profile.skills.values('name', 'proficiency')),
        'experiences': list(profile.experiences.values('job_title', 'company_name', 'start_date', 'end_date')),
        'educations': list(profile.educations.values('degree', 'field_of_study', 'institution')),
    }
    return JsonResponse(data)


@login_required
def profile_preview(request):
    """Preview profile as others would see it"""
    profile = request.user.profile
    
    context = {
        'profile': profile,
        'skills': profile.skills.all(),
        'educations': profile.educations.all(),
        'experiences': profile.experiences.all(),
        'projects': profile.projects.all(),
    }
    
    return render(request, 'profile_mgr/profile_preview.html', context)


@login_required
def resume_builder(request):
    """Resume builder"""
    profile = request.user.profile
    
    context = {
        'profile': profile,
        'skills': profile.skills.all(),
        'experiences': profile.experiences.all(),
        'educations': profile.educations.all(),
        'projects': profile.projects.all(),
    }
    
    return render(request, 'profile_mgr/resume_builder.html', context)


@login_required
def download_resume(request):
    """Download resume as text file"""
    profile = request.user.profile
    
    # Build resume content
    content = []
    content.append(profile.full_name.upper())
    content.append("=" * 50)
    content.append(f"Email: {request.user.email}")
    if profile.phone:
        content.append(f"Phone: {profile.phone}")
    if profile.location:
        content.append(f"Location: {profile.location}")
    content.append("")
    
    if profile.headline:
        content.append("HEADLINE")
        content.append("-" * 30)
        content.append(profile.headline)
        content.append("")
    
    if profile.summary:
        content.append("SUMMARY")
        content.append("-" * 30)
        content.append(profile.summary)
        content.append("")
    
    skills = profile.skills.all()
    if skills:
        content.append("SKILLS")
        content.append("-" * 30)
        content.append(", ".join([s.name for s in skills]))
        content.append("")
    
    experiences = profile.experiences.all()
    if experiences:
        content.append("WORK EXPERIENCE")
        content.append("-" * 30)
        for exp in experiences:
            content.append(f"{exp.job_title} at {exp.company_name}")
            date_range = f"{exp.start_date.strftime('%b %Y')} - "
            date_range += "Present" if exp.is_current else exp.end_date.strftime('%b %Y')
            content.append(date_range)
            if exp.description:
                content.append(exp.description)
            content.append("")
    
    educations = profile.educations.all()
    if educations:
        content.append("EDUCATION")
        content.append("-" * 30)
        for edu in educations:
            content.append(f"{edu.get_degree_display()} in {edu.field_of_study}")
            content.append(edu.institution)
            if edu.grade:
                content.append(f"Grade: {edu.grade}")
            content.append("")
    
    projects = profile.projects.all()
    if projects:
        content.append("PROJECTS")
        content.append("-" * 30)
        for proj in projects:
            content.append(proj.name)
            if proj.technologies_used:
                content.append(f"Technologies: {proj.technologies_used}")
            content.append(proj.description)
            content.append("")
    
    # Create response
    response = HttpResponse("\n".join(content), content_type='text/plain')
    response['Content-Disposition'] = f'attachment; filename="{profile.full_name}_resume.txt"'
    return response


@login_required
def manage_skills(request):
    """Manage user skills"""
    profile = request.user.profile
    
    if request.method == 'POST':
        skill_name = request.POST.get('skill_name')
        category = request.POST.get('category', 'technical')
        proficiency = request.POST.get('proficiency', 'intermediate')
        
        if skill_name:
            Skill.objects.get_or_create(
                profile=profile,
                name=skill_name,
                defaults={
                    'category': category,
                    'proficiency': proficiency
                }
            )
            messages.success(request, "Skill added!")
        
        return redirect('manage_skills')
    
    skills = profile.skills.all()
    return render(request, 'profile_mgr/skills.html', {'skills': skills})


@login_required
def delete_skill(request, skill_id):
    """Delete skill"""
    skill = get_object_or_404(Skill, id=skill_id, profile=request.user.profile)
    skill.delete()
    messages.success(request, "Skill deleted!")
    return redirect('manage_skills')


@login_required
def manage_education(request):
    """Manage education"""
    profile = request.user.profile
    
    if request.method == 'POST':
        degree = request.POST.get('degree')
        field_of_study = request.POST.get('field_of_study')
        institution = request.POST.get('institution')
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if degree and field_of_study and institution and start_date:
            Education.objects.create(
                profile=profile,
                degree=degree,
                field_of_study=field_of_study,
                institution=institution,
                start_date=start_date,
                end_date=end_date or None
            )
            messages.success(request, "Education added!")
        
        return redirect('manage_education')
    
    educations = profile.educations.all()
    return render(request, 'profile_mgr/education.html', {'educations': educations})


@login_required
def delete_education(request, education_id):
    """Delete education"""
    education = get_object_or_404(Education, id=education_id, profile=request.user.profile)
    education.delete()
    messages.success(request, "Education deleted!")
    return redirect('manage_education')


@login_required
def manage_experience(request):
    """Manage work experience"""
    profile = request.user.profile
    
    if request.method == 'POST':
        company_name = request.POST.get('company_name')
        job_title = request.POST.get('job_title')
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if company_name and job_title and start_date:
            WorkExperience.objects.create(
                profile=profile,
                company_name=company_name,
                job_title=job_title,
                start_date=start_date,
                end_date=end_date or None
            )
            messages.success(request, "Experience added!")
        
        return redirect('manage_experience')
    
    experiences = profile.experiences.all()
    return render(request, 'profile_mgr/experience.html', {'experiences': experiences})


@login_required
def delete_experience(request, experience_id):
    """Delete experience"""
    experience = get_object_or_404(WorkExperience, id=experience_id, profile=request.user.profile)
    experience.delete()
    messages.success(request, "Experience deleted!")
    return redirect('manage_experience')


@login_required
def manage_projects(request):
    """Manage projects"""
    profile = request.user.profile
    
    if request.method == 'POST':
        name = request.POST.get('name')
        description = request.POST.get('description')
        
        if name and description:
            Project.objects.create(
                profile=profile,
                name=name,
                description=description,
                technologies_used=request.POST.get('technologies', ''),
                url=request.POST.get('url', '')
            )
            messages.success(request, "Project added!")
        
        return redirect('manage_projects')
    
    projects = profile.projects.all()
    return render(request, 'profile_mgr/projects.html', {'projects': projects})


@login_required
def delete_project(request, project_id):
    """Delete project"""
    project = get_object_or_404(Project, id=project_id, profile=request.user.profile)
    project.delete()
    messages.success(request, "Project deleted!")
    return redirect('manage_projects')


@login_required
def job_preferences(request):
    """Manage job preferences"""
    profile = request.user.profile
    
    preferences = profile.preferences.first()
    if not preferences:
        preferences = JobPreference.objects.create(profile=profile)
    
    if request.method == 'POST':
        preferences.job_type = request.POST.get('job_type', '')
        preferences.work_mode = request.POST.get('work_mode', '')
        preferences.preferred_locations = request.POST.get('preferred_locations', '')
        preferences.expected_salary_min = request.POST.get('expected_salary_min') or None
        preferences.expected_salary_max = request.POST.get('expected_salary_max') or None
        preferences.currency = request.POST.get('currency', 'USD')
        preferences.immediate_joining = request.POST.get('immediate_joining') == 'on'
        preferences.notice_period_days = request.POST.get('notice_period_days') or None
        preferences.keywords = request.POST.get('keywords', '')
        preferences.save()
        
        messages.success(request, "Preferences updated!")
        return redirect('job_preferences')
    
    return render(request, 'profile_mgr/preferences.html', {
        'preferences': preferences,
        'job_types': JobPreference.JOB_TYPES,
        'work_modes': JobPreference.WORK_MODES
    })


# ==================== PORTAL & JOB AGENT VIEWS ====================

@login_required
def portal_connections(request):
    """View all connected job portals"""
    credentials = PortalCredential.objects.filter(
        user=request.user, is_active=True
    ).select_related('portal')
    
    # Get available portals
    available_portals = JobPortal.objects.filter(status='active')
    
    context = {
        'credentials': credentials,
        'available_portals': available_portals,
    }
    return render(request, 'profile_mgr/portal_connections.html', context)


@login_required
def connect_portal(request):
    """Connect a new job portal with credentials"""
    if request.method == 'POST':
        portal_id = request.POST.get('portal_id')
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        if not portal_id or not username or not password:
            messages.error(request, "Please fill all fields")
            return redirect('portal_connections')
        
        try:
            portal = JobPortal.objects.get(id=portal_id)
            
            # Create or update credential
            credential, created = PortalCredential.objects.update_or_create(
                user=request.user,
                portal=portal,
                defaults={
                    'username': username,
                    'status': 'pending'
                }
            )
            credential.set_password(password)
            credential.save()
            
            # Trigger verification in background (non-blocking for user)
            # Verification will update status based on result
            try:
                result = verify_portal_credentials(credential.id)
                
                if result.status == VerificationStatus.VERIFIED:
                    messages.success(request, f"{portal.name} connected and verified successfully!")
                elif result.status == VerificationStatus.OTP_PENDING:
                    messages.info(request, f"{portal.name} credentials saved. Please enter the verification code sent to your {portal.portal_type}.")
                elif result.status == VerificationStatus.RATE_LIMITED:
                    messages.warning(request, f"{portal.name} credentials saved. Verification will complete shortly - please check back in a minute.")
                else:
                    messages.warning(request, f"{portal.name} credentials saved but verification failed: {result.message}")
            except Exception as e:
                logger.error(f"Portal verification error: {e}")
                messages.warning(request, f"{portal.name} credentials saved. Verification will be attempted automatically.")
                
        except JobPortal.DoesNotExist:
            messages.error(request, "Invalid portal selected")
    
    return redirect('portal_connections')


@login_required
def verify_otp(request):
    """Verify OTP code for portal requiring 2FA"""
    if request.method == 'POST':
        credential_id = request.POST.get('credential_id')
        otp_code = request.POST.get('otp_code')
        
        if not credential_id or not otp_code:
            messages.error(request, "Missing credential or OTP code")
            return redirect('portal_connections')
        
        try:
            credential = PortalCredential.objects.get(
                id=credential_id, 
                user=request.user,
                otp_pending=True
            )
            
            from auto_apply.services import PortalVerifier
            verifier = PortalVerifier()
            result = verifier.apply_otp_verification(credential, otp_code)
            
            if result.status == VerificationStatus.VERIFIED:
                messages.success(request, f"{credential.portal.name} verified successfully!")
            else:
                messages.error(request, f"OTP verification failed: {result.message}")
                
        except PortalCredential.DoesNotExist:
            messages.error(request, "Credential not found or not pending OTP")
        except Exception as e:
            logger.error(f"OTP verification error: {e}")
            messages.error(request, "OTP verification failed")
    
    return redirect('portal_connections')


@login_required
def disconnect_portal(request, credential_id):
    """Disconnect a job portal"""
    credential = get_object_or_404(
        PortalCredential, id=credential_id, user=request.user
    )
    credential.is_active = False
    credential.save()
    messages.success(request, f"{credential.portal.name} disconnected!")
    return redirect('portal_connections')


@login_required
def scan_jobs(request):
    """Scan for jobs from connected portals"""
    if request.method == 'POST':
        keywords = request.POST.get('keywords', '')
        location = request.POST.get('location', '')
        
        # Get user's preferences
        profile = request.user.profile
        preferences = profile.preferences.first()
        
        if not keywords and preferences and preferences.keywords:
            keywords = preferences.keywords
        if not location and preferences and preferences.preferred_locations:
            location = preferences.preferred_locations
        
        jobs_found = []
        
        # Get active portal credentials
        credentials = PortalCredential.objects.filter(
            user=request.user, is_active=True, status='verified'
        ).select_related('portal')
        
        # Use new JobScraperService for scraping
        scraper_service = JobScraperService()
        
        for cred in credentials:
            portal = cred.portal
            
            # Scrape jobs using the new service
            try:
                scraped_jobs = scraper_service.scrape_portal(
                    portal_type=portal.portal_type,
                    keywords=keywords,
                    location=location,
                    user_credentials=cred,
                    max_jobs=20
                )
                jobs_found.extend(scraped_jobs)
                logger.info(f"Scraped {len(scraped_jobs)} jobs from {portal.name}")
            except Exception as e:
                logger.error(f"Error scraping {portal.name}: {e}")
                messages.warning(request, f"Error scraping {portal.name}. Please try again.")
        
        # Filter out fake jobs for the count
        real_jobs = [j for j in jobs_found if not j.is_fake]
        
        if real_jobs:
            messages.success(request, f"Found {len(real_jobs)} real jobs!")
        else:
            messages.info(request, "No new jobs found. Try different keywords or locations.")
        
        # Redirect to jobs listing
        return redirect('job_listings')
    
    return render(request, 'profile_mgr/scan_jobs.html')


def scrape_linkedin_jobs(keywords, location):
    """Scrape jobs from LinkedIn (simplified - use Selenium for production)"""
    jobs = []
    # LinkedIn has strong anti-scraping - use automation.py with Selenium
    return jobs


def scrape_naukri_jobs(keywords, location):
    """Scrape jobs from Naukri.com"""
    jobs = []
    try:
        base_url = "https://www.naukri.com/jobs-in-"
        if location:
            base_url += location.replace(' ', '-')
        else:
            base_url += "bangalore"
        
        if keywords:
            kw = keywords.replace(' ', '-')
            base_url += f"-{kw}"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(base_url, headers=headers, timeout=10)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find job cards
            job_cards = soup.select('.jobTuple')[:20]
            
            for card in job_cards:
                try:
                    title_elem = card.select_one('.title')
                    company_elem = card.select_one('.companyInfo')
                    location_elem = card.select_one('.location')
                    
                    if title_elem:
                        job = {
                            'title': title_elem.text.strip(),
                            'company': company_elem.text.strip() if company_elem else 'Unknown',
                            'location': location_elem.text.strip() if location_elem else '',
                            'description': '',
                            'url': title_elem.get('href', ''),
                        }
                        jobs.append(job)
                except Exception:
                    continue
    except Exception as e:
        print(f"Naukri scrape error: {e}")
    
    return jobs


def scrape_indeed_jobs(keywords, location):
    """Scrape jobs from Indeed.com"""
    jobs = []
    try:
        base_url = "https://www.indeed.com/jobs"
        params = []
        if keywords:
            params.append(f"q={keywords.replace(' ', '+')}")
        if location:
            params.append(f"l={location.replace(' ', '+')}")
        
        if params:
            base_url += "?" + "&".join(params)
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(base_url, headers=headers, timeout=10)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            job_cards = soup.select('.jobsearch-ResultsList > li')[:20]
            
            for card in job_cards:
                try:
                    title_elem = card.select_one('.jobTitle')
                    company_elem = card.select_one('.companyName')
                    location_elem = card.select_one('.companyLocation')
                    
                    if title_elem:
                        job = {
                            'title': title_elem.text.strip(),
                            'company': company_elem.text.strip() if company_elem else 'Unknown',
                            'location': location_elem.text.strip() if location_elem else '',
                            'description': '',
                            'url': 'https://www.indeed.com' + card.select_one('a').get('href', ''),
                        }
                        jobs.append(job)
                except Exception:
                    continue
    except Exception as e:
        print(f"Indeed scrape error: {e}")
    
    return jobs


@login_required
def job_listings(request):
    """Show all available job listings with AI match scores"""
    jobs = JobListing.objects.filter(
        status='active', is_fake=False
    ).select_related('portal').order_by('-scraped_at')[:50]
    
    # Get user's saved jobs
    saved_job_ids = SavedJob.objects.filter(
        user=request.user
    ).values_list('job_id', flat=True)
    
    # Calculate match scores for each job
    matcher = AIJobMatcher(request.user)
    job_matches = []
    
    for job in jobs:
        match_info = matcher.calculate_job_match(job)
        recommendation = 'apply' if match_info['match_score'] >= 70 else (
            'consider' if match_info['match_score'] >= 50 else 'skip'
        )
        job_matches.append({
            'job': job,
            'match_score': match_info['match_score'],
            'matched_skills': match_info['matched_skills'],
            'missing_skills': match_info['missing_skills'],
            'recommended_skills': match_info['recommended_skills'],
            'recommendation': recommendation
        })
    
    # Sort by match score
    job_matches.sort(key=lambda x: x['match_score'], reverse=True)
    
    context = {
        'jobs': jobs,
        'job_matches': job_matches,
        'saved_job_ids': list(saved_job_ids),
    }
    return render(request, 'profile_mgr/job_listings.html', context)


@login_required
def save_job(request, job_id):
    """Save a job for later"""
    job = get_object_or_404(JobListing, id=job_id)
    
    saved_job, created = SavedJob.objects.get_or_create(
        user=request.user,
        job=job
    )
    
    if created:
        messages.success(request, f"Job '{job.title}' saved!")
    else:
        messages.info(request, "Job already saved")
    
    return redirect('job_listings')


@login_required
def apply_to_job(request, job_id):
    """Apply to a specific job"""
    job = get_object_or_404(JobListing, id=job_id)
    
    # Check if already applied
    existing = JobApplication.objects.filter(
        user=request.user, job=job
    ).first()
    
    if existing:
        messages.info(request, "You've already applied to this job")
        return redirect('job_listings')
    
    # Create application
    application = JobApplication.objects.create(
        user=request.user,
        job=job,
        status='applied',
        applied_at=timezone.now()
    )
    
    messages.success(request, f"Applied to {job.title} at {job.company}!")
    return redirect('dashboard')


@login_required
def auto_apply_jobs(request):
    """Automatically apply to matching jobs using real Selenium automation"""
    from auto_apply.auto_apply_service import AutoApplyService
    
    # Get user's profile and preferences
    profile = request.user.profile
    
    if not profile.resume:
        messages.error(request, "Please upload your resume first!")
        return redirect('dashboard')
    
    # Get active credentials
    credentials = PortalCredential.objects.filter(
        user=request.user, is_active=True, status='verified'
    ).select_related('portal')
    
    if not credentials:
        messages.error(request, "Please connect and verify at least one job portal first!")
        return redirect('portal_connections')
    
    # Get max applications from request or use default
    max_applications = int(request.GET.get('max', 10))
    max_applications = min(max(max_applications, 1), 20)  # Limit between 1 and 20
    
    # Run auto-apply
    try:
        service = AutoApplyService(request.user)
        result = service.auto_apply_jobs(max_applications=max_applications)
        
        if result['success']:
            applied = result['applied']
            failed = result['failed']
            
            if applied > 0:
                messages.success(request, f"Successfully applied to {applied} jobs!")
            else:
                messages.info(request, result.get('message', 'No applications were submitted.'))
            
            # Add failed count info
            if failed > 0:
                messages.warning(request, f"{failed} applications failed. Some jobs may require manual application.")
        else:
            messages.error(request, result.get('message', 'Auto-apply failed'))
            
    except Exception as e:
        logger.error(f"Auto-apply error: {e}")
        messages.error(request, f"An error occurred during auto-apply: {str(e)}")
    
    return redirect('dashboard')
