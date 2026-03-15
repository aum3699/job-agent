"""
Agent Views
API endpoints for AI Agent control and configuration
"""
import json
import logging
from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.conf import settings

from agent.agent import JobSearchAgent, run_agent_for_user
from agent.models import AgentConfig, AgentRun, AgentLog

logger = logging.getLogger(__name__)


@login_required
def agent_status(request):
    """Get agent status and statistics"""
    agent = JobSearchAgent(request.user)
    status = agent.get_status()
    
    return JsonResponse({
        'success': True,
        'status': status
    })


@login_required
@require_http_methods(["POST"])
def start_agent(request):
    """Start the AI agent"""
    agent = JobSearchAgent(request.user)
    result = agent.start_agent()
    
    return JsonResponse({
        'success': result.success,
        'message': result.message
    })


@login_required
@require_http_methods(["POST"])
def stop_agent(request):
    """Stop the AI agent"""
    agent = JobSearchAgent(request.user)
    result = agent.stop_agent()
    
    return JsonResponse({
        'success': result.success,
        'message': result.message
    })


@login_required
@require_http_methods(["POST"])
def run_agent(request):
    """Run a single agent cycle"""
    # Check if agent is already running
    try:
        config = request.user.agent_config
        if config.is_running:
            return JsonResponse({
                'success': False,
                'message': 'Agent is already running'
            })
    except AgentConfig.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': 'Agent not configured'
        })
    
    # Run agent in background (for production, use Celery or similar)
    # For now, run synchronously
    agent = JobSearchAgent(request.user)
    result = agent.run_full_cycle()
    
    return JsonResponse({
        'success': result.success,
        'message': result.message,
        'jobs_found': result.jobs_found,
        'jobs_applied': result.jobs_applied,
        'errors': result.errors
    })


@login_required
@require_http_methods(["POST"])
def configure_agent(request):
    """Update agent configuration"""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        data = request.POST.dict()
    
    agent = JobSearchAgent(request.user)
    result = agent.configure(**data)
    
    return JsonResponse({
        'success': result.success,
        'message': result.message
    })


@login_required
def get_config(request):
    """Get current agent configuration"""
    try:
        config = request.user.agent_config
        return JsonResponse({
            'success': True,
            'config': {
                'is_enabled': config.is_enabled,
                'status': config.status,
                'keywords': config.keywords,
                'locations': config.locations,
                'job_types': config.job_types,
                'remote_only': config.remote_only,
                'experience_min': config.experience_min,
                'experience_max': config.experience_max,
                'salary_min': config.salary_min,
                'salary_max': config.salary_max,
                'max_applications_per_run': config.max_applications_per_run,
                'max_applications_per_day': config.max_applications_per_day,
                'schedule': config.schedule,
                'run_time': config.run_time,
                'preferred_portals': config.preferred_portals,
                'exclude_portals': config.exclude_portals,
                'prioritize_easy_apply': config.prioritize_easy_apply,
                'min_match_score': config.min_match_score,
                'skip_applied_companies': config.skip_applied_companies,
                'delay_between_applications': config.delay_between_applications,
                'max_applications_per_portal': config.max_applications_per_portal,
                'apply_during_business_hours': config.apply_during_business_hours,
            }
        })
    except AgentConfig.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': 'Agent not configured'
        })


@login_required
def get_run_history(request):
    """Get agent run history"""
    limit = int(request.GET.get('limit', 10))
    
    agent = JobSearchAgent(request.user)
    runs = agent.get_run_history(limit)
    
    return JsonResponse({
        'success': True,
        'runs': runs
    })


@login_required
def get_run_details(request, run_id):
    """Get details of a specific run"""
    run = get_object_or_404(
        AgentRun,
        run_id=run_id,
        agent_config__user=request.user
    )
    
    return JsonResponse({
        'success': True,
        'run': {
            'run_id': run.run_id,
            'status': run.status,
            'keywords': run.keywords,
            'location': run.location,
            'jobs_found': run.jobs_found,
            'jobs_filtered': run.jobs_filtered,
            'jobs_applied': run.jobs_applied,
            'jobs_failed': run.jobs_failed,
            'jobs_skipped': run.jobs_skipped,
            'applications_made': run.applications_made,
            'errors': run.errors,
            'started_at': run.started_at.isoformat() if run.started_at else None,
            'completed_at': run.completed_at.isoformat() if run.completed_at else None,
            'duration': run.duration_formatted
        }
    })


@login_required
def get_agent_logs(request):
    """Get agent logs"""
    limit = int(request.GET.get('limit', 50))
    level = request.GET.get('level')
    
    logs = AgentLog.objects.filter(
        agent_config__user=request.user
    )
    
    if level:
        logs = logs.filter(level=level)
    
    logs = logs[:limit]
    
    return JsonResponse({
        'success': True,
        'logs': [
            {
                'level': log.level,
                'message': log.message,
                'step': log.step,
                'job_title': log.job_title,
                'created_at': log.created_at.isoformat()
            }
            for log in logs
        ]
    })


@login_required
@require_http_methods(["POST"])
def save_config(request):
    """Save agent configuration"""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        data = request.POST.dict()
    
    # Get or create config
    config, created = AgentConfig.objects.get_or_create(
        user=request.user,
        defaults={
            'keywords': data.get('keywords', ''),
            'locations': data.get('locations', ''),
        }
    )
    
    # Update fields
    config.keywords = data.get('keywords', config.keywords)
    config.locations = data.get('locations', config.locations)
    config.job_types = data.get('job_types', config.job_types)
    config.remote_only = data.get('remote_only', config.remote_only)
    config.experience_min = data.get('experience_min', config.experience_min)
    config.experience_max = data.get('experience_max', config.experience_max)
    config.salary_min = data.get('salary_min', config.salary_min)
    config.salary_max = data.get('salary_max', config.salary_max)
    config.max_applications_per_run = data.get('max_applications_per_run', config.max_applications_per_run)
    config.max_applications_per_day = data.get('max_applications_per_day', config.max_applications_per_day)
    config.schedule = data.get('schedule', config.schedule)
    config.preferred_portals = data.get('preferred_portals', config.preferred_portals)
    config.exclude_portals = data.get('exclude_portals', config.exclude_portals)
    config.prioritize_easy_apply = data.get('prioritize_easy_apply', config.prioritize_easy_apply)
    config.min_match_score = data.get('min_match_score', config.min_match_score)
    config.skip_applied_companies = data.get('skip_applied_companies', config.skip_applied_companies)
    config.delay_between_applications = data.get('delay_between_applications', config.delay_between_applications)
    config.max_applications_per_portal = data.get('max_applications_per_portal', config.max_applications_per_portal)
    config.apply_during_business_hours = data.get('apply_during_business_hours', config.apply_during_business_hours)
    
    config.save()
    
    return JsonResponse({
        'success': True,
        'message': 'Configuration saved successfully'
    })


def agent_dashboard(request):
    """Render agent dashboard page"""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required'}, status=401)
    
    agent = JobSearchAgent(request.user)
    status = agent.get_status()
    
    return render(request, 'agent/dashboard.html', {
        'agent_status': status
    })


# Celery task for scheduled runs (optional - for production)
def schedule_agent_run(user_id: int):
    """
    Schedule an agent run (for use with Celery or Django Q)
    """
    try:
        from agent.tasks import run_agent_task
        run_agent_task.delay(user_id)
    except Exception as e:
        logger.error(f"Failed to schedule agent run: {e}")
        # Fallback to direct run
        run_agent_for_user(user_id)
