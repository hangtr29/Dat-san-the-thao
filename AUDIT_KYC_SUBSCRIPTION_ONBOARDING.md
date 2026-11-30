# BÁO CÁO KIỂM TRA & TRIỂN KHAI — KYC, GÓI DUY TRÌ, ONBOARDING CHỦ SÂN

- **Dự án:** SportBook (Python/Django) — thư mục `~/workspace/Dat-san-the-thao-48392b4`
- **Commit gốc:** `48392b4` (29/11/2026) — code mới pull ngày 30/11/2026
- **Ngày làm:** 30/11/2026 — vai trò Tech Lead & QA Engineer
- **Nguyên tắc:** Zero-Regression — không sửa/xóa luồng đặt sân đang chạy ổn định.
- **Kết quả kiểm chứng cuối:** `manage.py check` sạch; `manage.py migrate` OK;
  full test suite **120 tests PASS (107 cũ + 13 mới), 1 skipped, 121,97 giây**;
  runserver smoke test: `/` 302, `/facilities/` 200, `/facilities/map/` 200,
  `/users/register/` 200, `/admin/login/` 200, `/bookings/owner/kyc/` 302 (ẩn danh),
  `/bookings/dashboard/` 302 (ẩn danh), `/bookings/admin-panel/` 302 (ẩn danh),
  `/api/` 401.

---

## PHẦN 1 — BÁO CÁO KIỂM TRA (AUDIT REPORT)

### 1.1. NHIỆM VỤ 1 — Luồng đăng ký Chủ sân & xác thực hai chiều (KYC)

#### (a) Phía Chủ sân: đăng ký → hồ sơ → trạng thái chờ duyệt

| Bước | Trạng thái trước khi sửa | Bằng chứng (file:dòng) |
|---|---|---|
| Đăng ký tài khoản chọn vai trò Chủ sân | ✅ Form có chọn vai trò Owner/Customer | `users/forms.py` `CustomerRegistrationForm` (role ChoiceField); `users/views.py:10-24` `register_view` lưu user rồi redirect về `owner_dashboard` nếu là Owner |
| Tạo `OwnerProfile` khi đăng ký | ❌ **THIẾU — LỖI GÃY LUỒNG.** Đăng ký xong KHÔNG tạo `OwnerProfile`. Hồ sơ chỉ được tạo lười (lazy) khi chủ sân tự mở trang KYC lần đầu | `users/views.py:10-24` không hề chạm tới `OwnerProfile`; `OwnerProfile.objects.get_or_create` chỉ xuất hiện ở `bookings/views.py:2183` (cũ) trong `owner_kyc`, `users/apps.py:116` (chỉ cho tài khoản test `chusan`), `seed_owners.py:110` |
| Nộp hồ sơ KYC + ảnh giấy tờ | ✅ Đầy đủ: CCCD trước/sau, giấy phép KD, QR ngân hàng, số CCCD, ngân hàng nhận cọc; nộp xong set `KYC_PENDING`, thông báo cho toàn bộ superuser | `bookings/views.py:2274` (`submit_kyc`); `users/models.py:106-144` (`OwnerProfile`: `id_card_front/back`, `business_license`, `bank_qr_image`, `kyc_status` mặc định `KYC_PENDING`); `templates/bookings/owner_kyc.html` form KYC |
| Đăng ký cụm sân mới | ✅ Tạo `Facility(status=PENDING_REVIEW, is_verified=False, active_status=False)` + tự sinh sân con, bảng giá 7 ngày, slot 30 phút cho 14 ngày; thông báo cho Admin | `facilities/views_owner.py:149-153` (`FacilityRegisterView.post`); `facilities/views_owner.py:55-57` ghi rõ luồng |
| Cụm sân chờ duyệt có hiện công khai không | ✅ Không hiện. Trang danh sách, tìm kiếm gợi ý, chi tiết đều lọc `status=ACTIVE + is_verified=True + active_status=True` | `facilities/views.py:234-236` (`facility_list`), `:45-47` (search suggest), `:518-520` (detail); `facilities/models.py:341` `is_published` |

**Kết luận 1(a):** Luồng Chủ sân đã thông suốt *trừ một mắt xích gãy*: đăng ký
xong chưa có `OwnerProfile`, nên Admin không thể thấy hồ sơ của chủ sân mới
đăng ký cho tới khi người đó tự mò ra trang KYC. Đã sửa (xem Phần 2, mục 1).

