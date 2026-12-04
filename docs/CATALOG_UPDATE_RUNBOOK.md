# Runbook: อัปเดต catalog และจัดหมวดชุดทดสอบ (Test Suite) บน server

ใช้เมื่อหน้า **Individual Test** (`/individual-test`) มีอาการใดอาการหนึ่ง:
- ชุดทดสอบ (TS01–TS08) **ไม่มีมาตรฐานให้เลือก**
- แท็บ **กฎหมาย (Law)** หรือ **Guideline** ว่าง
- ISO/IEC 42001 ยังมีเกณฑ์เดิม 9 ข้อปนอยู่

## สรุป: สิ่งที่ต้องรันบน Docker (หมวด Standard / กฎหมาย / Guideline)

รันบนเครื่อง server ในโฟลเดอร์ที่มี `docker-compose.yml` (อธิบายแต่ละข้อในหัวข้อถัดไป) ถ้าบริการเว็บไม่ได้ชื่อ `web` ให้เปลี่ยนชื่อ

```bash
# 0) ถ้าต้อง deploy โค้ดใหม่ก่อน: สำรอง DB ออกมานอกคอนเทนเนอร์ "ก่อน" (ดูคำเตือนในหัวข้อ "ก่อนเริ่ม")
docker compose cp web:/app/demo/pilot_demo.db ./pilot_demo.before-catalog.db

# 1) (หลัง deploy โค้ดใหม่แล้ว) ใช้การอัปเดต: เพิ่มเกณฑ์ ผูกชุดทดสอบ จัดหมวด ปิดเกณฑ์ ISO 42001 เดิม
docker compose exec web python update_international_catalog.py --apply

# 2) ตรวจผล: จำนวน ISO / กฎหมาย / Guideline ต่อชุด และเกณฑ์ ISO 42001 (ต้องได้ 20) ดูคำสั่งเต็มในขั้นตอนที่ 4
```

แล้วเปิด `https://governance.testbedstudio.ai/individual-test` รีเฟรช ต้องเห็น 3 แท็บ (Standard (ISO), กฎหมาย (Law), Guideline) แต่ละแท็บแสดงมาตรฐานจัดตามชุด TS ไม่ต้องรีสตาร์ตเว็บ

## ทำไมต้องรัน

โค้ดใหม่ไม่เติมข้อมูลลง DB เอง รายชื่อมาตรฐานของแต่ละชุดอยู่ในตาราง `templates` (คอลัมน์ `applicable_framework_codes_json`) และเกณฑ์อยู่ในตาราง `standard_items` สคริปต์ `update_international_catalog.py` เป็นตัวเติมข้อมูลนี้

สคริปต์ทำอะไร:
- เพิ่มมาตรฐานและเกณฑ์ที่ยังไม่มี (รวมเกณฑ์ ISO/IEC 42001 ใหม่ 20 ข้อ) และผูกมาตรฐานเข้ากับ TS01–TS08
- ผูก **กฎหมาย แนวปฏิบัติ framework และหลักการ** (ที่ไม่ใช่ ISO) เข้ากับ TS01–TS08 ตามที่ `seed_data.py` กำหนด เพื่อให้หน้า Individual Test แสดงครบ 3 หมวด: Standard (ISO), กฎหมาย (Law), Guideline ส่วนการผูก ISO ยังเป็นไปตามแค็ตตาล็อกวิจัยเท่านั้น และการผูกนี้ทำให้หน้าประเมินหลัก (Dashboard) เห็นกฎหมาย/Guideline เหล่านี้ในแต่ละชุดด้วย
- **ปิดการใช้งาน** (`is_enabled = false`) เกณฑ์เดิม 9 ข้อของ ISO 42001 (4.1, 5.1, 5.2, 6.1, 7.1, 8.1, 8.2, 9.1, 10.1) เพื่อไม่ให้นับซ้ำ แถวยังอยู่ใน DB ประเมินเก่ายังอ้างถึงได้
- ไม่แตะผู้ใช้ ประวัติการประเมิน หรือโครงสร้างตาราง
- รันซ้ำได้ ผลเหมือนเดิม (idempotent)
- การผูกกฎหมาย/Guideline ทำเฉพาะชุดที่ **ยังไม่มีกฎหมาย/Guideline อยู่เลย** ชุดที่ admin เคยปรับรายการเองในหน้า Test Suites จะไม่ถูกเติมกลับ (ถ้า admin เอากฎหมาย/Guideline ออกจนหมดทั้งชุด การรันครั้งถัดไปจะเติมตาม seed อีกครั้งหนึ่ง)

## ก่อนเริ่ม

