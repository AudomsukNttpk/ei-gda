# QA Report: ไล่กดปุ่มทุก Role (EI-DA)

วันที่ทดสอบ: 2026-12-17 · Branch `DEV` (มีงานที่ยังไม่ commit ปนอยู่) · ผู้ทดสอบ: Claude

## วิธีทดสอบ

ทดสอบกับ **สำเนา** ของ `demo/pilot_demo.db` + `demo/uploads` (แอพ QA แยกที่ port 5070, ปิด Gemini/Local model) ฐานข้อมูลสาธิตจริงไม่ถูกแตะ

| ขั้น | ทำอะไร | ผล |
|---|---|---|
| 1. Crawl ลิงก์ | Login ทีละ Role แล้วเปิดทุกลิงก์ที่ไล่ถึง (GET) หา 4xx/5xx และลิงก์ที่ไปหน้าที่เข้าไม่ได้ | admin 309 หน้า, buu.staff 280, buu.coordinator 280, ops.staff 241, ops.coordinator 204, mhesi.executive 199, criteria.approver 185, rpu.coordinator 184, committee1 117, committee2 76 |
| 2. กด submit ทุกฟอร์ม | ส่งทุกฟอร์ม/ทุกปุ่ม POST ที่เจอ ด้วยค่าจำลอง (ฐานข้อมูลสำเนาใหม่ต่อ Role) แล้วดู status และข้อความแจ้งเตือน | 125 (admin), 20 (ops.staff), 17 (buu.\*), 12 (ops.coord), 7 (criteria, rpu), 5 (executive, committee1), 4 (committee2) |
| 3. กดปุ่ม JavaScript ในเบราว์เซอร์ | ทุก Role เปิดหน้าหลักๆ แล้วกดปุ่ม `type=button`, แท็บ, toggle, modal ทุกปุ่ม ดู JS error | 1 error จริง (ข้อ 6 ด้านล่าง แก้แล้ว) |
| 4. ทดลองกดจริง | Login รหัสผิด, ปุ่ม Run Assessment, หน้า 404/500 | ดูข้อ "อื่นๆ" |

Role ที่ใช้: `admin`, `buu.staff`, `buu.coordinator`, `ops.coordinator`, `ops.staff`, `mhesi.executive`, `criteria.approver`, `rpu.coordinator`, `committee1`, `committee2`

---

## บั๊กที่พบ

### 1. [สูง] **[แก้แล้ว 2026-12-17] ** ปุ่ม PDF รายงานพังทุก Role (HTTP 500)
- **อาการ:** `/assessments/<id>/report.pdf` ตอบ 500 ทุกงาน ทุก Role ที่เปิดได้ (ลิงก์ "PDF" ในหน้า `/reports` และหน้ารายงาน)
- **สาเหตุ:** `services/assessment_pdf.py:122` มี backslash ใน f-string (`'<span class=\"bad\">…'`) ซึ่ง Python 3.11 ไม่ยอม (SyntaxError ตอน import) และ `Dockerfile` ใช้ `python:3.11-slim` จึงพังบน production Docker ด้วย
- **เทสที่พังอยู่แล้วเพราะเรื่องนี้:** `test_administrative_court…test_pdf_report_export`, `test_mhesi_pilot…test_other_university_is_blocked_on_every_path`
- **แก้:** ย้ายสตริงออกนอก f-string เช่น `hits = (…join…) or '<span class="bad">ยังขาด</span>'` แล้ว `f"<p>· {_wrap(req['title'])}: {hits}</p>"` (Opus ตรวจทั้ง repo แล้ว ไฟล์อื่นไม่มีปัญหาเดียวกัน)

### 2. [กลาง] **[แก้แล้ว 2026-12-17] ** สร้าง Test Suite ชื่อซ้ำแล้ว 500
- **อาการ:** Admin กดสร้าง Test Suite (ฟอร์มใน `/admin/templates`) ด้วยชื่อที่มีอยู่แล้ว หรือกด "Extract จาก PDF" โดยไม่กรอกชื่อเป็นครั้งที่สอง (ชื่อเริ่มต้น `Extracted Test Suite` ซ้ำทุกครั้ง) ได้ 500
- **ยืนยันซ้ำแล้ว:** สร้างชื่อ `DupSuite` สองครั้ง ครั้งแรก 302 ครั้งที่สอง 500 (`UNIQUE constraint failed: templates.name`)
- **สาเหตุ:** `Template.name` เป็น unique (`models.py:36`) แต่ `app.py:~965` (create) และ `app.py:~1021` (extract) ไม่เช็กก่อน insert
- **แก้:** เช็ก `Template.query.filter_by(name=name).first()` ก่อน แล้ว flash เตือน ใน extract ให้เช็กก่อน `save_uploaded_file` ด้วย ไม่งั้นไฟล์อัปโหลดค้างบนดิสก์