#### (b) Phía Admin: thấy đủ hồ sơ để đối chiếu + bấm duyệt → cụm sân tự mở khóa?

| Hạng mục | Trạng thái trước khi sửa | Bằng chứng |
|---|---|---|
| Django Admin — xem hồ sơ KYC | ✅ Đầy đủ: xem trước ảnh CCCD trước/sau, giấy phép KD, thông tin ngân hàng, badge trạng thái KYC + gói duy trì | `users/admin.py:22` `OwnerProfileAdmin` (`front_card_preview`, `back_card_preview`, `license_preview`) |
| Django Admin — duyệt KYC 1 click | ✅ Duyệt thì **tự kích hoạt luôn** các cụm sân `PENDING_REVIEW` của chủ sân đó (set `ACTIVE + is_verified + active_status`), gửi thông báo cho chủ sân; có action từ chối + gia hạn 30/365 ngày | `users/admin.py:97-158` `approve_kyc_selected` (dòng 117: `pending_facilities = Facility.objects.filter(owner=..., status=PENDING_REVIEW)`) |
| Django Admin — duyệt cụm sân | ✅ Action "Cấp tích xanh KYC & Kích hoạt cụm sân", kèm `save_model` chống trạng thái mâu thuẫn | `facilities/admin.py` `FacilityAdmin.verify_facility_action`, `save_model` |
| Admin Hub trực quan (`/bookings/admin-panel/`) — duyệt cụm sân | ✅ Nút "Duyệt & Tích Xanh" / "Tạm ngưng" 1 click | `bookings/views_admin.py:45-51` `approve_facility`; `templates/bookings/admin_hub.html` tab `facilities` |
| Admin Hub — duyệt KYC | ⚠️ **THIẾU 2 THỨ: (1)** chỉ đổi `kyc_status` sang `VERIFIED`, **không** tự kích hoạt cụm sân đang chờ duyệt (lệch với Django Admin — cùng một thao tác "Duyệt KYC" cho kết quả khác nhau tùy chỗ bấm); **(2)** không gửi thông báo cho chủ sân. Tab KYC cũng **không hiển thị ảnh giấy tờ** — Admin chỉ thấy số CCCD + tên ngân hàng dạng text, không thể đối chiếu giấy tờ thật mà phải nhảy sang Django Admin | `bookings/views_admin.py:58-65` (bản cũ); `templates/bookings/admin_hub.html` tab `kyc` (bản cũ, không có cột giấy tờ) |
| Admin Hub — từ chối KYC | ⚠️ **THIẾU:** form không có ô nhập lý do, view luôn dùng lý do mặc định cứng; không thông báo cho chủ sân | `bookings/views_admin.py:67-73` (bản cũ, `reason = request.POST.get('reason', '') or 'Hồ sơ chưa đầy đủ...'`) |
| Sau khi duyệt, sân có hiện công khai không | ✅ Có — *nếu* duyệt qua Django Admin hoặc qua nút duyệt cụm sân ở Hub (vì `is_published` = `ACTIVE + verified + active_status`, và trang khách chỉ lọc 3 điều kiện này) | `facilities/models.py:341-349`; `facilities/views.py:234-236` |

**Kết luận 1(b):** Chức năng duyệt đã có ở cả 2 mặt (Django Admin + Hub), nhưng
**Hub duyệt KYC không mở khóa cụm sân** — đây là lỗi không nhất quán nghiêm
trọng nhất của luồng này: Admin bấm "Duyệt KYC" ở Hub rồi tưởng xong, nhưng
sân vẫn kẹt `PENDING_REVIEW` cho tới khi có người bấm thêm nút duyệt cụm sân.
Đã sửa (xem Phần 2, mục 2).

**Lưu ý thêm (không phải lỗi, cần biết):** `Facility` có giá trị mặc định
`is_verified=True, status=ACTIVE, active_status=True`
(`facilities/models.py:71,73,103`) — tức là mọi đường tạo sân *không qua*
`FacilityRegisterView` (Django Admin tạo tay, seed, shell) đều sinh sân công
khai ngay, bỏ qua khâu duyệt. Chỉ có form đăng ký cụm sân mới set đúng
`PENDING_REVIEW`. Không đổi mặc định này (đổi sẽ ảnh hưởng seed/test), nhưng
Admin cần biết khi tạo sân tay.

---

### 1.2. NHIỆM VỤ 2 — Luồng thu phí duy trì (Subscription & Monetization)

