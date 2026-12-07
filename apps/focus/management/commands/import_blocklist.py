"""Load the Godfident adult-content blocklist into BlockedWebsite rows.

    python manage.py import_blocklist --user someone@example.com
    python manage.py import_blocklist --all-users
    python manage.py import_blocklist --user someone@example.com --dry-run

Safe to run repeatedly: domains a user already has are skipped.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.focus.blocklist import load_blocklist, seed_user
from apps.focus.models import BlockedWebsite


class Command(BaseCommand):
    help = 'Import the bundled website blocklist for one user or all users.'

    def add_arguments(self, parser):
        parser.add_argument('--user', help='Email of the account to update')
        parser.add_argument('--all-users', action='store_true')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **opts):
        User = get_user_model()
        if opts['all_users']:
            users = list(User.objects.all())
        elif opts['user']:
            users = list(User.objects.filter(email__iexact=opts['user']))
            if not users:
                raise CommandError(f'No user with email "{opts["user"]}"')
        else:
            raise CommandError('Pass --user <email> or --all-users')

        domains = load_blocklist()['domains']
        for user in users:
            if opts['dry_run']:
                have = set(BlockedWebsite.objects.filter(user=user).values_list('domain', flat=True))
                self.stdout.write(f'{user.email}: would add {len([d for d in domains if d not in have])}')
            else:
                self.stdout.write(f'{user.email}: added {seed_user(user)}')