### 3. [กลาง] **[แก้แล้ว 2026-12-17] ** กระดิ่งแจ้งเตือน "รอผู้ตรวจ" พาไปหน้า 403 (Admin, ผู้ประสาน สป.อว., ผู้บริหาร)
- **อาการ:** รายการใน dropdown กระดิ่งมุมบนของ **ทุกหน้า** (หัวข้อ "รอผู้ตรวจ") ลิงก์ไป `/assessments/<id>/results` ซึ่ง Role ที่มีสิทธิ์แค่ดูสถานะ (`admin`, `ops.coordinator`, `mhesi.executive`) ได้ 403
- **สาเหตุ:** `templates/base.html:108` ใช้ `url_for('gov.results', …)`
- **แก้:** ใช้ `gov.assessment_resume` แทน (route นี้ส่ง Role แบบดูสถานะอย่างเดียวไปหน้า workflow อยู่แล้ว ผ่าน `status_only_redirect`) หรือ `pilot.workflow`
- **หมายเหตุ:** Opus เข้าใจว่าลิงก์มาจากตารางในหน้า overview (ซึ่งลิงก์ถูกแล้ว) ผมตามหาที่มาจริงจนเจอที่ `base.html:108`

### 4. [กลาง, ต้องตัดสินใจ] **[แก้แล้ว 2026-12-17 ตามที่ตัดสินใจ] ** หน้า `/reports` แสดงแถวที่เปิดไม่ได้ และอาจเปิดเผยข้อมูลสรุป
- **อาการ:** Admin / `ops.coordinator` / `mhesi.executive` เห็นแถวงานในหน้ารายงาน พร้อมสรุป (ความเสี่ยง, evidence %, maturity, จำนวน critical) แต่ทั้งชื่อ, "เปิดรายงาน" และ "PDF" ให้ 403 (ลิงก์ละ 3 ปุ่มต่อแถว)
- **สาเหตุ:** `governance_routes.py:1109` ใช้ `assessments_query()` (สิทธิ์ดูสถานะ) แต่ลิงก์ในแถวต้องใช้สิทธิ์ `VIEW` (`templates/gov/reports.html:12`) หน้า workflow ซ่อนข้อมูลสรุปชุดเดียวกันนี้จาก Role เหล่านี้ (`pilot_routes.py:354`) หน้านี้จึงแสดงเกินสิทธิ์
- **แก้ที่เสนอ (Opus):** `assessments_query(ap.VIEW)` เหมือน `domain_dashboard` (`:1170`) ผลคือ Admin/ผู้บริหารจะไม่เห็นแถวพวกนี้ในหน้ารายงานอีก **ต้องให้คุณยืนยันว่าต้องการแบบนี้** (อีกทางคือชี้ลิงก์ไป workflow แต่ข้อมูลสรุปยังรั่วอยู่)
- **เรื่องที่เกี่ยวกัน:** `overview_stats` (`governance_routes.py:111`) นับ critical จากงานที่ Role นี้ดูได้แค่สถานะ เป็นคำถามนโยบายเดียวกัน

### 5. [ต่ำ-กลาง, ต้องตัดสินใจ] **[แก้แล้ว 2026-12-17 ตามที่ตัดสินใจ] ** กรรมการเห็นปุ่ม Test Suite Tree แล้วได้ 403
- **อาการ:** `committee1/2` เปิด `/regulations` เห็นปุ่มไป `/test-suites/tree` กดแล้ว 403
- **สาเหตุ:** route (`app.py:464`) และเมนูข้าง (`base.html:66`) อนุญาตเฉพาะ `user` กับ `admin` แต่ `templates/gov/regulations.html:10` แสดงปุ่มให้ทุกคน (ส่วน Explorer เปิดให้กรรมการ)
- **แก้:** ซ่อนปุ่มถ้า role ไม่ใช่ `user`/`admin` หรือถ้าตั้งใจให้กรรมการดูได้ ให้เอาเงื่อนไขใน route ออก

### 6. [แก้แล้ว, ยังไม่ commit] รายการข้อประเมินหน้า `/check/<id>` ไม่ขึ้น (JS error)
- **อาการ:** `ReferenceError: evidence is not defined` ทำให้รายการข้อทั้งหน้าไม่แสดงหลังผมเอาหลักฐานออกจากหน้ารายงาน (เป็นบั๊กที่เกิดจากงานของผมเองเมื่อวานนี้ ไม่ใช่โค้ดเดิม)
- **แก้:** ลบการเรียก `evidence(item)` ที่ค้างใน `static/js/report.js` (การ์ดรายการข้อ) ตรวจในเบราว์เซอร์แล้ว: รายการขึ้นปกติ ปุ่มทั้ง 16 ปุ่มกดได้ไม่มี error
- **เทสกันซ้ำ:** `tests/test_report.py::test_report_script_has_no_leftover_evidence_helper`