รันทุกคำสั่งด้านล่าง **บนเครื่อง server ของ governance.testbedstudio.ai** ในโฟลเดอร์โปรเจกต์ที่มี `docker-compose.yml` ไม่ใช่เครื่องของคุณ

ตรวจว่าเว็บรันเป็นบริการอะไร:

```bash
docker compose ps
```

- ถ้าเห็นบริการ `web` ที่ทำงานอยู่ ใช้คำสั่งในเอกสารนี้ได้ตามเดิม
- ถ้าชื่ออื่น ให้เปลี่ยนคำว่า `web` ในทุกคำสั่งเป็นชื่อนั้น
- ถ้า `docker compose ps` ไม่ขึ้นอะไร ลอง `docker ps` เพื่อหาชื่อคอนเทนเนอร์ แล้วใช้ `docker exec <ชื่อ>` แทน `docker compose exec web`

ต้องรัน **ในคอนเทนเนอร์ของเว็บ** เพื่อให้ใช้โค้ดและ DB ตัวเดียวกับที่ผู้ใช้เปิดอยู่

ตรวจว่า deploy โค้ดล่าสุดแล้ว (ต้องมีไฟล์สคริปต์):

```bash
docker compose exec web ls update_international_catalog.py data/international_standards_v14_3.json
```

ถ้าไม่พบไฟล์ แปลว่ายังไม่ได้ deploy โค้ดล่าสุด ให้ deploy ก่อน

> ⚠️ **ก่อน deploy/rebuild คอนเทนเนอร์ ให้สำรอง DB ออกมาก่อนเสมอ** ตาม `.env` ของ server DB เป็น SQLite ที่ `/app/demo/pilot_demo.db` ถ้าโฟลเดอร์นี้ไม่ได้อยู่ใน volume ข้อมูลอยู่ในชั้นของคอนเทนเนอร์ และคำสั่งอย่าง `docker compose up -d --build` ที่สร้างคอนเทนเนอร์ใหม่ **จะทำให้ข้อมูลหาย**
>
> ตรวจว่ามี volume หรือไม่: `docker compose config | grep -nE 'target: /app/demo$'` (ไม่ขึ้นอะไร = ไม่มี volume, ขึ้นบรรทัด `target: /app/demo` = มี volume)
>
> อย่าใช้ `grep "/app/demo"` เฉยๆ เพราะจะเจอบรรทัด `DATABASE_URL: sqlite:////app/demo/...` จาก `.env` ทั้งที่ไม่มี volume แล้วเข้าใจผิดว่าข้อมูลปลอดภัย
>
> สำรอง: `docker compose cp web:/app/demo/pilot_demo.db ./pilot_demo.before-catalog.db`
>
> ถ้า deploy แล้วข้อมูลหาย: คัดลอกไฟล์สำรองกลับ (`docker compose cp ./pilot_demo.before-catalog.db web:/app/demo/pilot_demo.db`) แล้ว `docker compose restart web`

## ขั้นตอน

### 1. สำรองข้อมูล

DB ของ server ตาม `.env` เป็น SQLite ที่ `/app/demo/pilot_demo.db` ในคอนเทนเนอร์ (ไม่ได้อยู่ใน volume) คัดลอกออกมาไว้ที่เครื่อง server:

> ควรสำรองตอนที่ไม่มีใครใช้งานอยู่ เพราะการคัดลอกไฟล์ SQLite ขณะมีคนบันทึกข้อมูล อาจได้ไฟล์ที่ไม่สมบูรณ์ (โค้ดไม่ได้ตั้งโหมด WAL ไฟล์เดียวคือฐานข้อมูลทั้งหมด) ถ้าต้องการให้แน่ใจ ให้ `docker compose stop web` ก่อนคัดลอก แล้ว `docker compose start web` หลังเสร็จ (คัดลอกจากคอนเทนเนอร์ที่หยุดอยู่ได้ด้วย `docker compose cp`)

```bash
docker compose cp web:/app/demo/pilot_demo.db ./pilot_demo.before-catalog.db
```

ตรวจว่าไฟล์ได้มา:

```bash
ls -la ./pilot_demo.before-catalog.db
```

> ถ้า `DATABASE_URL` ใน `.env` ของ server ชี้ไป MySQL แทน ให้สำรองด้วย:
>
> ```bash
> docker compose exec db sh -c 'mysqldump -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"' > eigda.before-catalog.sql
> ```

### 2. ดูตัวอย่าง (ไม่แก้ข้อมูล)

```bash
docker compose exec web python update_international_catalog.py
```

ผลที่ควรเห็น (ตัวเลขอาจต่าง):

