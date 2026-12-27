# University Campus Network | شبكة الحرم الجامعي

## Design | التصميم
52 devices and 58 links: ISP and edge router, dual core, 5 building distribution switches, 10 access switches and a data center. OSPF area 0, per-building VLANs, ACLs, NAT, SSH, port security.

يتكون التصميم من موجّه لمزود الإنترنت وموجّه حدودي، ومحولين أساسيين للتكرار، ومحول توزيع لكل مبنى من المباني الخمسة، وعشرة محولات وصول، ومركز بيانات. يستخدم التوجيه بروتوكول OSPF في المنطقة 0.

## VLAN plan | خطة الشبكات الافتراضية
| VLAN | Name / الاسم | Subnet / الشبكة الفرعية |
|---|---|---|
| 10 | STAFF | 10.1.10.0/24 |
| 11 | FINANCE | 10.1.11.0/24 |
| 12 | ADM-WIFI | 10.1.12.0/24 |
| 19 | ADM-MGMT | 10.1.19.0/24 |
| 20 | ENG-LAB | 10.2.20.0/24 |
| 21 | ENG-FAC | 10.2.21.0/24 |
| 22 | ENG-WIFI | 10.2.22.0/24 |
| 29 | ENG-MGMT | 10.2.29.0/24 |
| 30 | SCI-LAB | 10.3.30.0/24 |
| 31 | SCI-FAC | 10.3.31.0/24 |
| 32 | SCI-WIFI | 10.3.32.0/24 |
| 39 | SCI-MGMT | 10.3.39.0/24 |
| 40 | LIB-PUBLIC | 10.4.40.0/24 |
| 41 | LIB-STAFF | 10.4.41.0/24 |
| 42 | LIB-WIFI | 10.4.42.0/24 |
| 49 | LIB-MGMT | 10.4.49.0/24 |
| 50 | DORM-A | 10.5.50.0/24 |
| 51 | DORM-B | 10.5.51.0/24 |
| 52 | DORM-WIFI | 10.5.52.0/24 |
| 59 | DORM-MGMT | 10.5.59.0/24 |
| 100 | SERVERS | 10.100.100.0/24 |

## Tests | الاختبارات
1. `ADM-PC1` → `ping 10.100.100.11`: succeeds / ينجح
2. `DORM-PC1` → `ping 10.1.10.10`: blocked by ACL / محجوب بقائمة التحكم
3. `ENG-PC1` → `ping 198.51.100.1`: succeeds through NAT / ينجح عبر NAT
4. Shut one core uplink and repeat test 1 / أوقف أحد الروابط الأساسية وأعد الاختبار الأول

## Before building | قبل البناء
- Add a power supply to each 3650 in Packet Tracer. / أضف وحدة طاقة لكل محول 3650.
- Enable the services on each server (DNS, HTTP, Email, FTP, Syslog, NTP) by hand. / فعّل خدمات الخوادم يدويًا.
- Access points need SSID and security settings by hand. / اضبط اسم الشبكة وإعدادات الأمان لنقاط الوصول يدويًا.
- Passwords are lab placeholders. / كلمات المرور تجريبية فقط.
