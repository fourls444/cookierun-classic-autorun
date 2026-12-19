# cookierun-classic-autorun

[English](#english) · [ภาษาไทย](#ภาษาไทย) · [คู่มือติดตั้งพร้อมภาพ](docs/SETUP-TH.md)

## English

Run CookieRun Classic in LDPlayer on Windows, send hearts, open gifts and track Coins, EXP and Mystery Boxes.

### Quick start

1. Install [Python 3.13](https://www.python.org/downloads/windows/) with Tcl/Tk and the `py` launcher.
2. Extract [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools). Add `platform-tools` to Windows PATH and check `adb version` in a new terminal.
3. In LDPlayer, set **1280 × 720**, enable **ADB debugging → Local connection** and restart. If your port differs from `5555`, edit `DEVICE_PORT` in `config.py`.
4. Double-click **cookierun-classic-autorun.cmd**. First launch installs dependencies. If it fails, try [manual setup](#manual-setup).
5. Open CookieRun Classic to the main menu and choose one action below.

| Button | What happens |
| --- | --- |
| **Start** | Saves your settings and starts Auto Run. Set **Round Limit** to `0` for unlimited rounds. |
| **Send Hearts** | Starts immediately from the current position in Friends. Scroll to the top first to cover the full list. |
| **Open Gifts** | Opens earned gifts until none remain. |

You can minimize the app. **Status** shows progress. **Stop** ends the current task. Press **?** for help.

**Fast Start**, **Cookie Relay** and **Random Boost** can spend in-game coins. Choose **Off** to skip Random Boost. Auto Run waits 10–15 seconds between rounds and checks **Mailbox → Lives** about once an hour.

### Recovery and results

- **Auto Run only** retries ADB up to 3 times, then restarts the game if connected. If still offline, it can restart the identified LDPlayer instance twice between completed rounds. **This closes all apps in that instance.** An interrupted round may be lost.
- **Round Result** shows the latest round. **Summary** counts completed rounds only. **History** shows averages and box distribution. **Rounds** shows individual results. **N/A** means the value could not be read.
- **Open Logs** shows detailed messages and saved screenshots. In **Storage**, select a retention period and confirm **Delete** to remove older error screenshots.

## ภาษาไทย

โปรแกรมสำหรับเล่น CookieRun Classic อัตโนมัติบน LDPlayer ใน Windows ส่งหัวใจ เปิดของขวัญ และสรุปเหรียญ EXP กับ Mystery Box

### เริ่มใช้งาน

1. ติดตั้ง [Python 3.13](https://www.python.org/downloads/windows/) พร้อม Tcl/Tk และ `py`
2. แตกไฟล์ [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) เพิ่มโฟลเดอร์ `platform-tools` ใน Windows PATH แล้วเปิด PowerShell ใหม่เพื่อตรวจด้วย `adb version`
3. ตั้ง LDPlayer เป็น **1280 × 720** เปิด **ADB debugging → Local connection** แล้วรีสตาร์ต หากใช้พอร์ตอื่นนอกจาก `5555` ให้แก้ `DEVICE_PORT` ใน `config.py`
4. ดับเบิลคลิก **cookierun-classic-autorun.cmd** ครั้งแรกให้รอติดตั้งไลบรารี หากไม่สำเร็จ ดู[วิธีติดตั้งเอง](#manual-setup)
5. เปิดเกมให้ถึงเมนูหลัก แล้วเลือกงานจากตาราง

| ปุ่ม | การทำงาน |
| --- | --- |
| **Start** | บันทึกการตั้งค่าแล้วเริ่มวิ่งอัตโนมัติ ตั้ง **Round Limit** เป็น `0` เพื่อวิ่งไม่จำกัดรอบ |
| **Send Hearts** | ส่งทันทีจากตำแหน่งปัจจุบันในรายชื่อเพื่อน หากต้องการส่งครบให้เลื่อนขึ้นบนสุดก่อนกด |
| **Open Gifts** | เปิดของขวัญที่สะสมไว้จนหมด |

ย่อหน้าต่างได้ระหว่างทำงาน ดูความคืบหน้าที่ **Status** กด **Stop** เพื่อหยุดทุกโหมด หรือ **?** เพื่อดูวิธีใช้

**Fast Start**, **Cookie Relay** และ **Random Boost** อาจใช้เหรียญในเกม เลือก **Off** หากไม่ต้องการซื้อ Random Boost โปรแกรมจะรอเพิ่ม 10–15 วินาทีระหว่างรอบ และตรวจ **Mailbox → Lives** ประมาณชั่วโมงละครั้ง

### การกู้คืนและสถิติ

- **เฉพาะ Auto Run** เมื่อเกมค้างหรือ ADB หลุด โปรแกรมจะลองเชื่อมต่อสูงสุด 3 ครั้ง ถ้าเชื่อมได้จะเปิดเกมใหม่ หากยังออฟไลน์จะรีสตาร์ต LDPlayer เฉพาะตัวที่ระบุได้สูงสุด 2 ครั้ง และเริ่มนับใหม่เมื่อจบรอบ **ทุกแอปในตัวนั้นจะปิด** และรอบที่ค้างอาจสูญหาย
- **Round Result** แสดงผลล่าสุด **Summary** รวมเฉพาะรอบที่จบแล้ว **History** แสดงค่าเฉลี่ยและสัดส่วนกล่อง **Rounds** แสดงผลรายรอบ ส่วน **N/A** หมายถึงอ่านค่าไม่ได้
- **Open Logs** ใช้ดูข้อความย้อนหลังและเปิดภาพที่บันทึกไว้ หากต้องการลบภาพข้อผิดพลาดเก่า ให้เลือกอายุไฟล์ใน **Storage** แล้วกด **Delete** และยืนยัน

## Manual setup

If setup fails, run these commands in the project folder. Then reopen **cookierun-classic-autorun.cmd**.

หากติดตั้งไม่สำเร็จ ให้เปิด PowerShell ในโฟลเดอร์โปรเจกต์ รันคำสั่งด้านล่าง แล้วเปิด **cookierun-classic-autorun.cmd** อีกครั้ง

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
adb version
```

**Keep these files when moving to another PC / ไฟล์ที่ควรเก็บเมื่อย้ายเครื่อง**

- `last_settings.json` — Settings / การตั้งค่า
- `stats/` — History, logs and screenshots / ประวัติ บันทึกการทำงาน และภาพหน้าจอ

**Credits / พัฒนาต่อจาก** [max180643/cookierun-classic-bot](https://github.com/max180643/cookierun-classic-bot)
