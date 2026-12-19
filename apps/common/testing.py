"""Общие помощники тестов: организации, филиалы, пользователи."""
from django.contrib.auth import get_user_model

from apps.accounts.models import Branch, Role, UserProfile
from apps.orgs.models import Organization

PASSWORD = "x-Strong-pass-1"


def make_org(code, **fields):
    return Organization.objects.create(code=code, name=fields.pop("name", code.upper()), **fields)


def make_branch(organization, title):
    return Branch.objects.create(organization=organization, title=title)


def make_user(username, role, organization=None, branch=None, **extra):
    """su — без организации; admin и moderator — в организации (по умолчанию — организация филиала)"""
    if branch is not None and organization is None:
        organization = branch.organization
    user = get_user_model().objects.create_user(username=username, password=PASSWORD, **extra)
    UserProfile.objects.create(user=user, role=role, organization=None if role == Role.SU else organization,
                               branch=branch, language="ru")
    return user
