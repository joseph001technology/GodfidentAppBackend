"""Godfident's built-in adult-content blocklist (data/godfident_blocklist.json)."""
import json
import re
from functools import lru_cache
from pathlib import Path

from .models import BlockedWebsite

DATA = Path(__file__).resolve().parent / 'data' / 'godfident_blocklist.json'
DOMAIN_RE = re.compile(r'^(?!-)([a-z0-9-]{1,63}(?<!-)\.)+[a-z]{2,}$')

# Hosts a phone needs to work. Same list as RestrictionStore.neverBlock in the app.
NEVER_BLOCK = (
    'googleapis.com', 'gstatic.com', 'gvt1.com', 'gvt2.com', 'android.com', 'pki.goog', 'apple.com', 'icloud.com',
    'mzstatic.com', 'microsoft.com', 'msftconnecttest.com', 'windowsupdate.com', 'samsung.com', 'samsungapps.com',
    'xiaomi.com', 'miui.com', 'hicloud.com', 'huawei.com', 'digicert.com', 'letsencrypt.org', 'ntp.org',
    'cloudflare.com', 'cloudfront.net', 'akamaized.net', 'akamaihd.net', 'fastly.net', 'amazonaws.com',
    'firebaseio.com', 'firebaseapp.com', 'onrender.com',
)


@lru_cache(maxsize=1)
def load_blocklist():
    with open(DATA, encoding='utf-8') as f:
        return json.load(f)


def normalize_domain(value):
    """'https://www.Example.com/x' -> 'example.com'; None if it is not a usable domain."""
    s = str(value or '').strip().lower()
    s = re.sub(r'^[a-z]+://', '', s)
    s = s.split('/')[0].split('?')[0].split('#')[0].split(':')[0]
    if s.startswith('www.'):
        s = s[4:]
    if not DOMAIN_RE.match(s):
        return None
    if any(s == n or s.endswith('.' + n) for n in NEVER_BLOCK):
        return None
    return s


def add_domains(user, domains):
    """Create any missing BlockedWebsite rows for [user]. Returns (number_created, {domain: id})."""
    wanted = []
    seen = set()
    for raw in domains:
        d = normalize_domain(raw)
        if d and d not in seen:
            seen.add(d)
            wanted.append(d)
    have = set(BlockedWebsite.objects.filter(user=user, domain__in=wanted).values_list('domain', flat=True))
    new = [BlockedWebsite(user=user, url=f'https://{d}', domain=d, is_active=True) for d in wanted if d not in have]
    BlockedWebsite.objects.bulk_create(new, batch_size=500, ignore_conflicts=True)
    ids = dict(BlockedWebsite.objects.filter(user=user, domain__in=wanted).values_list('domain', 'id'))
    return len(new), ids


def seed_user(user):
    """Give [user] the whole built-in list. Safe to repeat."""
    return add_domains(user, load_blocklist()['domains'])[0]
