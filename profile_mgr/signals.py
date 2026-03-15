"""
Signals for profile_mgr app
Automatically create UserProfile when User is created
"""
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from profile_mgr.models import UserProfile, JobPreference


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Create UserProfile and JobPreference when User is created"""
    if created:
        # Create profile
        profile = UserProfile.objects.create(user=instance)
        
        # Create default job preference
        JobPreference.objects.create(profile=profile)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    """Save UserProfile when User is saved"""
    if hasattr(instance, 'profile'):
        instance.profile.save()
