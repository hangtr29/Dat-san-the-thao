"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os
import shutil
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

is_serverless = bool(
    os.environ.get('VERCEL')
    or os.environ.get('AWS_LAMBDA_FUNCTION_NAME')
    or '/var/task' in str(BASE_DIR)
)


def _table_exists(db_file: str, table_name: str) -> bool:
    if not os.path.exists(db_file) or os.path.getsize(db_file) == 0:
        return False
    try:
        conn = sqlite3.connect(db_file)
        cur = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        exists = cur.fetchone() is not None
        conn.close()
        return exists
    except Exception:
        return False


has_external_db = bool(
    (
        os.environ.get('DATABASE_URL_UNPOOLED')
        or os.environ.get('POSTGRES_URL_NON_POOLING')
        or os.environ.get('DATABASE_URL')
        or os.environ.get('POSTGRES_URL')
        or ''
    ).strip()
)

# Đảm bảo database ở /tmp có quyền đọc ghi và đủ bảng trên môi trường Vercel Serverless
needs_bootstrap = False
if is_serverless and not has_external_db:
    tmp_db = '/tmp/db.sqlite3'
    orig_db = BASE_DIR / 'db.sqlite3'
    if not os.path.exists(tmp_db) and orig_db.exists():
        try:
            shutil.copyfile(str(orig_db), tmp_db)
            os.chmod(tmp_db, 0o666)
        except Exception:
            pass
    needs_bootstrap = not _table_exists(tmp_db, 'facilities_facility')

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def _bootstrap_serverless_db():
    """Chạy migrate và nạp đủ 6 cụm sân + mô tả + giá riêng + dịch vụ + coupon cho Vercel (SQLite hoặc PostgreSQL)."""
    from django.core.management import call_command
    from django.db import connection, transaction

    is_sqlite = connection.vendor == 'sqlite'
    if is_sqlite:
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA synchronous = OFF;')
            cursor.execute('PRAGMA temp_store = MEMORY;')

    call_command('migrate', '--noinput', verbosity=0)

    from facilities.models import Facility
    if Facility.objects.exists():
        if is_sqlite:
            with connection.cursor() as cursor:
                cursor.execute('PRAGMA synchronous = FULL;')
        return

    from bookings.services import SlotGeneratorService

    orig_gen = SlotGeneratorService.__dict__.get('generate_slots_for_facility')
    # Bỏ qua sinh sẵn hàng nghìn slot lúc cold-start (views.py sẽ tự sinh on-demand theo ngày khách chọn)
    SlotGeneratorService.generate_slots_for_facility = classmethod(
        lambda cls, facility, target_date: 0
    )
    try:
        import seed_data
        import seed_map_facilities
        import seed_owners
        import seed_facility_descriptions
        import seed_facility_pricing
        import seed_coupons

        with transaction.atomic():
            seed_data.seed()
            seed_map_facilities.seed()
            seed_owners.seed_owners()
            seed_facility_descriptions.main()
            seed_facility_pricing.main()
            seed_coupons.main()
    finally:
        if orig_gen is not None:
            SlotGeneratorService.generate_slots_for_facility = orig_gen
        if is_sqlite:
            with connection.cursor() as cursor:
                cursor.execute('PRAGMA synchronous = FULL;')


if needs_bootstrap:
    # Tạm bỏ qua DDL thủ công trong AppConfig.ready() để migrate tạo đủ bảng không bị xung đột
    _orig_argv = list(sys.argv)
    sys.argv = ['manage.py', 'migrate']
    try:
        application = get_wsgi_application()
        try:
            _bootstrap_serverless_db()
        except Exception:
            pass
    finally:
        sys.argv = _orig_argv
elif is_serverless and has_external_db:
    _orig_argv = list(sys.argv)
    sys.argv = ['manage.py', 'migrate']
    try:
        application = get_wsgi_application()
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        from django.core.management import call_command

        # Fast-path: kiểm tra nhanh migration mới nhất trong 1 query nhỏ thay vì quét toàn bộ graph mỗi lần cold-start
        migrations_up_to_date = False
        try:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM django_migrations "
                    "WHERE (app = 'facilities' AND name = '0012_add_facility_subscription_expires_at') "
                    "   OR (app = 'users' AND name = '0007_add_subscription_order_facility')"
                )
                row = cur.fetchone()
                migrations_up_to_date = bool(row and row[0] >= 2)
        except Exception:
            migrations_up_to_date = False

        if not migrations_up_to_date:
            existing_tables = connection.introspection.table_names()
            if 'facilities_facility' not in existing_tables:
                _bootstrap_serverless_db()
            else:
                executor = MigrationExecutor(connection)
                plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
                if plan:
                    call_command('migrate', '--noinput', verbosity=0)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        sys.argv = _orig_argv
else:
    application = get_wsgi_application()

app = application