#### (a) Phía Chủ sân (`/bookings/owner/kyc/`)

| Hạng mục | Trạng thái trước khi sửa | Bằng chứng |
|---|---|---|
| Trạng thái gói hiện tại | ✅ Có: "ĐANG HOẠT ĐỘNG" / "ĐÃ HẾT HẠN / CHƯA ĐĂNG KÝ" + ngày hết hạn | `templates/bookings/owner_kyc.html:149-158` (bản cũ) |
| Còn bao nhiêu ngày | ❌ **THIẾU:** chỉ hiện ngày hết hạn, không hiện "Còn X ngày" | — |
| Bảng giá 3 gói (1 / 3 / 12 tháng) | ✅ Có: 199.000đ/30 ngày, 499.000đ/90 ngày, 1.490.000đ/365 ngày, tự seed nếu DB trống | `users/models.py:189` `SubscriptionPlan`; `users/apps.py` seed 3 gói; `bookings/views.py` `owner_kyc` fallback seed |
| Mã VietQR của Admin + tài khoản nhận phí | ❌ **THIẾU HOÀN TOÀN:** trang chỉ ghi chữ "Chuyển khoản theo QR ngân hàng của Admin" nhưng **không hiển thị ngân hàng, số tài khoản, tên chủ TK, không có mã QR nào**. Chủ sân không biết chuyển tiền đi đâu — luồng tiền đứt tại đây. Không có cấu hình nào trong `config/settings.py` hay `.env.example` | `templates/bookings/owner_kyc.html` (bản cũ); grep `ADMIN_PAYMENT`/`VietQR.*admin` toàn repo = 0 kết quả |
| Form tải biên lai | ✅ Có theo từng gói (kèm lúc mua). Nhưng: **(1)** tạo đơn không cần biên lai rồi đơn nằm chờ không có bill; **(2)** đã tạo đơn thì không có chỗ tải bill bổ sung sau; **(3)** bấm "Mua gói" nhiều lần tạo nhiều đơn `PENDING` trùng gói; **(4)** mã đơn chỉ là timestamp giây (`SUB%Y%m%d%H%M%S`) nên 2 đơn cùng giây sẽ trùng mã (cột `unique=True`) và lỗi 500 | `bookings/views.py:2306` (bản cũ, `buy_plan`); `users/models.py:215` `SubscriptionOrder.order_code unique=True` |
| Lịch sử đơn gói | ✅ Có: tên gói, mã đơn, ngày tạo, trạng thái | `templates/bookings/owner_kyc.html` (bản cũ) |
| Kích hoạt gói dùng thử | ❌ **THIẾU:** không có cơ chế dùng thử nào trong code (grep `trial` = 0 kết quả) | — |

#### (b) Phía Admin

| Hạng mục | Trạng thái trước khi sửa | Bằng chứng |
|---|---|---|
| Admin Hub tab "Duyệt Gói Duy Trì" — danh sách đơn | ✅ Có: mã đơn, chủ sân, gói, số tiền, trạng thái | `bookings/views_admin.py` (tab `subscriptions`); `templates/bookings/admin_hub.html` tab `subscriptions` |
| Xem ảnh biên lai ở Hub | ❌ **THIẾU:** bảng đơn không có cột biên lai — Admin không đối soát được tiền từ Hub, phải sang Django Admin | `templates/bookings/admin_hub.html` (bản cũ) |
| Duyệt 1 click → cộng ngày `subscription_expires_at` | ✅ Có: `approve_order()` set `APPROVED + approved_at/by`, gọi `profile.extend_subscription(plan.duration_days)` (cộng dồn, hết hạn thì tính từ hiện tại); có action từ chối + thông báo | `users/models.py:259-273` `approve_order()`; `users/models.py:175` `extend_subscription()`; `bookings/views_admin.py:76-83` `approve_subscription` |
| Django Admin đơn gói | ✅ Đầy đủ: xem trước ảnh biên lai 250px, action duyệt/từ chối, `readonly_fields` chống sửa tiền | `users/admin.py:185-252` `SubscriptionOrderAdmin` |
| Gia hạn tay cho chủ sân | ✅ Có action +30 ngày / +365 ngày trên `OwnerProfile` | `users/admin.py` `extend_30_days`, `extend_365_days` |