**สถานะการแก้ (ยังไม่ commit):** ข้อ 1–5 แก้แล้ว พร้อมเทส (`test_pdf_report_export`, `test_duplicate_suite_name_is_refused_not_a_server_error`, `test_bell_menu_never_links_status_only_roles_to_the_results_page`) เทสทั้งชุด 187 ข้อ เหลือพังข้อเดียวที่ไม่เกี่ยวกัน (`test_existing_database_copy` ขาดไฟล์ `tests/fixtures/legacy_v16_schema.sql`) ข้อ 4 ซ่อนงานที่ดูได้แค่สถานะออกจากหน้า `/reports` (`governance_routes.py` ใช้ `assessments_query(ap.VIEW)`) ข้อ 5 ซ่อนปุ่ม Standards Tree จากกรรมการ (`templates/gov/regulations.html`) มีเทสทั้งคู่ เทสทั้งชุดเหลือพังข้อเดียวเหมือนเดิม

**เพิ่มเติมจากงานก่อนหน้า (แก้แล้ว 2026-12-17):** หน้า comparison แสดงคอมเมนต์ของข้อที่ระบบไม่มีผลประเมินด้วย (แถวแสดง "ไม่มีผลจากระบบ") และไม่แสดงอีเมลกรรมการอีกแล้ว (เหลือแค่ชื่อ) มีเทสใน `test_committee_comments_reach_owner_and_admin_only_when_confirmed`

---

## เรื่องเล็กน้อย (ไม่ใช่บั๊กขัดการใช้งาน)

- หน้า 403 / 404 / 500 เป็นหน้าเริ่มต้นของ Werkzeug (ไม่มีธีม ไม่มีปุ่มกลับ) เช่น `/rounds/2` ของ Admin, URL ที่ไม่มีอยู่, หน้า PDF พัง
- ข้อความ login ผิดเป็นภาษาอังกฤษ ("Invalid credentials.") ทั้งที่ UI เป็นภาษาไทย
- โลโก้บนหน้า login ลิงก์ไป `#` (ไม่ทำอะไร)
- Extract Test Suite บันทึกไฟล์อัปโหลดก่อนตรวจอะไรเลย ถ้าล้มเหลวไฟล์จะค้างบนดิสก์

## ที่ตรวจแล้วและ **ไม่ใช่** บั๊ก

- ปุ่มบันทึกในหน้า Domain Evidence Review ของกรรมการ: ฟอร์มถูก disable และไม่มีปุ่มส่ง (POST โดยตรงได้ 403 ถูกต้อง)
- ปุ่ม "Run / Re-run Assessment" อยู่ในแท็บ Context ที่ซ่อนอยู่ (ต้องเปิดแท็บก่อน) และเมื่อไม่ได้ตั้ง `LOCAL_MODEL_API_URL` จะขึ้นข้อความเตือนตามปกติ (ในแอพ QA ปิดโมเดลไว้ ตั้งใจ)
- ฟอร์ม workflow ที่ตอบ 400 (`revoke` ต้องมีเหตุผลอย่างน้อย 8 ตัวอักษร ฯลฯ): เป็นหน้าแจ้งข้อผิดพลาดจากการตรวจสอบข้อมูล เกิดจากค่าจำลองของสคริปต์ ส่วนฟอร์ม `rounds/<id>/close` (400) ผมไม่ได้ไล่ดูข้อความละเอียด
- ปุ่ม "ล้าง" ใน Knowledge Graph, "ปิด" ในแผงรายละเอียด: ไม่เปลี่ยนหน้าเมื่อไม่มีอะไรให้ล้าง/ปิด เป็นพฤติกรรมปกติ

## ที่ **ยังไม่ได้ทดสอบ**

- Chrome ส่วนตัวของคุณ: Claude in Chrome ยังไม่เชื่อมต่อ (ต้องกดอนุมัติ) จึงใช้เบราว์เซอร์ในแอพแทน
- Login ด้วย ThaiD (ต้องออกไปบริการภายนอก), การประเมินจริงด้วย Gemini/Local model, การเรนเดอร์ PDF (พังตามข้อ 1)
- การอัปโหลดไฟล์ผ่านหน้าต่างเลือกไฟล์ของเบราว์เซอร์ (ทดสอบด้วยการส่งฟอร์มฝั่งเซิร์ฟเวอร์แทน)
- ปุ่ม submit ถูกทดสอบด้วยการส่งฟอร์มฝั่งเซิร์ฟเวอร์ ไม่ได้กดด้วยเมาส์ทีละปุ่ม ส่วนปุ่ม JS (ไม่ใช่ submit) กดจริงในเบราว์เซอร์
- มือถือ/ขนาดหน้าจอแคบ, เบราว์เซอร์อื่น, การใช้งานพร้อมกันหลายคน
- Role ที่สร้างใหม่ผ่านหน้า `/register` (ลงทะเบียนหน่วยงาน)

## สคริปต์ที่ใช้ (ไว้รันซ้ำ)

อยู่ใน scratchpad ของ session (ไม่ได้อยู่ใน repo): `crawl.py` (ไล่ลิงก์), `postfuzz.py <role>` (กดทุกฟอร์ม), `repro.py` (ยืนยันบั๊กซ้ำชื่อ), `reset_qa.sh` (ก๊อปฐานข้อมูลสาธิตใหม่) ที่ `/private/tmp/claude-501/s/597959321227/scratchpad/qa/`
