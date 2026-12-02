from datetime import datetime, date, time, timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from facilities.models import Facility, Court, PricingRule, FacilityStatus
from .models import Booking, BookingSlot, BookingStatus

class SlotGeneratorService:
    """
    Service tự động sinh BookingSlot theo khung giờ mở/đóng cửa
    và quy tắc định giá PricingRule của Cụm Sân.

    Mặc định chia khung giờ 30 PHÚT (nửa giờ) để khách có thể đặt linh hoạt:
    ví dụ khung 06:00-22:00 sẽ sinh các slot 06:00-06:30, 06:30-07:00, ...
    Giá mỗi slot được PricingRule.calculate_price() tính theo đúng thời lượng
    nên slot 30 phút tự động bằng 1/2 giá giờ của khung giờ đó.
    """

    # Khung giờ chuẩn (phút) dùng để chia lịch
    DEFAULT_SLOT_MINUTES = 30

    @staticmethod
    def _pick_rule_price(pricing_rules, slot_start: time, slot_end: time, default_price: Decimal) -> Decimal:
        """Tìm quy tắc giá khớp khung giờ slot (không gọi thêm DB)."""
        if not pricing_rules:
            return default_price
        for rule in pricing_rules:
            if rule.start_time <= slot_start < rule.end_time:
                return rule.calculate_price(slot_start, slot_end)
        return pricing_rules[0].calculate_price(slot_start, slot_end)

    @classmethod
    def generate_slots_for_court(cls, court: Court, target_date: date,
                                 slot_minutes: int = DEFAULT_SLOT_MINUTES):
        """Sinh hàng loạt các slot giờ cho 1 sân cụ thể trong 1 ngày (chỉ tối đa 2-3 query)."""
        facility = court.facility
        day_of_week = target_date.weekday()
        pricing_rules = list(facility.pricing_rules.filter(day_of_week=day_of_week))
        default_price = Decimal('100000')

        start_dt = datetime.combine(target_date, facility.open_time)
        end_dt = datetime.combine(target_date, facility.close_time)

        existing = set(
            BookingSlot.objects.filter(court=court, date=target_date)
            .values_list('start_time', 'end_time')
        )

        to_create = []
        current_dt = start_dt
        while current_dt + timedelta(minutes=slot_minutes) <= end_dt:
            slot_start = current_dt.time()
            slot_end = (current_dt + timedelta(minutes=slot_minutes)).time()
            if (slot_start, slot_end) not in existing:
                slot_price = cls._pick_rule_price(pricing_rules, slot_start, slot_end, default_price)
                to_create.append(BookingSlot(
                    court=court,
                    date=target_date,
                    start_time=slot_start,
                    end_time=slot_end,
                    price=slot_price,
                ))
            current_dt += timedelta(minutes=slot_minutes)

        if to_create:
            BookingSlot.objects.bulk_create(to_create, ignore_conflicts=True)
        return len(to_create)

    @classmethod
    def generate_slots_for_facility(cls, facility: Facility, target_date: date,
                                    slot_minutes: int = DEFAULT_SLOT_MINUTES):
        """
        Sinh hàng loạt slot cho TẤT CẢ sân con trong cụm sân trong 1 ngày.
        Chỉ tốn đúng 2 query (1 SELECT existing + 1 bulk_create) thay vì hàng trăm get_or_create!
        """
        courts = [c for c in facility.courts.all() if c.is_active]
        if not courts:
            return 0

        day_of_week = target_date.weekday()
        pricing_rules = [r for r in facility.pricing_rules.all() if r.day_of_week == day_of_week]
        default_price = Decimal('100000')

        start_dt = datetime.combine(target_date, facility.open_time)
        end_dt = datetime.combine(target_date, facility.close_time)

        # Tạo danh sách khung giờ trong ngày một lần duy nhất
        time_pairs = []
        current_dt = start_dt
        while current_dt + timedelta(minutes=slot_minutes) <= end_dt:
            slot_start = current_dt.time()
            slot_end = (current_dt + timedelta(minutes=slot_minutes)).time()
            slot_price = cls._pick_rule_price(pricing_rules, slot_start, slot_end, default_price)
            time_pairs.append((slot_start, slot_end, slot_price))
            current_dt += timedelta(minutes=slot_minutes)

        if not time_pairs:
            return 0

        court_ids = [c.id for c in courts]
        existing = set(
            BookingSlot.objects.filter(court_id__in=court_ids, date=target_date)
            .values_list('court_id', 'start_time', 'end_time')
        )

        to_create = []
        for court in courts:
            cid = court.id
            for slot_start, slot_end, slot_price in time_pairs:
                if (cid, slot_start, slot_end) not in existing:
                    to_create.append(BookingSlot(
                        court=court,
                        date=target_date,
                        start_time=slot_start,
                        end_time=slot_end,
                        price=slot_price,
                    ))

        if to_create:
            BookingSlot.objects.bulk_create(to_create, ignore_conflicts=True)
        return len(to_create)