**Kết luận 1.2:** Logic tiền (Model + duyệt + cộng ngày) đã đủ, nhưng **giao
diện phía Chủ sân thiếu đúng thứ quan trọng nhất — tài khoản/VietQR của Admin
để chuyển khoản** — và phía Admin Hub thiếu cột xem biên lai. Đã sửa (Phần 2,
mục 3). Không viết lại Django Admin (đã đủ, không trùng lặp).

#### (c) Điều kiện nhận khách liên quan gói duy trì

`Facility.can_accept_bookings()` (`facilities/models.py:117`) yêu cầu
`ACTIVE + active_status` **và** `owner_profile.is_subscription_active()` (nếu
có profile). Nhưng `is_published` và bộ lọc trang khách **không** kiểm tra gói
duy trì — sân hết hạn gói vẫn hiện trong danh sách (chỉ chặn ở tầng đặt sân).
Đây là hành vi có sẵn, không đổi trong đợt này (đổi sẽ ảnh hưởng luồng đặt
sân); ghi nhận để cân nhắc ở đợt sau: nên ẩn sân hết hạn gói khỏi trang chủ
hoặc hiện cảnh báo "hết hạn gói" cho khách.

---

### 1.3. NHIỆM VỤ 3 — Onboarding step-by-step cho Chủ sân mới

| Hạng mục | Trạng thái trước khi sửa |
|---|---|
| Stepper / wizard / thanh tiến trình | ❌ **KHÔNG CÓ GÌ.** Grep `stepper/onboarding/"Bước "` toàn bộ `templates/` + `bookings/views.py` = 0 kết quả. Chủ sân mới đăng ký xong bị đưa thẳng vào Dashboard đầy đủ menu (đơn đặt, doanh thu, đánh giá, cấu hình, duyệt bill...) không có hướng dẫn nào |
| Gợi ý duy nhất có sẵn | Chỉ có banner cảnh báo khi có cụm sân `PENDING_REVIEW` (`templates/bookings/owner_dashboard.html`, đầu file) và menu sidebar có link "Xác Thực & Gói Duy Trì" (`templates/base_owner.html`) — không dẫn dắt theo thứ tự, không cho biết "bấm vào đâu tiếp theo" |
| Dữ liệu để tính bước | ✅ Đã đủ sẵn trong DB: `kyc_status`, `Facility` + `Court`, `subscription_expires_at`, `is_published` — chỉ thiếu lớp hiển thị |

**Kết luận 1.3:** Cần xây mới hoàn toàn stepper 4 bước trên Dashboard, tính từ
trạng thái thật. Đã làm (Phần 2, mục 4).

---

## PHẦN 2 — DANH SÁCH THAY ĐỔI CODE

### Mục 1 — Đăng ký Owner tạo ngay hồ sơ KYC chờ duyệt (Nhiệm vụ 1)

- **`users/forms.py`** — `CustomerRegistrationForm.save()`: sau `user.save()`,
  nếu `role == OWNER` thì `OwnerProfile.objects.get_or_create(user=user)`
  (mặc định `KYC_PENDING`). Đăng ký Customer không tạo hồ sơ.
- **`bookings/tests_kyc_subscription_onboarding.py`** (mới) —
  `OwnerRegistrationCreatesProfileTest`: đăng ký Owner → có `OwnerProfile`
  `KYC_PENDING`; đăng ký Customer → không có hồ sơ.

### Mục 2 — Admin Hub duyệt KYC mở khóa cụm sân + thông báo (Nhiệm vụ 1)

- **`bookings/views_admin.py:57-91`** — action `approve_kyc`: sau khi set
  `KYC_VERIFIED`, tự kích hoạt toàn bộ `Facility` `PENDING_REVIEW` của chủ sân
  đó (`ACTIVE + is_verified=True + active_status=True`), gửi thông báo KYC +
  thông báo duyệt từng cụm sân (đồng bộ với
  `users/admin.py:97-158` `approve_kyc_selected`). Action `reject_kyc`: thêm
  thông báo cho chủ sân kèm lý do Admin nhập (trước đây im lặng).
- **`templates/bookings/admin_hub.html`** (tab KYC) — thêm cột **"Giấy Tờ Đối
  Chiếu"**: thumbnail 48px bấm để xem gốc của CCCD mặt trước/sau, giấy phép
  KD, mã VietQR ngân hàng của chủ sân (hiện "Chưa tải giấy tờ" nếu trống);
  thêm ô nhập **lý do từ chối** trong form duyệt (view đã đọc `POST reason`
  từ trước nhưng form không có ô nhập nên luôn dùng lý do mặc định).
