# تطبیق با متن اصلیِ تکلیف (code_artifact.txt)

این سند، متنِ اصلیِ فارسیِ پروژه (`docs/code_artifact.txt`) را بند به بند با پیاده‌سازیِ فعلی تطبیق
می‌دهد تا مطمئن شویم چیزی جا نمانده. هر ردیف می‌گوید کجا پوشش داده شده و شاهدش کجاست.

> پیش‌تر صورتِ پروژه فقط به‌صورت PDF قفل‌شده بود و من بر اساس بازنویسیِ آن در `docs/MASTER_PROMPT.md`
> کار می‌کردم. حالا متنِ اصلی در دسترس است و مستقیم با آن تطبیق داده شد؛ بازنویسی با اصل مطابق بود.

## دو موردی که هنگام همین تطبیق پیدا و اصلاح شد
1. **فایل پایپ‌لاین CI کامیت نشده بود.** قانونِ `\.*` در `.gitignore` کلِ پوشهٔ `.github/` را نادیده
   می‌گرفت، پس `.github/workflows/pvt.yml` (تحویلیِ الزامی، بند ۳٫۵) در مخزن نبود. قانون اصلاح شد و
   فایل کامیت شد.
2. **نمونهٔ بستهٔ بازتولید در مخزن نبود.** بسته‌ها فقط هنگام اجرا ساخته می‌شدند. حالا یک نمونهٔ کامل و
   خودبسنده برای هر هدف در `examples/bundles/` کامیت شده و با `pvt replay` بازتولیدش تأیید شد.

## جدول تطبیق

