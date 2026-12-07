import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.focus import blocklist
from apps.focus.models import BlockedWebsite
from tests.factories import UserFactory


@pytest.fixture
def user(db):
    return UserFactory()


@pytest.fixture
def auth_client(user):
    client = APIClient()
    resp = client.post(reverse('login'), {'email': user.email, 'password': 'TestPass123!'})
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {resp.data["access"]}')
    return client


def test_data_file_is_well_formed():
    data = blocklist.load_blocklist()
    assert len(data['domains']) == len(set(data['domains'])) > 500
    assert all(blocklist.normalize_domain(d) == d for d in data['domains'])


def test_normalize_domain():
    assert blocklist.normalize_domain('https://www.PornHub.com/x?y=1') == 'pornhub.com'
    assert blocklist.normalize_domain('not a domain') is None
    assert blocklist.normalize_domain('googleapis.com') is None
    assert blocklist.normalize_domain('maps.googleapis.com') is None


@pytest.mark.django_db
class TestBulk:
    def test_seed_is_repeatable(self, user):
        n = blocklist.seed_user(user)
        assert n == len(blocklist.load_blocklist()['domains'])
        assert blocklist.seed_user(user) == 0
        assert BlockedWebsite.objects.filter(user=user).count() == n

    def test_bulk_endpoint(self, auth_client, user):
        BlockedWebsite.objects.create(user=user, url='https://a.com', domain='a.com')
        r = auth_client.post('/api/focus/blocked-websites/bulk/', {'domains': ['a.com', 'b.com', 'bad domain', 'b.com']}, format='json')
        assert r.status_code == 200
        assert r.data['created'] == 1
        assert sorted(i['domain'] for i in r.data['items']) == ['a.com', 'b.com']

    def test_bulk_requires_list_and_login(self, auth_client):
        assert auth_client.post('/api/focus/blocked-websites/bulk/', {'domains': 'x'}, format='json').status_code == 400
        assert APIClient().post('/api/focus/blocked-websites/bulk/', {'domains': []}, format='json').status_code == 401

    def test_users_do_not_share_lists(self, auth_client, user):
        other = UserFactory()
        blocklist.seed_user(other)
        r = auth_client.post('/api/focus/blocked-websites/bulk/', {'domains': ['pornhub.com']}, format='json')
        assert r.data['created'] == 1

    def test_defaults_and_seed_endpoints(self, auth_client, user):
        d = auth_client.get('/api/focus/blocked-websites/defaults/')
        assert d.status_code == 200 and 'pornhub.com' in d.data['domains'] and d.data['keywords']
        s = auth_client.post('/api/focus/blocked-websites/seed-defaults/')
        assert s.data['created'] == len(d.data['domains'])
