# Runbook: อัปเดต catalog มาตรฐาน ISO บน server

ใช้เมื่อหน้า **Individual Test** (`/individual-test`) ขึ้นชุดทดสอบ (TS01–TS08) แต่ **ไม่มีมาตรฐานให้เลือก** หรือ ISO/IEC 42001 ยังมีเกณฑ์เดิม 9 ข้อปนอยู่

## ทำไมต้องรัน

โค้ดใหม่ไม่เติมข้อมูลลง DB เอง รายชื่อมาตรฐานของแต่ละชุดอยู่ในตาราง `templates` (คอลัมน์ `applicable_framework_codes_json`) และเกณฑ์อยู่ในตาราง `standard_items` สคริปต์ `update_international_catalog.py` เป็นตัวเติมข้อมูลนี้

สคริปต์ทำอะไร:
- เพิ่มมาตรฐานและเกณฑ์ที่ยังไม่มี (รวมเกณฑ์ ISO/IEC 42001 ใหม่ 20 ข้อ) และผูกมาตรฐานเข้ากับ TS01–TS08
- ผูก **กฎหมาย แนวปฏิบัติ framework และหลักการ** (ที่ไม่ใช่ ISO) เข้ากับ TS01–TS08 ตามที่ `seed_data.py` กำหนด เพื่อให้หน้า Individual Test แสดงครบ 3 หมวด: Standard (ISO), กฎหมาย (Law), Guideline ส่วนการผูก ISO ยังเป็นไปตามแค็ตตาล็อกวิจัยเท่านั้น และการผูกนี้ทำให้หน้าประเมินหลัก (Dashboard) เห็นกฎหมาย/Guideline เหล่านี้ในแต่ละชุดด้วย
- **ปิดการใช้งาน** (`is_enabled = false`) เกณฑ์เดิม 9 ข้อของ ISO 42001 (4.1, 5.1, 5.2, 6.1, 7.1, 8.1, 8.2, 9.1, 10.1) เพื่อไม่ให้นับซ้ำ แถวยังอยู่ใน DB ประเมินเก่ายังอ้างถึงได้
- ไม่แตะผู้ใช้ ประวัติการประเมิน หรือโครงสร้างตาราง
- รันซ้ำได้ ผลเหมือนเดิม (idempotent)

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

## ขั้นตอน

### 1. สำรองข้อมูล

DB ของ server ตาม `.env` เป็น SQLite ที่ `/app/demo/pilot_demo.db` ในคอนเทนเนอร์ (ไม่ได้อยู่ใน volume) คัดลอกออกมาไว้ที่เครื่อง server:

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
Applied: {"new_standards": 0, "new_items": 20, "new_suites": 0}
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
with app.app_context():
    for t in Template.query.order_by(Template.display_order):
        print(t.name, '| standards:', len(json.loads(t.applicable_framework_codes_json or '[]')))
    s = Standard.query.filter_by(code='ISO42001').one()
    print('ISO42001 enabled criteria:', StandardItem.query.filter_by(standard_id=s.id, is_enabled=True).count())
PY
```

ผลที่ควรเห็นหลังใช้จริง:

```text
AI Foundation & Architecture | standards: 11
AI Governance & Management | standards: 11
AI Ethics, Transparency & Trustworthiness | standards: 18
AI Risk, Security & Privacy | standards: 15
AI Data Quality & Governance | standards: 19
AI Evaluation & Quality Assurance | standards: 12
AI Life Cycle Assurance | standards: 8
AI Application & Use-Case Assurance | standards: 15
ISO42001 enabled criteria: 20
```

- ทุกชุดต้องมี `standards` มากกว่า 0 (ก่อนอัปเดต ชุดบน server เคยเป็น 0 ทั้งหมด)
- ชุดทดสอบที่ผูกแล้วต้องมีทั้ง ISO และกฎหมาย/Guideline ตัวเลข `standards` รวมทั้งสามหมวด
- `ISO42001 enabled criteria` ต้องเป็น **20** ถ้ายังเป็น 29 แปลว่าเกณฑ์เดิม 9 ข้อยังเปิดอยู่ รัน `--apply` อีกครั้ง
- ตัวเลขด้านบนมาจาก DB ทดสอบในเครื่อง (ISO + กฎหมาย + Guideline รวมกัน) ของ server อาจต่างได้ถ้ามีมาตรฐานที่เพิ่มเอง

จากนั้นเปิด `https://governance.testbedstudio.ai/individual-test` (login ด้วยบัญชีผู้ใช้ ไม่ใช่ committee) แล้วรีเฟรช ไม่ต้องรีสตาร์ตเว็บ เพราะแอปอ่าน DB สด

สิ่งที่ควรเห็น:
- ทั้ง 8 ชุด (TS01–TS08) มีมาตรฐานเป็นช่องให้กด
- เปิด `/individual-test/ISO42001` แล้วเห็น "20 เกณฑ์ตรวจ" และข้อความว่าเกณฑ์ขึ้นต้น `EIGDA-` เป็นการสรุปของ EI-DA ไม่ใช่ข้อกำหนดทางการ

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