| بند متن اصلی | خواسته | کجا پیاده شده | شاهد |
|---|---|---|---|
| ۱ (هدف) | با اجرای واقعی: آیا خطا روی وصله باقی است؟ آیا رفتار درست حفظ شده؟ پیوند یافته به diff؛ شواهد تکرارپذیر؛ «ندیدن ≠ نبودن» | `cli.py`, `verdict.py`, `correlate.py`, `repro.py`, `report.py` | `docs/evidence/audit/scenarios_run.txt`؛ کاوئتِ گزارش‌ها |
| ۲ (دامنه) ELF C/C++، ورودی فایل/argv/stdin | هدف‌ها ELF؛ ورودی از stdin (jq) و فایل (recsum)؛ argv هم در config/`run.py` پشتیبانی می‌شود | `targets/*/target.yaml`, `run.py:run_once` | scenarios_run.txt |
| ۲ اجرای پویا اجباری | همهٔ احکام از اجرای واقعی | `run.py` | scenarios_run.txt |
| ۲ قابلیت تعمیم (فقط با config) | هیچ نام هدف/تابع در `src/`؛ افزودن هدف فقط با `target.yaml` | `config.py`; `tests/unit/test_no_hardcoding.py` | `docs/evidence/audit/hardcoding_grep.txt` (خالی) |
| ۲ معیار صحت مستقل، تأیید مدرس | `ORACLE.md` هر هدف؛ `oracle_source` اجباری | `config.py`, `targets/*/ORACLE.md` | make_test.txt (test_config) |
| ۳٫۱ پیوند یافته به وصله (هسته) | تطبیق پشته/مسیر با فایل/تابع/ناحیهٔ تغییر؛ حالت «تغییر در فراخواننده»؛ شواهد ناکافی → نامشخص | `correlate.py:correlate` | unseen `caller_fix` → relation **linked** (`unseen_run.txt`) |
| ۳٫۱ تفکیک وضعیت‌ها (۵ حالت) | Fixed/IncompleteFix/NewIssue/FuncRegression/Inconclusive | `verdict.py:compute_verdict` | `test_verdict`؛ unseen `new_issue`→NEW_ISSUE |
| ۳٫۱ هر ورودی خطاساز روی هر دو نسخه | اجرای هر ورودی روی base و patched | `cli.py:cmd_validate` | `report.json: test_runs` |
| ۳٫۱ رگرسیون = base درست، patched نقض | منطقِ رگرسیون | `verdict.py` | regression→20 (`scenarios_run.txt`) |
| ۳٫۲ آزمون‌های معتبر/مرزی/نامعتبر | سه مجموعهٔ تست | `target.yaml`, `report.json: functional` | scenarios_run.txt |
| ۳٫۲ نوع خطا/روش تشخیص/نحوه خاتمه | طبقه‌بندیِ کامل | `classify.py:classify` | `tests/integration/test_fixtures.py` (۸ کلاس خطا) |
| ۳٫۲ تفکیک بیلد release و sanitized | دو بیلد جدا، گزارش جدا | `build.py`, `report.py` | `report.json: builds`؛ recsum canary(release)/ASan(sanitized) |
| ۳٫۳ بستهٔ بازتولید (hash/env/دستور)، ۳ بازپخش، flaky | manifest + input + binary + replay.sh | `repro.py` | **`examples/bundles/`** (replay=REPRODUCED) |
| ۳٫۳ کوچک‌سازی خودکار، «همان خطا» نه exit غیرصفر | ddmin با معیارِ امضا | `minimize.py:ddmin` | `test_minimize`؛ `minimized.bin` در بسته (۱۰۹→۳۵ بایت) |
| ۳٫۳ تولید خودکار آزمون رگرسیون، استفاده در اجرای بعد | رشدِ corpus + استفادهٔ خودکار | `repro.py`, `cli.py` | `scenarios_run.txt` (corpus pickup)؛ `regression/` |
| ۳٫۴ RELRO/PIE/NX/Canary + هشدار تغییر | با pyelftools؛ مقایسهٔ base/patched | `hardening.py` | `report.json: hardening`؛ unseen `harden_weaken` (هشدار) |
| ۳٫۵ CLI + گزارش خوانا + JSON ساختاریافته | validate/replay/discover؛ md + json | `cli.py`, `report.py` | `examples/reports/*/report.{json,md}` |
| ۳٫۵ کدهای خروج ۰/۱۰/۲۰/۳۰/۴۰ و اولویت ۳۰>۱۰>۲۰>۴۰>۰ | `verdict.py` | scenarios(۰/۱۰/۲۰), unseen(۳۰), `test_verdict`(۴۰ و ۱۶ ترکیب) | scenarios_run.txt, unseen_run.txt, pytest_full.txt |
| ۳٫۵ همهٔ یافته‌ها/وضعیت‌ها در JSON بمانند | flags + findings نگه‌داری می‌شوند | `report.py` | `report.json` (۱۳ کلید، flags+findings کامل) |
| ۴ دو برنامهٔ مستقل، ≥۱ واقعی | jq (CVE-2015-8863) + recsum | `targets/` | `VERSIONS.md`; scenarios_run.txt |
| ۴ چهار نسخه → ۰/۱۰/۲۰ + تریگر جایگزینِ ثبت‌شده | base/correct/incomplete/regression؛ `sec_alt_768`, `sec_city100` | `targets/*/patches`, `tests/security` | scenarios_run.txt |
| ۴ وصله‌های ندیده، مستقل از نام فایل | `--patch FILE` + اجرای با نام تصادفی | `build.py`, `scripts/run_unseen.sh` | `unseen_run.txt` (۵ وصله + تستِ تغییر نام) |
| ۵ بدون LLM در منطق، قطعی | هیچ LLM در مسیرِ حکم؛ `discover --llm` اختیاری/خاموش | `src/pvt/*`, `discover.py` | `docs/evidence/audit/offline_no_llm.txt` |
| ۵ دفاع فردی (تغییر محدود) | نمونه‌تغییرها برای هر عضو | `docs/DEFENSE.md` | DEFENSE.md |
| ۵ محیط ایزوله (کانتینر، محدودیت منابع) | rlimitها + env ثابت + pgroup؛ Dockerfile `--network none` | `run.py`, `Dockerfile`, `.github/workflows/pvt.yml` | run.py؛ pvt.yml |
| ۵ تحویلی‌ها (کد، config، نسخه‌ها، تست‌ها، **بسته‌ها**، گزارش‌ها، **پایپ‌لاین**، راهنما) | همه موجودند | مخزن | `examples/reports/`, `examples/bundles/`, `.github/workflows/pvt.yml`, `README.md`, `docs/RAHNAMA_FA.md` |
| ۶ مستندات پیمانه‌ای و اجرای مستقل | ماژول‌های کوچک + تست؛ راهنمای مستقل | `src/pvt/*`, docs | make_test.txt; README |

## جمع‌بندی
همهٔ بندهای ۱ تا ۶ پوشش داده شده‌اند و با شاهدِ اجراشده تأیید می‌شوند (جزئیات در
`docs/FINAL_AUDIT.md`). دو موردِ بالا (فایل CI و نمونهٔ بسته) که عملاً از مخزن جا مانده بودند،
شناسایی و اضافه شدند.