- Không đổi `users/admin.py` và `facilities/admin.py` (đã đúng).

### Mục 3 — Luồng thu phí duy trì: VietQR Admin, số ngày còn lại, dùng thử, chống trùng đơn (Nhiệm vụ 2)

- **`config/settings.py`** — thêm 4 cấu hình tài khoản nhận phí của Admin
  (`ADMIN_PAYMENT_BANK_NAME/BANK_ID/ACCOUNT_NUMBER/ACCOUNT_HOLDER`, đọc từ
  biến môi trường, mặc định là **tài khoản DEMO** `MBBank / mb /
  0988112233 / SPORTBOOK` — trùng số demo đã dùng sẵn trong `users/apps.py`
  và `seed_data.py`; comment trong code yêu cầu thay bằng tài khoản thật khi
  vận hành thật). **`​.env.example`** — thêm 4 biến tương ứng.
- **`users/models.py:145`** — thêm `OwnerProfile.trial_used` (Boolean,
  mặc định `False`) + **`users/migrations/0004_ownerprofile_trial_used.py`**
  (mới, sinh bằng `makemigrations`); thêm
  `OwnerProfile.subscription_days_left()` (`:161`, làm tròn lên, 0 nếu hết
  hạn/chưa có gói).
- **`bookings/views.py` — `owner_kyc` (`:2258`)**:
  - Context mới: `subscription_days_left`, `trial_available`, `trial_used`,
    `admin_payment`; mỗi `plan` được gắn `vietqr_url` (VietQR động
    `img.vietqr.io` kèm đúng số tiền + nội dung `SPORTBOOK <username> <tên
    gói>`, cùng chuẩn với `Facility.generate_vietqr_url`) và
    `transfer_memo`.
  - Action `buy_plan`: mã đơn duy nhất `SUB<timestamp><4 ký tự ngẫu nhiên>`
    (trước đây chỉ timestamp giây, dễ trùng); **không tạo trùng đơn
    `PENDING` cùng gói** — dùng lại đơn cũ và cập nhật biên lai nếu có tải
    lên.
  - Action `upload_proof` (mới): tải biên lai bổ sung cho đơn `PENDING` đã
    tạo (chủ sân tạo đơn → chuyển khoản → quay lại tải bill).
  - Action `activate_trial` (mới): kích hoạt dùng thử **7 ngày miễn phí, mỗi
    tài khoản 1 lần duy nhất** (chặn bấm lần 2, chặn khi gói đang còn hạn).
- **`templates/bookings/owner_kyc.html`**:
  - Hộp trạng thái gói: thêm "Còn X ngày".
  - Hộp **dùng thử 7 ngày** (chỉ hiện khi chưa dùng và gói không còn hạn;
    hiện ghi chú đã dùng khi `trial_used`).
  - Hộp **"Chuyển khoản phí duy trì cho Admin"**: mã VietQR chung + ngân
    hàng / số tài khoản / chủ tài khoản (hiện cảnh báo nếu Admin chưa cấu
    hình).
  - Mỗi gói: thêm mã VietQR riêng (đúng số tiền + nội dung chuyển khoản).
  - Lịch sử đơn: thêm thumbnail + link "Xem biên lai", lý do từ chối (nếu
    có), và form **"Tải biên lai"** cho đơn `PENDING` chưa có/chưa đủ bill.
- **`templates/bookings/admin_hub.html`** (tab subscriptions) — thêm cột
  **"Biên Lai"**: thumbnail 56px bấm xem ảnh gốc (hiện "Chưa có ảnh" nếu
  trống). Logic duyệt/từ chối giữ nguyên (đã đúng, gọi
  `SubscriptionOrder.approve_order()` để cộng ngày).

### Mục 4 — Stepper onboarding 4 bước trên Dashboard (Nhiệm vụ 3)

- **`bookings/views.py:1175`** — hàm mới `_get_onboarding_steps(user,
  my_facilities)`: tính 4 bước từ trạng thái thật —
  (1) KYC xong chưa (`kyc_status == VERIFIED`); (2) đã có cụm sân + sân con
  đang hoạt động chưa; (3) gói duy trì còn hạn không; (4) đã sẵn sàng đón
  khách chưa (1+2+3 xong **và** có cụm sân `is_published`). Mỗi bước có
  `state` = `done` (tích xanh) / `current` (nút hành động chính) / `locked`
  (chưa mở khóa) và `action_url` trỏ đúng trang thật (KYC, đăng ký cụm sân /
  quản lý sân con, xem gói, xem lịch). Chỉ tính cho tài khoản Owner (Admin
  xem dashboard giám sát thì không có onboarding).
