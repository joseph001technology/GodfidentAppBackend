from rest_framework import viewsets, generics, status, mixins, serializers as drf_serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError
from datetime import timedelta
from django.utils import timezone
from rest_framework.views import APIView

from .models import (
    BlockedApp, BlockedWebsite, WhitelistApp, WhitelistWebsite,
    FocusSchedule, FocusSession, BlockedAttempt, WebsiteProtectionKey, AppLimit,
)
from .serializers import (
    BlockedAppSerializer, BlockedWebsiteSerializer,
    WhitelistAppSerializer, WhitelistWebsiteSerializer,
    FocusScheduleSerializer, FocusSessionSerializer,
    BlockedAttemptSerializer, StartFocusSerializer, EndFocusSerializer,
    LogBlockedAttemptSerializer, AppLimitSerializer,
)
from . import services, blocklist


class BlockedAppViewSet(viewsets.ModelViewSet):
    serializer_class = BlockedAppSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return BlockedApp.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class BlockedWebsiteViewSet(viewsets.ModelViewSet):
    serializer_class = BlockedWebsiteSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return BlockedWebsite.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=False, methods=['post'], url_path='bulk')
    def bulk(self, request):
        """Add many sites in one request: {"domains": ["a.com", ...]}.
        Sites the account already has are left alone. Returns the id of every valid domain
        so the phone can mark them as uploaded."""
        domains = request.data.get('domains')
        if not isinstance(domains, list) or len(domains) > 2000:
            return Response({'detail': '"domains" must be a list of at most 2000 sites.'}, status=status.HTTP_400_BAD_REQUEST)
        created, ids = blocklist.add_domains(request.user, domains)
        return Response({
            'created': created,
            'items': [{'id': i, 'domain': d} for d, i in ids.items()],
        })

    @action(detail=False, methods=['get'], url_path='defaults')
    def defaults(self, request):
        """The built-in adult-site list and blocked words (so the app can fetch list updates)."""
        data = blocklist.load_blocklist()
        return Response({'version': data['version'], 'domains': data['domains'], 'keywords': data['keywords']})

    @action(detail=False, methods=['post'], url_path='seed-defaults')
    def seed_defaults(self, request):
        """Add the whole built-in list to this account."""
        return Response({'created': blocklist.seed_user(request.user)})


class WhitelistAppViewSet(viewsets.ModelViewSet):
    serializer_class = WhitelistAppSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return WhitelistApp.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class WhitelistWebsiteViewSet(viewsets.ModelViewSet):
    serializer_class = WhitelistWebsiteSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return WhitelistWebsite.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class FocusScheduleViewSet(viewsets.ModelViewSet):
    serializer_class = FocusScheduleSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return FocusSchedule.objects.filter(user=self.request.user).order_by('day_of_week', 'start_time')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class FocusSessionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = FocusSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = FocusSession.objects.filter(user=self.request.user)
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs.order_by('-started_at')

    @action(detail=False, methods=['post'])
    def start(self, request):
        purpose = str(request.data.get('purpose', '') or '')
        if purpose not in ('', 'bible', 'prayer', 'both'):
            purpose = ''
        session = services.start_session(request.user, purpose)
        return Response({
            'success': True,
            'message': 'Focus session started!',
            'data': FocusSessionSerializer(session).data,
        })

    @action(detail=True, methods=['post'])
    def end(self, request, pk=None):
        session = self.get_object()
        serializer = EndFocusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.end_session(
            session,
            serializer.validated_data['status'],
            serializer.validated_data.get('duration_minutes'),
        )
        return Response({
            'success': True,
            'message': 'Focus session ended.',
            'data': FocusSessionSerializer(session).data,
        })

    @action(detail=False, methods=['post'])
    def log_attempt(self, request):
        serializer = LogBlockedAttemptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session_id = serializer.validated_data.get('session_id')
        session = None
        if session_id:
            try:
                session = FocusSession.objects.get(id=session_id, user=request.user, status='active')
            except FocusSession.DoesNotExist:
                pass

        attempt = services.log_blocked_attempt(
            user=request.user,
            target_type=serializer.validated_data['target_type'],
            target_name=serializer.validated_data['target_name'],
            session=session,
        )
        return Response({
            'success': True,
            'data': BlockedAttemptSerializer(attempt).data,
        })

    @action(detail=False, methods=['get'])
    def stats(self, request):
        stats = services.get_focus_stats(request.user)
        return Response({'success': True, 'data': stats})

    @action(detail=False, methods=['get'])
    def active(self, request):
        """Get the currently active session if any."""
        session = FocusSession.objects.filter(
            user=request.user, status='active'
        ).first()
        if session:
            return Response({
                'success': True,
                'data': FocusSessionSerializer(session).data,
            })
        return Response({'success': True, 'data': None})


