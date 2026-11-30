from datetime import timedelta
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from facilities.models import Coupon, Facility, FacilityStatus
from users.models import (
    KYCStatus,
    OwnerProfile,
    SubscriptionOrder,
    SubscriptionOrderStatus,
)


@login_required
def admin_platform_hub(request):
    """
    Trung tâm Quản trị Nền tảng trực quan dành riêng cho Admin trung gian
    (thay thế giao diện Django Admin kỹ thuật rối mắt).
    Gồm 4 tab gọn gàng:
    - facilities    : Duyệt cụm sân & cấp Tích Xanh
    - kyc           : Duyệt hồ sơ KYC Chủ sân
    - subscriptions : Duyệt đơn gia hạn gói duy trì
    - coupons       : Quản lý & bật/tắt mã giảm giá
    """
    if not (getattr(request.user, 'role', '') == 'ADMIN' or request.user.is_superuser):
        messages.warning(request, "Khu vực này chỉ dành riêng cho Quản trị viên (Admin).")
        return redirect('bookings:owner_dashboard')

    tab = request.GET.get('tab', 'facilities')
    if tab not in ('facilities', 'kyc', 'subscriptions', 'coupons'):
        tab = 'facilities'

    # Xử lý các thao tác duyệt nhanh 1-click
    if request.method == 'POST':
        action = request.POST.get('action', '')
        target_id = request.POST.get('target_id', '')
        next_tab = request.POST.get('tab', tab)

        if action == 'approve_facility' and target_id:
            from bookings.services_extras import NotificationService
            fac = get_object_or_404(Facility, id=target_id)
            fac.status = FacilityStatus.ACTIVE
            fac.is_verified = True
            fac.active_status = True
            fac.save(update_fields=['status', 'is_verified', 'active_status'])
            if fac.owner:
                NotificationService.notify(
                    fac.owner, 'SYSTEM',
                    f"Cụm sân '{fac.name}' đã được duyệt",
                    "Cụm sân của bạn đã được Ban quản trị phê duyệt và cấp tích xanh xác thực. "
                    "Cụm sân hiện đã hiển thị công khai cho khách hàng đặt sân.",
                    "/facilities/owner/facility/register/",
                )
            messages.success(request, f"Đã duyệt & cấp Tích Xanh cho cụm sân '{fac.name}'.")

        elif action == 'reject_facility' and target_id:
            from bookings.services_extras import NotificationService
            fac = get_object_or_404(Facility, id=target_id)
            reason = request.POST.get('reason', '').strip() or 'Hồ sơ cụm sân chưa đáp ứng quy định của nền tảng.'
            fac.status = FacilityStatus.REJECTED
            fac.is_verified = False
            fac.active_status = False
            fac.rejection_reason = reason
            fac.save(update_fields=['status', 'is_verified', 'active_status', 'rejection_reason'])
            if fac.owner:
                NotificationService.notify(
                    fac.owner, 'SYSTEM',
                    f"Cụm sân '{fac.name}' đã bị dừng",
                    f"Ban quản trị đã dừng cụm sân của bạn. Lý do: {reason} "
                    "Vui lòng cập nhật lại thông tin và gửi lại để được xét duyệt.",
                    "/facilities/owner/facility/register/",
                )
            messages.warning(request, f"Đã dừng cụm sân '{fac.name}' và gửi thông báo cho chủ sân.")

        elif action == 'suspend_facility' and target_id:
            from bookings.services_extras import NotificationService
            fac = get_object_or_404(Facility, id=target_id)
            fac.status = FacilityStatus.SUSPENDED
            fac.active_status = False
            fac.save(update_fields=['status', 'active_status'])
            if fac.owner:
                NotificationService.notify(
                    fac.owner, 'SYSTEM',
                    f"Cụm sân '{fac.name}' đã bị tạm ngưng",
                    "Ban quản trị đã tạm ngưng hiển thị cụm sân của bạn. Vui lòng liên hệ hỗ trợ để kiểm tra lại hồ sơ.",
                    "/facilities/owner/facility/register/",
                )
            messages.warning(request, f"Đã tạm ngưng hoạt động cụm sân '{fac.name}'.")

        elif action == 'approve_kyc' and target_id:
            # Đồng bộ với users/admin.py approve_kyc_selected: duyệt KYC thì
            # tự động kích hoạt các cụm sân đang chờ duyệt của chủ sân đó
            # (trước đây Hub chỉ đổi trạng thái KYC, cụm sân vẫn kẹt ở
            # PENDING_REVIEW và chủ sân phải chờ thêm một lần duyệt nữa).
            from bookings.services_extras import NotificationService
            profile = get_object_or_404(OwnerProfile, id=target_id)
            profile.kyc_status = KYCStatus.KYC_VERIFIED
            profile.kyc_rejection_reason = ''
            profile.save(update_fields=['kyc_status', 'kyc_rejection_reason'])
            NotificationService.notify(
                profile.user, 'SYSTEM',
                "Hồ sơ xác thực KYC của bạn đã được duyệt",
                "Bạn đã được cấp tích xanh xác minh. Hồ sơ của bạn đã được Ban quản trị chấp thuận.",
                "/bookings/owner/kyc/",
            )
            auto_activated = 0
            for facility in Facility.objects.filter(
                owner=profile.user, status=FacilityStatus.PENDING_REVIEW
            ):
                facility.is_verified = True
                facility.status = FacilityStatus.ACTIVE
                facility.active_status = True
                facility.save(update_fields=['is_verified', 'status', 'active_status', 'updated_at'])
                NotificationService.notify(
                    profile.user, 'SYSTEM',
                    f"Cụm sân '{facility.name}' đã được duyệt",
                    "Cụm sân của bạn đã được Ban quản trị phê duyệt và cấp tích xanh KYC. "
                    "Cụm sân hiện đã hiển thị công khai cho khách hàng đặt sân.",
                    "/bookings/dashboard/",
                )
                auto_activated += 1
            msg = f"Đã duyệt hồ sơ KYC cho chủ sân '{profile.user.username}'."
            if auto_activated:
                msg += f" Đồng thời kích hoạt {auto_activated} cụm sân đang chờ duyệt."
            messages.success(request, msg)

        elif action == 'reject_kyc' and target_id:
            from bookings.services_extras import NotificationService
            profile = get_object_or_404(OwnerProfile, id=target_id)
            reason = request.POST.get('reason', '').strip() or 'Hồ sơ chưa đầy đủ giấy tờ hợp lệ.'
            profile.kyc_status = KYCStatus.KYC_REJECTED
            profile.kyc_rejection_reason = reason
            profile.save(update_fields=['kyc_status', 'kyc_rejection_reason'])
            NotificationService.notify(
                profile.user, 'SYSTEM',
                "Hồ sơ xác thực KYC của bạn bị từ chối",
                f"Lý do: {reason}",
                "/bookings/owner/kyc/",
            )
            messages.warning(request, f"Đã từ chối hồ sơ KYC của '{profile.user.username}'.")

        elif action == 'approve_subscription' and target_id:
            order = get_object_or_404(SubscriptionOrder, id=target_id)
            if order.approve_order(request.user):
                messages.success(
                    request,
                    f"Đã duyệt đơn gói duy trì [{order.order_code}] và tự động gia hạn cho '{order.owner.username}'.",
                )
            else:
                messages.info(request, f"Đơn [{order.order_code}] đã được duyệt trước đó.")

        elif action == 'reject_subscription' and target_id:
            order = get_object_or_404(SubscriptionOrder, id=target_id)
            reason = request.POST.get('reason', '').strip() or 'Chưa đối soát được giao dịch chuyển khoản.'
            order.reject_order(reason)
            messages.warning(request, f"Đã từ chối đơn gói duy trì [{order.order_code}].")

        elif action == 'toggle_coupon' and target_id:
            coupon = get_object_or_404(Coupon, id=target_id)
            coupon.is_active = not coupon.is_active
            coupon.save(update_fields=['is_active'])
            state = 'BẬT' if coupon.is_active else 'TẮT'
            messages.success(request, f"Đã {state} mã giảm giá '{coupon.code}'.")

        elif action == 'create_coupon':
            code = request.POST.get('code', '').strip().upper()
            description = request.POST.get('description', '').strip() or 'Khuyến mãi SportBook'
            discount_type = request.POST.get('discount_type', 'PERCENT')
            try:
                discount_value = Decimal(request.POST.get('discount_value', '10') or '10')
                max_discount = Decimal(request.POST.get('max_discount', '50000') or '50000')
                min_order_value = Decimal(request.POST.get('min_order_value', '100000') or '100000')
                valid_days = int(request.POST.get('valid_days', '60') or '60')
            except Exception:
                messages.error(request, "Giá trị số không hợp lệ, vui lòng kiểm tra lại.")
                return redirect(f"/bookings/admin-panel/?tab={next_tab}")

            if not code:
                messages.error(request, "Vui lòng nhập mã giảm giá.")
            elif Coupon.objects.filter(code__iexact=code).exists():
                messages.error(request, f"Mã giảm giá '{code}' đã tồn tại.")
            else:
                now = timezone.now()
                Coupon.objects.create(
                    code=code,
                    description=description,
                    discount_type=discount_type,
                    discount_value=discount_value,
                    max_discount=max_discount,
                    min_order_value=min_order_value,
                    is_active=True,
                    valid_from=now,
                    valid_to=now + timedelta(days=max(1, valid_days)),
                )
                messages.success(request, f"Đã tạo mã giảm giá '{code}' thành công!")

        return redirect(f"/bookings/admin-panel/?tab={next_tab}")

    # Nạp dữ liệu cho các tab
    all_facilities_qs = (
        Facility.objects
        .select_related('owner', 'owner__owner_profile')
        .prefetch_related('courts__category', 'pricing_rules')
        .order_by('-created_at', 'name')
    )
    all_facilities = list(all_facilities_qs)

    # Tìm kiếm nhanh: tên sân / địa chỉ / chủ sân / username / trạng thái
    search_query = (request.GET.get('q') or '').strip()
    facilities_qs = all_facilities_qs
    if search_query:
        from django.db.models import Q
        facilities_qs = all_facilities_qs.filter(
            Q(name__icontains=search_query)
            | Q(address__icontains=search_query)
            | Q(owner__username__icontains=search_query)
            | Q(owner__first_name__icontains=search_query)
            | Q(owner__last_name__icontains=search_query)
            | Q(status__icontains=search_query)
        ).distinct()
    filtered_facilities = list(facilities_qs)

    all_kycs = OwnerProfile.objects.select_related('user').order_by('-updated_at')
    all_subs = SubscriptionOrder.objects.select_related('owner', 'plan').order_by('-created_at')
    all_coupons = Coupon.objects.all().order_by('-is_active', 'code')

    def _safe_file_url(field):
        if not field:
            return ''
        try:
            return field.url
        except Exception:
            return ''

    facility_details_map = {}
    for fac in all_facilities:
        owner = fac.owner
        try:
            profile = owner.owner_profile if owner else None
        except OwnerProfile.DoesNotExist:
            profile = None

        courts_list = list(fac.courts.all())
        pricing_rules = list(fac.pricing_rules.all())

        # Gắn thuộc tính phụ cho bảng tóm tắt để tránh N+1 query trong template
        fac.owner_profile_safe = profile
        fac.courts_count_cached = len(courts_list)
        fac.cover_url_cached = fac.get_cover_image_url()

        # Rút gọn biểu giá theo khung giờ (gom các thứ có cùng khung giờ & giá)
        seen_ranges = {}
        for rule in pricing_rules:
            key = (rule.start_time.strftime('%H:%M'), rule.end_time.strftime('%H:%M'), int(rule.price_per_hour))
            if key not in seen_ranges:
                seen_ranges[key] = {
                    'start': key[0],
                    'end': key[1],
                    'price': key[2],
                }
        pricing_summary = sorted(seen_ranges.values(), key=lambda r: (r['start'], r['price']))

        kyc_docs = []
        if profile:
            for doc_label, doc_field in [
                ('CCCD mặt trước', profile.id_card_front),
                ('CCCD mặt sau', profile.id_card_back),
                ('Giấy phép KD / HĐ mặt bằng', profile.business_license),
                ('Mã QR ngân hàng KYC', profile.bank_qr_image),
            ]:
                doc_url = _safe_file_url(doc_field)
                if doc_url:
                    kyc_docs.append({'label': doc_label, 'url': doc_url})

        highlights_list = [h.strip() for h in (fac.highlights or '').split('|') if h.strip()]

        facility_details_map[str(fac.id)] = {
            'id': str(fac.id),
            'name': fac.name,
            'address': fac.address,
            'hotline': fac.get_display_hotline() or 'Chưa cập nhật',
            'status': fac.status,
            'status_label': fac.get_status_display(),
            'is_verified': fac.is_verified,
            'cover_url': fac.cover_url_cached,
            'has_uploaded_image': bool(fac.image),
            'open_time': fac.open_time.strftime('%H:%M') if fac.open_time else '06:00',
            'close_time': fac.close_time.strftime('%H:%M') if fac.close_time else '22:00',
            'latitude': fac.latitude,
            'longitude': fac.longitude,
            'maps_url': f"https://www.google.com/maps?q={fac.latitude},{fac.longitude}",
            'description': fac.description or '',
            'highlights': highlights_list,
            'created_at': timezone.localtime(fac.created_at).strftime('%d/%m/%Y %H:%M') if fac.created_at else '',
            'bank_name': fac.bank_name or '',
            'bank_account_no': fac.bank_account_no or '',
            'bank_account_name': fac.bank_account_name or '',
            'courts_count': len(courts_list),
            'courts': [
                {
                    'name': c.court_name,
                    'category': c.category.name if c.category else '',
                    'area': c.court_area or '',
                    'surface': c.surface_type or '',
                    'is_active': c.is_active,
                }
                for c in courts_list
            ],
            'pricing_summary': pricing_summary,
            'owner': {
                'username': owner.username if owner else 'Chưa gán',
                'full_name': (owner.get_full_name() or owner.username) if owner else 'Chưa gán',
                'phone': getattr(owner, 'phone', '') or 'Chưa cập nhật',
                'email': getattr(owner, 'email', '') or 'Chưa cập nhật',
                'date_joined': timezone.localtime(owner.date_joined).strftime('%d/%m/%Y') if (owner and owner.date_joined) else '',
                'has_profile': bool(profile),
                'kyc_status': profile.kyc_status if profile else 'NONE',
                'kyc_status_label': profile.get_kyc_status_display() if profile else 'Chưa nộp hồ sơ KYC',
                'kyc_rejection_reason': (profile.kyc_rejection_reason or '') if profile else '',
                'id_card_number': (profile.id_card_number or 'Chưa cập nhật') if profile else 'Chưa cập nhật',
                'bank_name': (profile.bank_name or '') if profile else '',
                'bank_account_number': (profile.bank_account_number or '') if profile else '',
                'bank_account_holder': (profile.bank_account_holder or '') if profile else '',
                # Gói dịch vụ là RIÊNG cho từng cụm sân
                'sub_active': fac.is_subscription_active() if fac else False,
                'sub_expires_at': (
                    timezone.localtime(fac.subscription_expires_at).strftime('%d/%m/%Y')
                    if (fac and fac.subscription_expires_at) else (
                        timezone.localtime(profile.subscription_expires_at).strftime('%d/%m/%Y')
                        if (profile and profile.subscription_expires_at) else ''
                    )
                ),
                'sub_days_left': fac.subscription_days_left() if fac else 0,
                'sub_days_left': profile.subscription_days_left() if profile else 0,
                'kyc_docs': kyc_docs,
            },
        }

    pending_facilities_count = sum(1 for f in all_facilities if f.status == FacilityStatus.PENDING_REVIEW)

    context = {
        'active_menu': f'admin_{tab}',
        'admin_tab': tab,
        'my_facilities': filtered_facilities,
        'facilities_list': filtered_facilities,
        'search_query': search_query,
        'facility_details_map': facility_details_map,
        'kyc_list': all_kycs,
        'sub_orders': all_subs,
        'coupons_list': all_coupons,
        'stats': {
            'total_facilities': len(all_facilities),
            'pending_facilities': pending_facilities_count,
            'total_kyc': all_kycs.count(),
            'pending_kyc': all_kycs.filter(kyc_status=KYCStatus.KYC_PENDING).count(),
            'pending_subs': all_subs.filter(status=SubscriptionOrderStatus.PENDING).count(),
            'active_coupons': all_coupons.filter(is_active=True).count(),
        },
    }
    return render(request, 'bookings/admin_hub.html', context)