- **`bookings/views.py:1371,1404-1406`** — `owner_dashboard` đưa
  `onboarding_steps / onboarding_complete / onboarding_done_count` vào
  context.
- **`templates/bookings/owner_dashboard.html`** — khối stepper ngay đầu trang
  (sau banner hồ sơ chờ duyệt): lưới 4 bước, mỗi bước có vòng số/tích/khóa,
  nhãn trạng thái, mô tả và nút hành động (bước hiện tại) hoặc nút "Hoàn
  thành" (bước xong) hoặc "Hoàn thành bước trước để mở" (bước khóa). Khi đủ
  4 bước, stepper ẩn và hiện banner xanh "Bạn đã hoàn thành cả 4 bước
  onboarding". Stepper chỉ là hướng dẫn — không chặn truy cập các trang
  trong menu (zero-regression).

### Mục 5 — Tests mới (13 tests)

- **`bookings/tests_kyc_subscription_onboarding.py`** (mới, 13 tests):
  đăng ký Owner/Customer; Hub duyệt KYC kích hoạt sân + hiện công khai; tab
  KYC hiện cột giấy tờ; trang KYC hiện VietQR Admin + nút dùng thử; dùng thử
  1 lần duy nhất cộng đúng 7 ngày; mua gói không trùng đơn; tải biên lai bổ
  sung rồi Admin duyệt cộng đúng 30 ngày; tab subscriptions hiện cột biên
  lai; stepper cho chủ mới (`current/locked/locked/locked`), đủ 4 bước khi
  KYC + sân + gói + công khai, dashboard render/ẩn stepper đúng trạng thái.

### Không đổi (cố tình giữ nguyên)

- Toàn bộ luồng đặt sân của khách (`lock_slots`, checkout, upload bill,
  approve/reject đơn), `Facility` mặc định, `can_accept_bookings`,
  `users/admin.py`, `facilities/admin.py`, Django Admin các model khác.

---

## PHẦN 3 — KỊCH BẢN TEST THỦ CÔNG TRÊN TRÌNH DUYỆT

Chuẩn bị: chạy `python manage.py runserver` trong
`~/workspace/Dat-san-the-thao-48392b4` (dùng `.venv`), mở
`http://127.0.0.1:8001/`. Tài khoản Admin sẵn có: `admin / admin123`
(tự seed khi chạy server lần đầu — xem `users/apps.py`).

### Kịch bản A — Chủ sân mới: đăng ký → KYC → tạo cụm sân

1. Mở `/users/register/`, đăng ký tài khoản mới: vai trò **"Chủ sân (Quản lý
   cụm sân)"**, điền họ tên, SĐT, mật khẩu. Bấm Đăng ký.
   → **Kỳ vọng:** tự đăng nhập, chuyển tới `/bookings/dashboard/`.
2. Trên Dashboard, kiểm tra **stepper 4 bước** ở đầu trang: Bước 1 "Đang
   thực hiện" với nút **"Nộp hồ sơ KYC"**; Bước 2/3/4 hiện **"Chưa mở khóa"**
   (ổ khóa xám). Số đếm hiển thị "Đã xong 0/4 bước".
3. Bấm **"Nộp hồ sơ KYC"** → trang `/bookings/owner/kyc/`. Điền số CCCD,
   ngân hàng + STK + chủ TK, tải ảnh CCCD mặt trước, mặt sau, giấy phép KD,
   ảnh QR ngân hàng. Bấm **"Gửi hồ sơ xác thực"**.
   → **Kỳ vọng:** thông báo thành công, badge trạng thái chuyển "Chờ xác
   minh".
4. Bấm menu **"Đăng ký cụm sân"** (`/facilities/owner/facility/register/`),
   điền tên cụm sân, địa chỉ, hotline, tài khoản ngân hàng, chọn môn, số sân
   con, giá thường/cao điểm. Bấm gửi.
   → **Kỳ vọng:** thông báo đã gửi hồ sơ; Dashboard hiện banner vàng "Hồ sơ
   ... đang chờ Ban quản trị duyệt"; stepper: Bước 2 chuyển "Đang thực hiện"
   (hoặc "Đã xong" vì sân con đã tự sinh), Bước 3 vẫn khóa.
