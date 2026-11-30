"""
Tests cho 3 luồng bổ sung (2026-11-30):
- Nhiệm vụ 1: Đăng ký Chủ sân tạo ngay OwnerProfile PENDING; Admin Hub duyệt
  KYC tự động kích hoạt cụm sân đang chờ duyệt.
- Nhiệm vụ 2: Gói duy trì — số ngày còn lại, dùng thử 7 ngày (1 lần duy nhất),
  tạo đơn không trùng mã / không trùng đơn chờ duyệt, tải biên lai bổ sung,
  Admin duyệt đơn thì cộng ngày vào subscription_expires_at.
- Nhiệm vụ 3: Onboarding 4 bước trên Dashboard tính từ trạng thái thật.
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from bookings.views import _get_onboarding_steps
from facilities.models import (
    Court,
    Facility,
    FacilityStatus,
    SportCategory,
)
from users.models import (
    KYCStatus,
    OwnerProfile,
    SubscriptionOrder,
    SubscriptionOrderStatus,
    SubscriptionPlan,
    UserRole,
)
from django.contrib.auth import get_user_model

User = get_user_model()

SMALL_GIF = (
    b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
    b'\xff\xff\xff\x21\xf9\x04\x01\x00\x00\x00\x00\x2c\x00\x00\x00\x00'
    b'\x01\x00\x01\x00\x00\x02\x02\x4c\x01\x00\x3b'
)


def make_image(name='test.gif'):
    return SimpleUploadedFile(name, SMALL_GIF, content_type='image/gif')


class OwnerRegistrationCreatesProfileTest(TestCase):
    """Đăng ký tài khoản Chủ sân -> có ngay OwnerProfile PENDING cho Admin thấy."""

    def test_register_owner_creates_pending_owner_profile(self):
        resp = self.client.post('/users/register/', {
            'username': 'chusanmoi',
            'full_name': 'Nguyễn Văn Mới',
            'phone': '0901111222',
            'email': 'moi@test.com',
            'role': UserRole.OWNER,
            'password1': 'MatKhauManh123',
            'password2': 'MatKhauManh123',
        })
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(username='chusanmoi')
        self.assertEqual(user.role, UserRole.OWNER)
        profile = OwnerProfile.objects.filter(user=user).first()
        self.assertIsNotNone(profile, 'Đăng ký Owner phải tạo ngay OwnerProfile')
        self.assertEqual(profile.kyc_status, KYCStatus.KYC_PENDING)

    def test_register_customer_does_not_create_owner_profile(self):
        self.client.post('/users/register/', {
            'username': 'khachmoi',
            'full_name': 'Trần Thị Khách',
            'phone': '0901111333',
            'email': 'khach@test.com',
            'role': 'CUSTOMER',
            'password1': 'MatKhauManh123',
            'password2': 'MatKhauManh123',
        })
        user = User.objects.get(username='khachmoi')
        self.assertFalse(OwnerProfile.objects.filter(user=user).exists())


class HubApproveKycAutoActivatesFacilityTest(TestCase):
    """Admin Hub duyệt KYC -> cụm sân PENDING_REVIEW được kích hoạt + hiện công khai."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner_hub', password='ownerpass123',
            role=UserRole.OWNER, phone='0900000041',
        )
        self.profile, _ = OwnerProfile.objects.get_or_create(user=self.owner)
        self.profile.kyc_status = KYCStatus.KYC_PENDING
        self.profile.save()
        self.category = SportCategory.objects.create(name='Cầu Lông Hub')
        self.facility = Facility.objects.create(
            owner=self.owner, name='CLB Hub', address='Số 1 Đường A, Quận 1, TP.HCM',
            phone_contact='0900000042', bank_name='MBBank',
            bank_account_no='111122223333', bank_account_name='OWNER HUB',
            status=FacilityStatus.PENDING_REVIEW, is_verified=False, active_status=False,
            # Gói dịch vụ riêng cho cụm sân này (bắt buộc để hiện công khai)
            subscription_expires_at=timezone.now() + timedelta(days=30),
        )
        self.admin = User.objects.create_superuser(
            username='admin_hub', email='admin@hub.com', password='adminpass123'
        )

    def test_hub_approve_kyc_activates_pending_facility(self):
        self.client.login(username='admin_hub', password='adminpass123')
        resp = self.client.post('/bookings/admin-panel/', {
            'action': 'approve_kyc', 'target_id': str(self.profile.id), 'tab': 'kyc',
        })
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.kyc_status, KYCStatus.KYC_VERIFIED)
        self.facility.refresh_from_db()
        self.assertEqual(self.facility.status, FacilityStatus.ACTIVE)
        self.assertTrue(self.facility.is_verified)
        self.assertTrue(self.facility.active_status)
        self.assertTrue(self.facility.is_published)
        # Hiện công khai cho khách
        public_list = self.client.get('/facilities/')
        self.assertContains(public_list, 'CLB Hub')

    def test_hub_kyc_tab_shows_documents_and_reject_reason(self):
        self.client.login(username='admin_hub', password='adminpass123')
        resp = self.client.get('/bookings/admin-panel/?tab=kyc')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Giấy Tờ Đối Chiếu')
        self.assertContains(resp, 'Lý do từ chối')