class BookingEngineService:
    """
    Core Booking Engine:
    Xử lý kiểm tra trùng lịch (Concurrency Lock) và giữ chỗ nguyên tử (Atomic Lock).
    """
    LOCK_TIMEOUT_MINUTES = 10

    @classmethod
    def lock_slots_and_create_booking(cls, user=None, slot_ids=None, session_key=None, customer_name="", customer_phone="") -> tuple[bool, str, Booking | None]:
        """
        Khóa giữ chỗ đồng thời nhiều slot và tạo đơn đặt PENDING_BILL (Hỗ trợ cả khách vãng lai không cần đăng nhập).
        Sử dụng transaction.atomic() và select_for_update() để loại trừ race condition.
        """
        if not slot_ids:
            return False, "Vui lòng chọn ít nhất 1 khung giờ.", None

        # Chuẩn hóa session_key <= 64 ký tự để không lỗi VARCHAR(64) trên PostgreSQL
        if session_key and len(str(session_key)) > 64:
            import hashlib
            session_key = hashlib.sha256(str(session_key).encode('utf-8')).hexdigest()[:64]

        # Chuẩn hoá & lọc UUID hợp lệ (chống ValidationError 500 khi nhận sai định dạng)
        import uuid as _uuid
        clean_ids = []
        for raw in slot_ids:
            try:
                clean_ids.append(str(_uuid.UUID(str(raw).strip())))
            except (ValueError, AttributeError, TypeError):
                continue
        if not clean_ids:
            return False, "Khung giờ không hợp lệ. Vui lòng chọn lại trên bảng lịch.", None
        slot_ids = clean_ids

        with transaction.atomic():
            # Khóa các hàng slot trong Database
            slots = list(BookingSlot.objects.select_for_update().filter(id__in=slot_ids))

            if len(slots) != len(slot_ids):
                return False, "Một số slot đã chọn không hợp lệ.", None

            now = timezone.now()
            threshold = now - timedelta(minutes=cls.LOCK_TIMEOUT_MINUTES)

            is_auth = (user and user.is_authenticated)

            # Kiểm tra trạng thái từng slot
            for slot in slots:
                # 0. Khung giờ đã trôi qua
                if slot.is_past():
                    return False, f"Khung giờ {slot.start_time.strftime('%H:%M')} sân {slot.court.court_name} đã trôi qua.", None

                # 1. Đã được đặt và xác nhận / chờ duyệt
                if slot.booking and slot.booking.status in [BookingStatus.WAITING_APPROVAL, BookingStatus.CONFIRMED]:
                    return False, f"Khung giờ {slot.start_time.strftime('%H:%M')} sân {slot.court.court_name} đã có người đặt.", None
                
                # 2. Đang bị người khác giữ chỗ trong thời gian hiệu lực (10 phút)
                if slot.lock_time and slot.lock_time > threshold:
                    if is_auth and slot.locked_by and slot.locked_by != user:
                        return False, f"Khung giờ {slot.start_time.strftime('%H:%M')} sân {slot.court.court_name} đang được người khác giữ chỗ.", None
                    if not is_auth and slot.locked_session and session_key and slot.locked_session != session_key:
                        return False, f"Khung giờ {slot.start_time.strftime('%H:%M')} sân {slot.court.court_name} đang được người khác giữ chỗ.", None

            # 3. Kiểm tra tất cả slot phải thuộc CÙNG MỘT cụm sân
            # (nếu không, mã QR thanh toán sẽ chỉ chuyển tiền về 1 chủ sân duy nhất)
            facility_ids = {slot.court.facility_id for slot in slots}
            if len(facility_ids) > 1:
                facility_names = ', '.join(
                    Facility.objects.filter(id__in=facility_ids).values_list('name', flat=True)
                )
                return False, (
                    f"Không thể đặt khung giờ từ nhiều cụm sân khác nhau trong cùng một đơn "
                    f"({facility_names}). Vui lòng chỉ chọn khung giờ của một cụm sân."
                ), None

            # 3.1 Chốt chặn cuối cùng: cụm sân phải được Ban quản trị DUYỆT, đang hoạt động
            # VÀ chủ sân phải có gói duy trì còn hạn (đồng bộ bộ lọc trang chủ).
            published_ids = set(
                Facility.objects.published().filter(
                    id__in=facility_ids
                ).values_list('id', flat=True)
            )
            not_published = [
                name for fid, name in Facility.objects.filter(
                    id__in=facility_ids
                ).values_list('id', 'name')
                if fid not in published_ids
            ]
            if not_published:
                return False, (
                    f"Cụm sân '{', '.join(not_published)}' hiện không nhận đặt lịch "
                    "(chưa được duyệt, tạm ngưng hoặc hết hạn gói duy trì). Vui lòng chọn cụm sân khác."
                ), None

            # Tính tổng tiền
            total_amount = sum(slot.price for slot in slots)

            # Tạo đơn đặt PENDING_BILL
            booking_user = user if is_auth else None
            initial_name = customer_name or (user.get_full_name() or user.username if is_auth else "")
            initial_phone = customer_phone or (getattr(user, 'phone_number', '') if is_auth else "")

            booking = Booking.objects.create(
                customer=booking_user,
                customer_name=initial_name,
                customer_phone=initial_phone,
                total_amount=total_amount,
                status=BookingStatus.PENDING_BILL
            )

            # Cập nhật lock và liên kết slot với booking
            for slot in slots:
                slot.locked_by = booking_user
                slot.locked_session = session_key
                slot.lock_time = now
                slot.booking = booking
                slot.save()

            return True, "Khóa slot thành công! Vui lòng hoàn tất thông tin đặt sân.", booking


