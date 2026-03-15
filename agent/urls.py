"""
Agent URL Configuration
"""
from django.urls import path
from agent import views

app_name = 'agent'

urlpatterns = [
    # Status and control
    path('status/', views.agent_status, name='agent_status'),
    path('start/', views.start_agent, name='start_agent'),
    path('stop/', views.stop_agent, name='stop_agent'),
    path('run/', views.run_agent, name='run_agent'),
    
    # Configuration
    path('config/', views.get_config, name='get_config'),
    path('config/save/', views.save_config, name='save_config'),
    path('configure/', views.configure_agent, name='configure_agent'),
    
    # Run history
    path('runs/', views.get_run_history, name='get_run_history'),
    path('runs/<str:run_id>/', views.get_run_details, name='get_run_details'),
    
    # Logs
    path('logs/', views.get_agent_logs, name='get_agent_logs'),
    
    # Dashboard
    path('dashboard/', views.agent_dashboard, name='agent_dashboard'),
]