class SubscriptionFlowTest(TestCase):
    """Luồng gói duy trì phía Chủ sân + Admin duyệt đơn.

    Gói dịch vụ là RIÊNG cho từng cụm sân: mỗi cụm sân có thời hạn gói riêng,
    chủ sân có nhiều cụm sân phải gia hạn riêng từng cụm.
    """

    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner_sub', password='ownerpass123',
            role=UserRole.OWNER, phone='0900000051',
        )
        self.profile, _ = OwnerProfile.objects.get_or_create(user=self.owner)
        self.plan = SubscriptionPlan.objects.create(
            name='Gói Test 1 Tháng', duration_days=30,
            price=Decimal('199000'), description='Gói test', is_active=True,
        )
        self.category = SportCategory.objects.create(name='Bóng Bàn Test')
        self.facility = Facility.objects.create(
            owner=self.owner, name='CLB Gói Riêng',
            address='Số 9 Đường X, Quận 3, TP.HCM',
            phone_contact='0900000052', bank_name='MBBank',
            bank_account_no='999988887777', bank_account_name='OWNER SUB',
            status=FacilityStatus.ACTIVE, is_verified=True, active_status=True,
        )
        self.admin = User.objects.create_superuser(
            username='admin_sub', email='admin@sub.com', password='adminpass123'
        )

    def test_owner_kyc_page_shows_days_left_admin_vietqr_and_trial(self):
        self.client.login(username='owner_sub', password='ownerpass123')
        resp = self.client.get('/bookings/owner/kyc/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Chuyển khoản phí duy trì cho Admin')
        self.assertContains(resp, 'img.vietqr.io')
        self.assertContains(resp, 'Kích hoạt dùng thử 7 ngày')
        self.assertContains(resp, 'Chưa có gói dịch vụ')

    def test_trial_activation_once_only_extends_7_days(self):
        self.client.login(username='owner_sub', password='ownerpass123')
        resp = self.client.post('/bookings/owner/kyc/', {'action': 'activate_trial'})
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.trial_used)
        self.assertTrue(self.profile.is_subscription_active())
        self.assertEqual(self.profile.subscription_days_left(), 7)
        first_expiry = self.profile.subscription_expires_at
        # Gói dùng thử áp cho từng cụm sân của chủ sân
        self.facility.refresh_from_db()
        self.assertTrue(self.facility.is_subscription_active())
        self.assertEqual(self.facility.subscription_days_left(), 7)

        # Bấm lần 2: không được cộng thêm ngày
        self.client.post('/bookings/owner/kyc/', {'action': 'activate_trial'})
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.subscription_expires_at, first_expiry)
        self.facility.refresh_from_db()
        self.assertEqual(self.facility.subscription_days_left(), 7)

    def test_buy_plan_requires_facility_selection(self):
        """Không chọn cụm sân thì không được tạo đơn gói dịch vụ."""
        self.client.login(username='owner_sub', password='ownerpass123')
        self.client.post('/bookings/owner/kyc/', {
            'action': 'buy_plan', 'plan_id': str(self.plan.id),
        }, follow=False)
        self.assertEqual(
            SubscriptionOrder.objects.filter(owner=self.owner, plan=self.plan).count(),
            0,
            'Phải chọn cụm sân thì mới được tạo đơn gói dịch vụ',
        )

    def test_subscription_is_per_facility_independent(self):
        """Gia hạn cho 1 cụm sân KHÔNG làm cụm sân khác còn hạn."""
        from django.utils import timezone
        from datetime import timedelta
        facility_b = Facility.objects.create(
            owner=self.owner, name='CLB Thứ Hai',
            address='Số 10 Đường Y, Quận 5, TP.HCM',
            phone_contact='0900000053', bank_name='MBBank',
            bank_account_no='888877776666', bank_account_name='OWNER SUB',
            status=FacilityStatus.ACTIVE, is_verified=True, active_status=True,
        )
        self.client.login(username='owner_sub', password='ownerpass123')
        self.client.post('/bookings/owner/kyc/', {
            'action': 'buy_plan', 'plan_id': str(self.plan.id),
            'facility_id': str(self.facility.id),
        })
        order = SubscriptionOrder.objects.get(owner=self.owner, plan=self.plan)
        self.assertEqual(order.facility, self.facility)

        self.client.login(username='admin_sub', password='adminpass123')
        self.client.post('/bookings/admin-panel/', {
            'action': 'approve_subscription', 'target_id': str(order.id),
            'tab': 'subscriptions',
        })
        self.facility.refresh_from_db()
        facility_b.refresh_from_db()
        self.assertTrue(self.facility.is_subscription_active(), 'Cụm sân đã gia hạn phải còn hạn')
        self.assertFalse(
            facility_b.is_subscription_active(),
            'Cụm sân khác không được tự động còn hạn',
        )
        self.assertIsNone(facility_b.subscription_expires_at)

    def test_buy_plan_creates_unique_order_and_no_duplicate_pending(self):
        self.client.login(username='owner_sub', password='ownerpass123')
        self.client.post('/bookings/owner/kyc/', {
            'action': 'buy_plan', 'plan_id': str(self.plan.id),
            'facility_id': str(self.facility.id),
        }, follow=False)
        self.client.post('/bookings/owner/kyc/', {
            'action': 'buy_plan', 'plan_id': str(self.plan.id),
            'facility_id': str(self.facility.id),
        }, follow=False)
        orders = SubscriptionOrder.objects.filter(owner=self.owner, plan=self.plan)
        self.assertEqual(orders.count(), 1, 'Không được tạo trùng đơn chờ duyệt cùng gói')
        self.assertTrue(orders.first().order_code.startswith('SUB'))

    def test_upload_proof_then_admin_approves_extends_subscription(self):
        self.client.login(username='owner_sub', password='ownerpass123')
        self.client.post('/bookings/owner/kyc/', {
            'action': 'buy_plan', 'plan_id': str(self.plan.id),
            'facility_id': str(self.facility.id),
        })
        order = SubscriptionOrder.objects.get(owner=self.owner, plan=self.plan)
        self.assertEqual(order.status, SubscriptionOrderStatus.PENDING)
        # Tải biên lai bổ sung cho đơn đã tạo
        resp = self.client.post('/bookings/owner/kyc/', {
            'action': 'upload_proof', 'order_id': str(order.id),
            'payment_proof': make_image('bill.gif'),
        })
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertTrue(bool(order.payment_proof))

        # Admin duyệt ở Hub: cộng 30 ngày vào subscription_expires_at
        self.client.login(username='admin_sub', password='adminpass123')
        resp = self.client.post('/bookings/admin-panel/', {
            'action': 'approve_subscription', 'target_id': str(order.id),
            'tab': 'subscriptions',
        })
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, SubscriptionOrderStatus.APPROVED)
        # Gói được gia hạn cho RIÊNG cụm sân trong đơn (không cộng chung ở cấp tài khoản)
        self.facility.refresh_from_db()
        self.assertTrue(self.facility.is_subscription_active())
        self.assertEqual(self.facility.subscription_days_left(), 30)

    def test_admin_hub_subscriptions_tab_shows_receipt_column(self):
        SubscriptionOrder.objects.create(
            order_code='SUBTEST001', owner=self.owner, plan=self.plan,
            amount=self.plan.price, status=SubscriptionOrderStatus.PENDING,
        )
        self.client.login(username='admin_sub', password='adminpass123')
        resp = self.client.get('/bookings/admin-panel/?tab=subscriptions')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Biên Lai')
        self.assertContains(resp, 'SUBTEST001')


