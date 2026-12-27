# HSRP + VPN + OSPF Lab | مختبر HSRP و VPN و OSPF

## Before pasting configs | قبل لصق الإعدادات
On HQ-EDGE and BR-R1 run `license boot module c2900 technology-package securityk9`, accept, save and reload.
نفّذ أمر الترخيص على الموجّهين ثم احفظ وأعد التشغيل.

Enable HTTP and DNS on OUT-SRV. | فعّل خدمتي HTTP و DNS على الخادم الخارجي.

## Tests | الاختبارات
1. PC1 → `ping 192.0.2.10` (Internet / الإنترنت).
2. PC1 → `ping 192.168.50.11` (VPN). The first replies may time out. / قد تفشل أول محاولات.
3. HQ-EDGE → `show crypto ipsec sa`: encrypted packet counters rise. / تزداد عدادات التشفير.
4. CORE1 → `show standby brief`: Active. / الحالة نشط.
5. PC1 → `ping -t 192.0.2.10`, then shut CORE1 Vlan10: CORE2 takes over. / يتولى CORE2 دور البوابة.

If a switch rejects `standby 10 track`, remove that line. | إذا رفض المحول أمر التتبع فاحذفه.
