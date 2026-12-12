# BaleNet_Telegram_bot

## جریان کار
1. `germany/main.py` کانفیگ‌ها را جمع می‌کند، روی سرور ایران تست و رتبه‌بندی و در کانال منتشر می‌کند.
2. هر پست جدید کانال (خودکار یا دستی) استخراج، با پرچم کشور ریمارک و به `/root/py/links.txt` فرستاده می‌شود.
3. `iran/sc.py` لینک‌ها را روی همه‌ی کلاینت‌های 3x-ui اعمال می‌کند.

## نصب
- آلمان: کل پوشه‌ی `germany/` (شامل `linkutils.py` و `rename/`) و `config.py` خودتان.
- ایران: `sc.py` در `/root/py/` و فایل `xui.env` (نمونه: `iran/xui.env.example`).
- اکانت کاربری باید عضو کانال مقصد باشد.

## تنظیمات اختیاری config.py
`CYCLE_MINUTES=15`, `MAX_TEST_CANDIDATES=600`, `TEST_BATCH_SIZE=200`,
`RETEST_FAILED_MINUTES=90`, `MAX_PER_HOST=2`, `USE_DEEP_VERIFY=True`, `IRAN_PY_DIR="/root/py"`