```text
Catalog: 54 references; 228 researched readiness items
Planned additions: 0 references; 20 items
Suite mappings: 8; users and assessment history: unchanged
Preview only. Use --apply to import.
```

ตัวอย่างนี้นับเฉพาะ **มาตรฐานและเกณฑ์ที่ยังไม่มีใน DB** เท่านั้น บรรทัด `Suite mappings: 8` เป็นข้อความตายตัว ไม่ได้ตรวจ DB และตัวอย่างไม่บอกว่าผูกชุดทดสอบหรือปิดเกณฑ์เดิมแล้วหรือยัง ดังนั้น **ตัวเลข 0 ไม่ได้แปลว่าเสร็จแล้ว** ใช้ตัวอย่างเพื่อยืนยันว่าสคริปต์ต่อกับ DB ของเว็บได้เท่านั้น แล้วไปขั้นตอนที่ 3 เสมอ (ปลอดภัย รันซ้ำได้)

### 3. ใช้จริง

```bash
docker compose exec web python update_international_catalog.py --apply
```

ผลที่ควรเห็น:

```text
Applied: {"new_standards": 0, "new_items": 20, "new_suites": 0}   (ตัวเลขอาจต่างตามสถานะ DB; ถ้าเคยรันแล้วจะเป็น 0 ทั้งหมด แต่การผูกชุดยังถูกทำให้ครบ)
Catalog backup: /app/reports/catalog_before_v14_3_<เวลา>.json
```

สคริปต์เขียนไฟล์สำรองแค็ตตาล็อกไว้ที่ `/app/reports` (อยู่ใน volume `eigda_reports`) ด้วย

### 4. ตรวจผล

รันคำสั่งนี้ในคอนเทนเนอร์ (อ่านอย่างเดียว ไม่แก้ข้อมูล):

```bash
docker compose exec -T web python - <<'PY'
import json
from app import app
from models import Template, Standard, StandardItem
from services.standards_catalog import reference_kind
with app.app_context():
    kind = {s.code: reference_kind(s.source_type) for s in Standard.query.filter_by(is_enabled=True)}
    print('suite | ISO | law | guideline')
    for t in Template.query.order_by(Template.display_order, Template.id):
        codes = json.loads(t.applicable_framework_codes_json or '[]')
        n = {k: sum(1 for c in codes if kind.get(c) == k) for k in ('standard', 'law', 'guideline')}
        print(t.name, '|', n['standard'], '|', n['law'], '|', n['guideline'])
    s = Standard.query.filter_by(code='ISO42001').one()
    print('ISO42001 enabled criteria:', StandardItem.query.filter_by(standard_id=s.id, is_enabled=True).count())
PY
```

ผลที่ควรเห็นหลังใช้จริง (ตัวเลขของ DB ทดสอบในเครื่อง ของ server อาจต่างได้ถ้ามีมาตรฐานที่เพิ่มเอง):

```text
suite | ISO | law | guideline
AI Foundation & Architecture | 7 | 0 | 4
AI Governance & Management | 5 | 1 | 5
AI Ethics, Transparency & Trustworthiness | 11 | 2 | 5
AI Risk, Security & Privacy | 7 | 4 | 4
AI Data Quality & Governance | 12 | 4 | 3
AI Evaluation & Quality Assurance | 8 | 1 | 3
AI Life Cycle Assurance | 2 | 1 | 5
AI Application & Use-Case Assurance | 2 | 7 | 6
ISO42001 enabled criteria: 20
```

วิธีอ่านผล:
- คอลัมน์ **ISO** = มาตรฐาน ISO (รวมฉบับร่าง) ต่อชุด คอลัมน์ **law** = กฎหมายไทยและ EU AI Act คอลัมน์ **guideline** = แนวปฏิบัติ, framework, หลักการ และมาตรฐานไทย (เช่น ETDA, NIST, OECD, DGA)
- ทุกชุดต้องมี ISO มากกว่า 0 (ก่อนอัปเดต ชุดบน server เคยเป็น 0 ทั้งหมด)
- ถ้า `law` และ `guideline` เป็น 0 ทุกชุด แปลว่ายังไม่ได้ผูกชุดตาม seed รัน `--apply` อีกครั้ง (ตัวอย่างโดยไม่มี `--apply` ไม่แสดงเรื่องนี้)
- ชุด TS01 (AI Foundation & Architecture) ไม่มีกฎหมายเป็นเรื่องปกติ (`law` = 0)
- `ISO42001 enabled criteria` ต้องเป็น **20** ถ้ายังเป็น 29 แปลว่าเกณฑ์เดิม 9 ข้อยังเปิดอยู่ รัน `--apply` อีกครั้ง