5. Mở trang chủ `/facilities/` bằng tab ẩn danh, tìm tên cụm sân mới.
   → **Kỳ vọng: KHÔNG thấy** cụm sân (đang chờ duyệt).

### Kịch bản B — Admin duyệt KYC → sân tự mở khóa (kiểm tra lỗi đã sửa)

6. Đăng xuất, đăng nhập Admin `admin / admin123`. Mở
   `/bookings/admin-panel/?tab=kyc`.
   → **Kỳ vọng:** thấy hồ sơ chủ sân mới đăng ký ngay trong danh sách (nhờ
   Mục 1 — trước đây phải chờ chủ sân tự mở trang KYC mới thấy), kèm
   **thumbnail ảnh CCCD/giấy phép/QR** bấm vào xem được ảnh gốc.
7. Bấm **"Duyệt KYC"** cho hồ sơ đó.
   → **Kỳ vọng:** thông báo "Đã duyệt hồ sơ KYC... Đồng thời kích hoạt 1
   cụm sân đang chờ duyệt." (trước đây chỉ duyệt KYC, sân vẫn kẹt chờ).
8. Mở tab **"Duyệt Cụm Sân"** (`?tab=facilities`): cụm sân đã ở trạng thái
   "Đang hoạt động" + "Đã xác thực".
9. Mở trang chủ `/facilities/` bằng tab ẩn danh, tìm tên cụm sân.
   → **Kỳ vọng: THẤY** cụm sân, bấm vào xem được chi tiết, sân con, bảng
   giá. (Kiểm tra chéo: vào `/admin/users/ownerprofile/` và
   `/admin/facilities/facility/` cũng thấy trạng thái tương ứng.)
10. (Kiểm tra từ chối) Tạo thêm 1 chủ sân khác, nộp KYC thiếu giấy tờ, Admin
    nhập lý do vào ô "Lý do từ chối" rồi bấm **"Từ chối"**.
    → **Kỳ vọng:** chủ sân đó đăng nhập lại vào trang KYC thấy đúng lý do
    vừa nhập + được nộp lại hồ sơ.

### Kịch bản C — Gói duy trì: VietQR Admin → biên lai → Admin duyệt → cộng ngày

11. Đăng nhập lại tài khoản chủ sân ở Kịch bản A, mở
    `/bookings/owner/kyc/`.
    → **Kỳ vọng:** hộp **"Chuyển khoản phí duy trì cho Admin"** hiện mã
    VietQR + ngân hàng MBBank / STK 0988112233 / chủ TK SPORTBOOK (tài khoản
    DEMO — xem lưu ý cuối); mỗi gói có **mã VietQR riêng** đúng số tiền
    (199.000đ / 499.000đ / 1.490.000đ) và nội dung `SPORTBOOK <username>
    <tên gói>`; hộp trạng thái gói hiện "CHƯA ĐĂNG KÝ" (chưa có "Còn X ngày").
12. (Dùng thử) Bấm **"Kích hoạt dùng thử 7 ngày"**.
    → **Kỳ vọng:** trạng thái gói chuyển "ĐANG HOẠT ĐỘNG", hiện **"Còn 7
    ngày"**; hộp dùng thử biến mất; bấm lại (tải lại trang, hộp đã ẩn) không
    cộng thêm ngày. **Lưu ý:** để test tiếp bước 13-15 với gói trả phí, dùng
    tài khoản chủ sân khác chưa dùng thử, hoặc đợi Admin duyệt gói (bước 15)
    — gói trả phí cộng dồn lên trên 7 ngày dùng thử.
13. Chọn gói 1 tháng, **không tải biên lai**, bấm **"Mua gói"**.
    → **Kỳ vọng:** tạo 1 đơn `SUB...` trạng thái "Chờ Ban quản trị duyệt";
    trong lịch sử đơn, đơn này có form **"Tải biên lai"**.
14. Bấm **"Mua gói"** lần nữa cho cùng gói 1 tháng.
    → **Kỳ vọng:** KHÔNG tạo đơn mới (vẫn chỉ 1 đơn chờ duyệt), hiện thông
    báo đã có đơn chờ duyệt. (Trước đây tạo trùng đơn.)