class CleanExpiredLocksService:
    """Dọn dẹp các đơn PENDING_BILL quá hạn 10 phút để giải phóng slot"""
    _last_cleanup_ts = 0.0

    @classmethod
    def cleanup_throttled(cls, interval_seconds: int = 30):
        """
        Gọi cleanup tối đa 1 lần mỗi `interval_seconds` trong cùng process cho các trang xem (GET),
        tránh tốn 2 round-trip DB ở mọi lần tải trang chủ/bản đồ/chi tiết sân.
        """
        import time as _time
        now_ts = _time.monotonic()
        if (now_ts - cls._last_cleanup_ts) < interval_seconds:
            return 0
        cls._last_cleanup_ts = now_ts
        return cls.cleanup()

    @classmethod
    def cleanup(cls):
        """
        Dọn dẹp các đơn PENDING_BILL quá hạn 10 phút để giải phóng slot.
        Việc dọn dẹp giờ khóa hết hạn (lock_time quá hạn) cũng nằm ở đây,
        để hàm is_locked() của Model giữ được tính thuần khiết (read-only).
        """
        expired_time = timezone.now() - timedelta(minutes=10)

        # 1. Giải phóng các slot bị khoá quá hạn mà KHÔNG gắn vào đơn nào.
        #    (Slot đã gắn đơn PENDING_BILL sẽ được xử lý ở bước 2 qua cancel_booking)
        BookingSlot.objects.filter(
            lock_time__lt=expired_time,
            booking__isnull=True,
        ).update(
            locked_by=None,
            locked_session=None,
            lock_time=None,
        )

        # 2. Hủy các đơn PENDING_BILL quá hạn (giải phóng toàn bộ slot của đơn)
        expired_bookings = Booking.objects.filter(
            status=BookingStatus.PENDING_BILL,
            created_at__lt=expired_time
        )
        count = 0
        for b in expired_bookings:
            b.cancel_booking()
            count += 1
        return count