class BlockedAttemptListView(generics.ListAPIView):
    """List all blocked attempts for the current user."""
    serializer_class = BlockedAttemptSerializer
    permission_classes = [IsAuthenticated]
    ordering = ['-attempted_at']

    def get_queryset(self):
        return BlockedAttempt.objects.filter(user=self.request.user).order_by('-attempted_at')



class WebsiteKeyView(APIView):
    """GET: does this account have a Safe Browsing Key?  POST: create it (once)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        k = WebsiteProtectionKey.objects.filter(user=request.user).first()
        return Response({'has_key': k is not None, 'locked_seconds': k.locked_seconds() if k else 0})

    def post(self, request):
        key = str(request.data.get('key', ''))
        if len(key) < 4:
            return Response({'key': ['Use at least 4 characters.']}, status=status.HTTP_400_BAD_REQUEST)
        if WebsiteProtectionKey.objects.filter(user=request.user).exists():
            return Response(
                {'detail': 'A Safe Browsing Key already exists for this account.'},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            WebsiteProtectionKey.objects.create(user=request.user, key_hash=make_password(key))
        except IntegrityError:
            return Response(
                {'detail': 'A Safe Browsing Key already exists for this account.'},
                status=status.HTTP_409_CONFLICT,
            )
        return Response({'has_key': True}, status=status.HTTP_201_CREATED)


class WebsiteKeyVerifyView(APIView):
    """POST {key}: checks the key, counts wrong attempts and enforces the lockout."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        k = WebsiteProtectionKey.objects.filter(user=request.user).first()
        if k is None:
            return Response({'detail': 'No Safe Browsing Key has been created yet.'},
                            status=status.HTTP_404_NOT_FOUND)
        locked = k.locked_seconds()
        if locked:
            return Response({'ok': False, 'locked_seconds': locked}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        if check_password(str(request.data.get('key', '')), k.key_hash):
            if k.failed_attempts or k.locked_until:
                k.failed_attempts = 0
                k.locked_until = None
                k.save(update_fields=['failed_attempts', 'locked_until', 'updated_at'])
            # The same key also opens other people's prayers: hand back a short-lived token for that.
            from apps.prayer.unlock import make_token
            return Response({'ok': True, 'unlock_token': make_token(request.user)})

        k.failed_attempts += 1
        if k.failed_attempts >= WebsiteProtectionKey.MAX_ATTEMPTS:
            k.failed_attempts = 0
            k.locked_until = timezone.now() + timedelta(seconds=WebsiteProtectionKey.LOCK_SECONDS)
        k.save(update_fields=['failed_attempts', 'locked_until', 'updated_at'])
        return Response({
            'ok': False,
            'remaining_attempts': WebsiteProtectionKey.MAX_ATTEMPTS - k.failed_attempts if not k.locked_until else 0,
            'locked_seconds': k.locked_seconds(),
        })


class AppLimitViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    Daily app limits. Create + list ONLY: a limit is permanent, so there is deliberately no update
    or delete (PUT/PATCH/DELETE answer 405). Creating a limit for an app that already has one answers 400,
    which the phone treats as "already saved".
    """
    serializer_class = AppLimitSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return AppLimit.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        pkg = serializer.validated_data['package_name']
        if AppLimit.objects.filter(user=self.request.user, package_name=pkg).exists():
            raise drf_serializers.ValidationError({'package_name': 'This app already has a limit, and limits are permanent.'})
        try:
            serializer.save(user=self.request.user)
        except IntegrityError:  # two uploads racing each other
            raise drf_serializers.ValidationError({'package_name': 'This app already has a limit, and limits are permanent.'})
