from django.apps import AppConfig


class ProfileMgrConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'profile_mgr'
    
    def ready(self):
        import profile_mgr.signals