15. Ở đơn chờ duyệt, chọn 1 ảnh biên lai bất kỳ rồi bấm **"Tải biên lai"**.
    → **Kỳ vọng:** đơn hiện thumbnail "Xem biên lai" bấm xem được ảnh.
16. Đăng nhập Admin, mở `/bookings/admin-panel/?tab=subscriptions`.
    → **Kỳ vọng:** thấy đơn vừa tạo, **cột "Biên Lai" hiện thumbnail ảnh**
    bấm xem được (trước đây không có cột này). Bấm **"Duyệt & Gia hạn"**.
    → **Kỳ vọng:** đơn chuyển "Đã duyệt"; đăng nhập lại chủ sân, trang KYC
    hiện gói "ĐANG HOẠT ĐỘNG" + "Còn 30 ngày" (hoặc 37 ngày nếu đang trong
    7 ngày dùng thử — cộng dồn); stepper Bước 3 chuyển "Đã xong".
17. (Kiểm tra từ chối đơn) Tạo đơn gói khác không tải bill, Admin bấm
    **"Từ chối"** → chủ sân thấy đơn "Bị từ chối" kèm lý do.

### Kịch bản D — Onboarding hoàn tất → đón khách

18. Sau khi xong A + B + C (KYC đã duyệt, cụm sân đã công khai, gói còn hạn),
    đăng nhập chủ sân, mở Dashboard.
    → **Kỳ vọng:** stepper biến mất, thay bằng banner xanh "Bạn đã hoàn
    thành cả 4 bước onboarding — cụm sân đã sẵn sàng đón khách."
19. Bấm **"Xem lịch đặt sân"** (hoặc menu Lịch) → trang
    `/bookings/owner/calendar/`: xem lịch trống/đã đặt theo ngày/tuần.
20. Đặt thử 1 sân với vai trò khách (tab ẩn danh, không đăng nhập cũng được
    theo luồng đặt sân hiện có), tải bill → chủ sân vào Dashboard tab Đơn
    đặt, thấy đơn "Chờ duyệt", bấm vào xem được **ảnh chuyển khoản của
    khách**, bấm Xác nhận/Từ chối như luồng cũ.
    → **Kỳ vọng:** toàn bộ luồng đặt sân cũ vẫn chạy bình thường
    (zero-regression).

---

## CÁC ĐIỂM CÒN TỒN ĐỌNG / CHƯA ĐÓNG (ghi nhận trung thực)

1. **Tài khoản nhận phí của Admin đang là DEMO** (`MBBank 0988112233 /
   SPORTBOOK`, trùng số demo có sẵn trong repo). Chưa có tài khoản thật nào
   trong code hay tài liệu dự án. Khi vận hành thật, Admin phải đặt 4 biến
   môi trường `ADMIN_PAYMENT_*` (đã có trong `.env.example` + comment trong
   `config/settings.py`). Không tự bịa thêm số tài khoản "thật".
2. **Sân hết hạn gói vẫn hiện trên trang chủ.** `is_published` và bộ lọc
   trang khách không kiểm tra gói duy trì; chỉ `can_accept_bookings()` chặn
   ở tầng đặt sân. Cần quyết định sản phẩm ở đợt sau: ẩn sân hết hạn khỏi
   danh sách hay chỉ cảnh báo.
3. **`Facility` mặc định `ACTIVE + is_verified=True`** (`facilities/models.py:71,73,103`):
   sân tạo tay qua Django Admin/shell/seed sẽ công khai ngay, bỏ qua duyệt.
   Chỉ form đăng ký cụm sân mới set đúng `PENDING_REVIEW`. Không đổi mặc
   định trong đợt này để tránh ảnh hưởng seed/test.
4. **Admin Hub chưa có trang xem chi tiết 1 hồ sơ KYC riêng** (chỉ xem
   thumbnail trong bảng + Django Admin xem đầy đủ). Đủ dùng cho quy mô hiện
   tại; nếu cần sẽ tách trang chi tiết ở đợt sau.
5. **Chưa có cổng thanh toán online thật** (VNPay/MoMo): luồng tiền hiện là
   chuyển khoản VietQR + tải biên lai + Admin đối soát tay, đúng như thiết
   kế gốc của dự án (`SubscriptionOrder.payment_proof`).
6. Test suite chạy 122 giây (chủ yếu do 107 tests cũ). Không có test trình
   duyệt thật (Selenium/Playwright) — các bước Phần 3 cần bấm tay theo kịch
   bản.