class OnboardingStepsTest(TestCase):
    """Stepper 4 bước tính từ trạng thái thật."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner_onb', password='ownerpass123',
            role=UserRole.OWNER, phone='0900000061',
        )
        self.profile, _ = OwnerProfile.objects.get_or_create(user=self.owner)
        self.category = SportCategory.objects.create(name='Cầu Lông Onb')

    def _steps(self):
        facilities = Facility.objects.filter(owner=self.owner).order_by('name')
        return _get_onboarding_steps(self.owner, facilities)

    def test_fresh_owner_step1_current_rest_locked(self):
        steps, complete = self._steps()
        self.assertFalse(complete)
        self.assertEqual(
            [s['state'] for s in steps], ['current', 'locked', 'locked', 'locked']
        )
        self.assertIn('/bookings/owner/kyc/', steps[0]['action_url'])

    def test_all_done_when_kyc_facility_subscription_published(self):
        self.profile.kyc_status = KYCStatus.KYC_VERIFIED
        self.profile.subscription_expires_at = timezone.now() + timedelta(days=30)
        self.profile.save()
        facility = Facility.objects.create(
            owner=self.owner, name='CLB Onb', address='Số 1 Đường A, Quận 1, TP.HCM',
            phone_contact='0900000062', bank_name='MBBank',
            bank_account_no='111122223333', bank_account_name='OWNER ONB',
            status=FacilityStatus.ACTIVE, is_verified=True, active_status=True,
        )
        Court.objects.create(
            facility=facility, category=self.category, court_name='Sân 1'
        )
        steps, complete = self._steps()
        self.assertTrue(complete)
        self.assertEqual([s['state'] for s in steps], ['done'] * 4)

    def test_dashboard_renders_stepper_for_new_owner(self):
        self.client.login(username='owner_onb', password='ownerpass123')
        resp = self.client.get('/bookings/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Bắt đầu với SportBook')
        self.assertContains(resp, 'Hoàn thiện hồ sơ KYC')
        self.assertContains(resp, 'Đang thực hiện')
        self.assertContains(resp, 'Chưa mở khóa')
        self.assertContains(resp, 'Nộp hồ sơ KYC')

    def test_dashboard_hides_stepper_when_onboarding_complete(self):
        self.profile.kyc_status = KYCStatus.KYC_VERIFIED
        self.profile.subscription_expires_at = timezone.now() + timedelta(days=30)
        self.profile.save()
        facility = Facility.objects.create(
            owner=self.owner, name='CLB Onb 2', address='Số 1 Đường A, Quận 1, TP.HCM',
            phone_contact='0900000062', bank_name='MBBank',
            bank_account_no='111122223333', bank_account_name='OWNER ONB',
            status=FacilityStatus.ACTIVE, is_verified=True, active_status=True,
        )
        Court.objects.create(
            facility=facility, category=self.category, court_name='Sân 1'
        )
        self.client.login(username='owner_onb', password='ownerpass123')
        resp = self.client.get('/bookings/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'đã hoàn thành cả 4 bước onboarding')
        self.assertNotContains(resp, 'Bắt đầu với SportBook')