จากนั้นเปิด `https://governance.testbedstudio.ai/individual-test` (login ด้วยบัญชีผู้ใช้ ไม่ใช่ committee) แล้วรีเฟรช ไม่ต้องรีสตาร์ตเว็บ เพราะแอปอ่าน DB สด

สิ่งที่ควรเห็น:
- แท็บ 3 หมวดพร้อมจำนวน: **Standard (ISO)**, **กฎหมาย (Law)**, **Guideline** (DB ทดสอบในเครื่อง: 54 / 8 / 7)
- แท็บ Standard ทั้ง 8 ชุด (TS01–TS08) มีมาตรฐานเป็นช่องให้กด ส่วนแท็บกฎหมายซ่อนชุดที่ไม่มีกฎหมาย (เช่น TS01)
- ป้ายชุดเป็นรหัสจริง (TS01–TS08) ตรงกับชื่อชุด
- เปิด `/individual-test/ISO42001` แล้วเห็น "20 เกณฑ์ตรวจ" และข้อความว่าเกณฑ์ขึ้นต้น `EIGDA-` เป็นการสรุปของ EI-DA ไม่ใช่ข้อกำหนดทางการ
- เปิดกฎหมาย (เช่น PDPA) จากชุดใดชุดหนึ่ง แล้วเห็นชื่อชุดนั้นใน breadcrumb

> ผลข้างเคียง: การผูกกฎหมาย/Guideline เข้าชุด ทำให้หน้าประเมินหลัก (Dashboard) เห็นรายการเหล่านี้ในแต่ละชุดด้วย

## ย้อนกลับ (ถ้าผลผิดปกติ)

ใช้ไฟล์สำรองจากขั้นตอนที่ 1 คืนค่า (SQLite) หยุดเว็บชั่วคราวก่อน เพื่อไม่ให้เขียน DB ระหว่างคืน:

```bash
docker compose stop web
docker compose cp ./pilot_demo.before-catalog.db web:/app/demo/pilot_demo.db
docker compose start web
```

> ข้อควรระวัง: การคืนจะย้อน **ข้อมูลทั้งหมด** ไปเท่าเวลาที่สำรอง รวมถึงงานตรวจที่ผู้ใช้ทำหลังจากนั้น ควรทำเมื่อจำเป็นจริงๆ และแจ้งผู้ใช้ก่อน

## ถ้ายังไม่ขึ้น

| อาการ | ทำอะไร |
|---|---|
| แท็บ กฎหมาย (Law) หรือ Guideline ว่าง | ยังไม่ได้รัน `--apply` ด้วยโค้ดเวอร์ชันที่มีการจัดหมวด (PR "Group Individual Test into Standard (ISO), Law and Guideline") deploy โค้ดนั้นก่อน แล้วรัน `--apply` ใหม่ |
| ไม่มีชุดทดสอบเลยในหน้า | ชุดทดสอบ (Test Suites) ถูกปิดหรือยังไม่มีใน DB ส่งผลคำสั่งตัวอย่างและภาพหน้านั้นมาดู |
| หน้า `/individual-test` เปิดไม่ได้ / 404 | ยังไม่ได้ deploy โค้ดล่าสุด (ฟีเจอร์ Individual Test) |
| 403 Access denied | บัญชีต้องเป็น `user` หรือ `admin` (committee ไม่เห็นหน้านี้) |
| คำสั่งตรวจผลขึ้น error `ImportError` หรือ import `app` ไม่ได้ | รันในคอนเทนเนอร์ผิดตัว หรือโค้ดบน server เก่ากว่านี้ ตรวจด้วย `docker compose ps` และ deploy ใหม่ |
| ตัวอย่างขึ้น error เรื่อง DB | `DATABASE_URL` ใน `.env` ของ server ผิดหรือ DB ไม่พร้อม แก้ก่อนค่อยรันซ้ำ |
| ตรวจเอกสารแล้วขึ้น "No relevant assessment items were found" | ไม่เกี่ยวกับ catalog เอกสารไม่มีคำสำคัญตรงกับเกณฑ์ของมาตรฐานนั้น (เอกสารภาษาไทยเจอบ่อย) |

## ข้อควรระวัง

- สคริปต์ไม่ต้องใช้ API key และไม่เรียกโมเดลภายนอก
- อย่าเปิดสำเนา DB สำรองให้ผู้อื่น ไฟล์มีข้อมูลผู้ใช้และประวัติการประเมิน
- ลบไฟล์สำรองบนเครื่อง server เมื่อตรวจผลเรียบร้อยแล้ว หรือเก็บไว้ในที่ที่จำกัดสิทธิ์
