"""
URL configuration for Profile Manager Module
"""
from django.urls import path
from django.contrib.auth import views as auth_views

from . import views

urlpatterns = [
    # Home
    path('', views.home, name='home'),
    path('register/', views.register, name='register'),
    
    # Auth
    path('login/', auth_views.LoginView.as_view(
        template_name='profile_mgr/login.html'
    ), name='login'),
    path('logout/', auth_views.LogoutView.as_view(
        next_page='home'
    ), name='logout'),
    
    # Dashboard
    path('dashboard/', views.dashboard, name='dashboard'),
    
    # Profile
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('profile/preview/', views.profile_preview, name='profile_preview'),
    path('profile/upload-resume/', views.upload_resume, name='upload_resume'),
    path('profile/json/', views.get_profile_json, name='profile_json'),
    path('profile/resume-builder/', views.resume_builder, name='resume_builder'),
    path('profile/resume-download/', views.download_resume, name='download_resume'),
    
    # Skills
    path('skills/', views.manage_skills, name='manage_skills'),
    path('skills/delete/<int:skill_id>/', views.delete_skill, name='delete_skill'),
    
    # Education
    path('education/', views.manage_education, name='manage_education'),
    path('education/delete/<int:education_id>/', views.delete_education, name='delete_education'),
    
    # Experience
    path('experience/', views.manage_experience, name='manage_experience'),
    path('experience/delete/<int:experience_id>/', views.delete_experience, name='delete_experience'),
    
    # Projects
    path('projects/', views.manage_projects, name='manage_projects'),
    path('projects/delete/<int:project_id>/', views.delete_project, name='delete_project'),
    
    # Preferences
    path('preferences/', views.job_preferences, name='job_preferences'),
    
    # Portal Connections
    path('portals/', views.portal_connections, name='portal_connections'),
    path('portals/connect/', views.connect_portal, name='connect_portal'),
    path('portals/disconnect/<int:credential_id>/', views.disconnect_portal, name='disconnect_portal'),
    path('portals/verify-otp/', views.verify_otp, name='verify_otp'),
    
    # Job Scanning
    path('jobs/scan/', views.scan_jobs, name='scan_jobs'),
    path('jobs/', views.job_listings, name='job_listings'),
    path('jobs/save/<int:job_id>/', views.save_job, name='save_job'),
    path('jobs/apply/<int:job_id>/', views.apply_to_job, name='apply_to_job'),
    path('jobs/auto-apply/', views.auto_apply_jobs, name='auto_apply_jobs'),
]
