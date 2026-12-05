---
title: "Cora Hub — Texnik topshiriq (TZ) v2.0"
subtitle: "Bito ERP va POS sotuvi uchun yagona boshqaruv tizimi"
date: "25.11.2026"
---

# 0. Hujjat haqida

| Maydon | Qiymat |
|---|---|
| Loyiha nomi | **Cora Hub** (oldingi ishchi nom: Partner Hub) |
| Versiya | v2.0 (TZ v1.0 asosida qayta yozilgan) |
| Sana | 25.11.2026 |
| Buyurtmachi / egasi | Abdurahmon (loyiha egasi) |
| Holat | Qoralama, tasdiqlashga tayyor |
| Til | O'zbekcha (tizim interfeysi: O'zbek + Rus) |

**Manba belgilari:** `[SAV]` — loyiha egasining javoblari; `[TAV]` — tavsiya (tasdiqlanishi kerak); `[REG]` — Hamkorlar bo'limi ish tizimi reglamenti (asos sifatida olingan, jamoaga moslab o'zgartiriladi); `[TAXMIN]` — hali tasdiqlanmagan taxmin (14-bo'limga qarang).

**Mundarija:** 1. Maqsad · 2. Qarorlar · 3. Ko'lam · 4. Rollar va huquqlar · 5. Modullar · 6. Ma'lumotlar modeli · 7. Avtomatika (SLA) · 8. Integratsiyalar · 9. AI · 10. Telegram botlar · 11. Nofunksional talablar · 12. Arxitektura · 13. Bosqichlar · 14. Ochiq savollar va taxminlar · 15. Xavflar · 16. Qabul mezonlari

# 1. Maqsad va kontekst

## 1.1. Muammo

Bito ERP va POS sotuvi hamkorlik asosida olib boriladi. Ma'lumotlar bir nechta joyda tarqoq: Bito bergan amoCRM akkaunti, Bito Partner Admin, Instagram, Telegram. Biznesning o'zi (lidlar, mijozlar, to'lovlar, jamoa) o'zingizning nazoratingizda emas, va tashqi tizimlarga qaramlik yuqori.

## 1.2. Maqsad

**Cora Hub** — sizning shaxsiy va mustaqil tizimingiz. U lid kelishidan boshlab mijoz, oylik to'lov, jamoa, support, KPI va hisobotgacha bo'lgan butun yo'lni bitta web ilovada birlashtiradi. Tizim boshidan oxirigacha sizning nazoratingizda: o'z bazasi, o'z CRM'i, o'z admin paneli, o'z AI botlari. `[SAV]`

## 1.3. Tamoyillar

1. **Kanonik baza sizniki.** Barcha ma'lumotning haqiqat manbasi — o'z PostgreSQL bazangiz. Tashqi tizimlar (amoCRM, Bito Partner Admin, Instagram) faqat kanal.
2. **Mustaqillik.** amoCRM uzilsa, Instagram tushsa yoki Bito API bo'lmasa ham, biznes to'xtamaydi.
3. **Bir egaga xizmat.** Tizim faqat siz va jamoangiz uchun; boshqa hamkorlarga berilmaydi, shuning uchun ko'p-tenantli (multi-tenant) arxitektura kerak emas. `[SAV]`
4. **Qoidalar kodda.** Reglament odam xotirasida emas, tizimda avtomatik ishlaydi, parametrlar esa sozlamadan o'zgaradi.
5. **Bosqichma-bosqich.** Har bosqich o'zi foydali ishlaydi (MVP).

# 2. Qulflangan qarorlar

| # | Qaror | Manba |
|---|---|---|
| 1 | Cora Hub Bito'dan alohida: siz hamkor sifatida o'z komandangiz bilan sotasiz | SAV |
| 2 | Butun komanda foydalanadi; rollar va huquqlar dinamik (Superadmin yaratadi) | SAV |
| 3 | Boshqa hamkorlarga berilmaydi, faqat o'zingiz va komandangiz uchun | SAV |
| 4 | Kanonik baza — o'z PostgreSQL'imiz | SAV, TAV |
| 5 | Cora Hub ichida o'z CRM'i bor (amoCRM kopiyasi kabi funksiya, o'z bazasi) | SAV |
| 6 | Bito amoCRM bilan ulash **ixtiyoriy**: kerak bo'lsa ulanadi, bo'lmasa tizim to'liq mustaqil | SAV |
| 7 | Bito amoCRM va Partner Admin ma'lumotlarini ko'chirish uchun Bito'dan **yozma ruxsat** olinadi | SAV |
| 8 | Shaxsiy admin panel bor: mijozlarni boshqarish (oylik to'lov, ma'lumotlar, yangi yaratish, tahrirlash) | SAV |
| 9 | Bito Partner Admin ma'lumotlari ulanadi (avval qo'lda import, keyin API/adapter) | SAV |
| 10 | Instagram: Direct + kommentlar (Business akkaunt tayyor) | SAV |
| 11 | Mijoz AI Telegram boti tayyor (boshqa dasturchida); core unga integratsiya shartnomasi (Bot Gateway) orqali ulanadi | SAV |
| 12 | Qo'shimcha: jamoa uchun AI Telegram bot, shaxsiy (owner) Telegram bot, dastur ichida o'z bazasi bilan AI | SAV |
| 13 | MVP tartibi: CRM yadro → Mijozlar admini → Lid + SLA → Jamoa → Botlar → Instagram → Bito ma'lumotlari → Web AI | TAV |

**TZ v1.0 dan o'zgargan qarorlar:**

- "Alohida admin panel yo'q" → endi **shaxsiy admin panel bor** (mijozlarni boshqarish).
- "amoCRM vaqtinchalik sinxron kanal" → endi amoCRM **ixtiyoriy**; ulanish rejimi sozlamadan tanlanadi.
- "Bito hamkorlar bo'limi ichki tizimi" → endi **sizning mustaqil tizimingiz**; reglament faqat asos.

# 3. Ko'lam

## 3.1. Ko'lam ichida (MVP va undan keyingi bosqichlar)

- O'z CRM yadrosi: lid, voronka, vazifa, timeline, izohlar, fayllar.
- Mijozlar admin paneli: mijoz kartochkasi, tarif, oylik to'lov, to'lov tarixi, yaratish va tahrirlash.
- Hamkorlar moduli (agar siz hamkorlar tarmog'i bilan ishlasangiz) `[TAXMIN]`.
- Jamoa boshqaruvi: xodimlar, rollar, smena, vazifa, KPI, topshiruv.
- Yagona Inbox: Instagram Direct/komment, Telegram bot suhbatlari.
- amoCRM va Bito Partner Admin ma'lumotlarini import qilish (ixtiyoriy sinxron).
- 3 AI qatlami + RAG: mijoz boti, jamoa boti, shaxsiy bot, dastur ichidagi AI.
- Hisobotlar, dashboard, eksport.
- RBAC, audit jurnali.

## 3.2. Ko'lamdan tashqari

- ERP/POS funksionalligi (Bito'da bor).
- Buxgalteriya va ombor hisobi.
- To'lov processing (faqat Bito Pay / ATMOS havolalari yoki qo'lda tasdiq).
- Boshqa hamkorlar uchun tashqi kabinet va multi-tenant.
- Native mobil ilova (PWA yetarli).
- Optima POS/ERP (alohida loyiha).

# 4. Rollar va huquqlar (RBAC)

**Model:** `Permission = modul.amal` + **scope** (`own | team | region | all`) + **shart** (kontekstli huquq, masalan "faqat navbatchi kunida").

- Superadmin UI'dan yangi rol yaratadi, huquqlarni belgilaydi, xodimga rol beradi. Kod o'zgarmaydi.
- Har bir yozuv amali **audit jurnaliga** yoziladi (kim, nima, qachon, oldingi va yangi qiymat).
- Huquqsiz API so'rovi 403 qaytaradi va auditga tushadi.

**Default rollar (o'zgartirish mumkin):** `[TAXMIN — komanda tarkibi hali aniqlanmagan]`

| Rol | Asosiy huquqlar |
|---|---|
| Superadmin (siz) | Hammasi, shu jumladan rollar, integratsiyalar, sozlamalar |
| Manager / Rahbar | Hammasini ko'rish, tasdiqlash (to'lov, to'xtatish, smena almashtirish) |
| Sotuv menejeri | Lid va mijozlar (o'z scope'i), vazifalar, topshiruv |
| Call operator | Lid yaratish va ko'rish (own) |
| Support | Ticket va mijoz ma'lumotini ko'rish, suhbatlar |
| Moliyachi / kassir | To'lovlarni tasdiqlash, to'lov hisobotlari |
| Viewer | Faqat hisobotlarni ko'rish |

**Qabul mezonlari:** rol o'zgarishi 1 daqiqada kuchga kiradi; har bir yozuv amali auditda; huquqsiz so'rov 403.

# 5. Modullar va funksional talablar

## M1. Yadro: Auth, RBAC, Audit

- Login (email/telefon + parol), JWT + refresh token, ixtiyoriy 2FA (Telegram orqali).
- Xodim profillari, rollar, jamoalar.
- Audit jurnali, global qidiruv (Cmd/Ctrl+K: lid, mijoz, hamkor, ticket).
- **AC:** sessiya 24 soat, refresh 30 kun; qidiruv 500 ms dan tez.

## M2. O'z CRM'i (lidlar)

amoCRM funksiyasining asosiy qismi, o'z bazangizda. `[SAV]`

- **Lid kartochkasi:** manba, viloyat, mahsulot qiziqishi (ERP / POS / BiOne), mas'ul xodim, izohlar, fayllar, to'liq timeline (har amal iz qoldiradi).
- **Voronkalar:** bir nechta, bosqichlari sozlanadi; Kanban va jadval ko'rinishi, ommaviy amallar.
- **Vazifalar va eslatmalar:** muddat, mas'ul, takrorlanish.
- **Majburiy mas'ul:** mas'ulsiz lid saqlanmaydi.
- **Kanallar:** qo'lda kiritish, Call, Instagram, Telegram bot, import (amoCRM / Excel).
- **Konversiya:** lid → mijoz bir tugma bilan (kartochka M3'da yaratiladi).
- **AC:** yangi lid mas'ulga 5 soniyada xabar bilan keladi; har lid o'z timeline'iga ega.

## M3. Mijozlar admin paneli (shaxsiy admin)

Sizning shaxsiy boshqaruv markazingiz. `[SAV]`

- **Mijoz kartochkasi:** biznes nomi, egasi, telefon, viloyat, mahsulot (ERP / POS / BiOne), tarif, biriktirilgan xodim yoki hamkor, holat (yangi, faol, to'xtatilgan, bloklangan), izohlar.
- **Yaratish va tahrirlash:** yangi mijoz yaratish, mavjudini o'zgartirish, arxivlash; o'zgarishlar auditda.
- **Obuna va oylik to'lov:**
  - Tarif jadvali (1 / 3 / 6 / 12 oylik, tekin sinov muddati) sozlamadan boshqariladi.
  - Keyingi to'lov sanasi, to'langan va qarz holati.
  - To'lov tarixi (sana, summa, usul, kim tasdiqlagan).
  - To'lov usuli: Bito Pay / ATMOS havolasi yoki qo'lda tasdiq (keyinroq API).
- **Eslatmalar:** muddatga 3 kun qolganda va muddat o'tganda xodimga hamda (ixtiyoriy) mijozga Telegram orqali xabar.
- **Qarzdorlar ro'yxati:** muddati o'tganlar, filtr va eksport.
- **Oylik hisobotlar:** daromad (MRR), tushum, churn, kutilayotgan to'lovlar.
- **Biriktirish qoidasi (ixtiyoriy):** agar hamkorlar bilan ishlansa, mijoz N kun davomida bitta hamkorga biriktiriladi (standart 90 kun) `[REG]`.
- **AC:** mijozni 1 daqiqada yaratish mumkin; muddati o'tgan to'lovlar avtomatik belgilanadi; har o'zgarish auditda.

## M4. Hamkorlar moduli (ixtiyoriy yoqiladi) `[TAXMIN]`

Agar sotuvda hamkorlar bilan ishlansa:

- Hamkor kartochkasi: holat, daraja (yangi / faol / Oltin / nofaol), viloyat, oxirgi sotuv, shartnoma raqami va sanasi.
- Daraja kalkulyatori (chorak bo'yicha, parametrlar sozlanadi), shartnoma holati, buzilishlar jurnali.
- Lid routing yordamchisi: viloyat, daraja va navbat bo'yicha taklif.
- Shartnoma imzolanmaguncha hamkorga lid berish bloklanadi (sozlanadigan qoida).

## M5. Jamoa: smena, topshiruv, kunlik reja

- **Smena jadvali:** ish vaqti, tushlik, navbatchilik; tizim "hozir kim mas'ul"ni biladi.
- **Topshiruv:** smena almashganda tizim shablonni avtomatik to'ldiradi (ochiq lidlar, hal bo'lmagan murojaatlar, ochiq vazifalar); xodim tasdiqlaydi; ichki Telegram guruhga yuboriladi.
- **Kunlik reja va hisobot:** smena boshida reja, kun oxirida bajarilgan/bajarilmagan (jamoa AI boti orqali ham).
- **KPI:** lidga bog'lanish tezligi, mas'ulsiz lid soni, vazifa bajarilishi, sotuv; avtomatik hisoblanadi.
- **AC:** mas'ulsiz soat bo'lmasligi jadval validatsiyasi bilan tekshiriladi; topshiruvsiz smena yopilmaydi.

## M6. Support va ticketlar

- Ticket kartochkasi: mijoz, mahsulot, bosqich, mas'ul, holat, muddat.
- Bosqichlar: 1) xodim, 2) Bito texnik yordam, 3) dev jamoa (bug). Jira integratsiyasi ixtiyoriy `[TAXMIN]`.
- Ticket smena tugaganda topshiruv orqali keyingi mas'ulga o'tadi; egasiz qolmaydi.

## M7. Yagona Inbox

- Instagram Direct, Instagram kommentlar, Telegram bot suhbatlari bitta ro'yxatda.
- Har suhbat lid, mijoz yoki ticketga bog'lanadi; operator web'dan javob yozadi va javob kanalga yetkaziladi.
- Bot javob bera olmasa, "operatorga uzatish" bilan shu inboxga tushadi.
- **AC:** xabar ekranda 2 soniyada ko'rinadi (WebSocket); suhbatdan 1 klikda lid yaratiladi.

## M8. Bito ma'lumotlari (import va ixtiyoriy sinxron)

- Bito amoCRM va Bito Partner Admin ma'lumotlarini olib kirish (8-bo'lim).
- Import ustasi: JSON / Excel / CSV; dublikat tekshiruvi; import tarixi.

## M9. Bilim bazasi va RAG

- Maqolalar, video, teglar (mahsulot, modul), versiyalar.
- Bito ERP qo'llanmasi (ruscha) + o'zingizning o'zbekcha maqolalaringiz — AI uchun korpus.
- **AC:** yangi maqola 5 daqiqada AI indeksiga tushadi.

## M10. Hisobotlar va dashboard

- Real-time ko'rsatkichlar: lid, konversiya, sotuv, mijozlar soni, MRR, qarz, support, jamoa KPI.
- Kesimlar: xodim, viloyat, manba, davr.
- Haftalik avtomatik xulosa (Telegram va email), Excel/CSV eksport.
- **AC:** har raqam bosilganda manba yozuvlari ochiladi.

## M11. Sozlamalar

- Integratsiya paneli: har kanal holati (yashil / sariq / qizil), oxirgi sinxron, xatolar, qayta urinish.
- SLA parametrlari, ish kalendari, tariflar, voronkalar, maxsus maydonlar — hammasi UI'dan, kodsiz.
- Rollar va huquqlar boshqaruvi (faqat Superadmin).

# 6. Ma'lumotlar modeli (PostgreSQL)

```
users ──< user_roles >── roles ──< role_permissions >── permissions
users ──< shifts            users ──< daily_plans ──< plan_items
users ──< handovers (from_user, to_user, payload JSONB)

leads ──< lead_events (append-only timeline)
leads >── users (responsible)    leads >── customers (conversion)
leads.source, leads.region, leads.pipeline_id, leads.stage

customers ──< subscriptions (tarif, boshlanish, keyingi to'lov, holat)
customers ──< payments (provider, summa, confirmed_by, confirmed_at)
customers >── users | partners (attached_to, attached_until)

partners ──< contracts      partners ──< partner_level_history
partners ──< violations     (M4 yoqilganda)

tickets >── customers, users          conversations ──< messages
kb_articles ──< kb_chunks (embedding vector)       -- pgvector
tariffs · pipelines · sla_rules · work_calendar
sync_state · outbox_events · import_batches · audit_log
```

**Tamoyil:** har tashqi ID (`amo_id`, `bito_id`, `tg_id`, `ig_id`, `jira_key`) alohida ustunda saqlanadi. Kanonik ID hech qachon tashqi tizimga bog'liq emas. Bu amoCRM'dan chiqishni og'riqsiz qiladi.

| Jadval | Muhim maydonlar |
|---|---|
| `leads` | status, source, region, responsible_id (NOT NULL), sla_due_at, last_touch_at, amo_id, origin_tag |
| `customers` | business_type, product, tariff_id, subscription_status (trial / active / overdue / blocked), next_payment_at, attached_until |
| `payments` | customer_id, amount, currency, provider (manual / bitopay / atmos), status, confirmed_by |
| `sla_rules` | trigger, duration, business_hours (bool), action, escalation (UI'dan tahrirlanadi) |

# 7. Avtomatika va SLA dvigateli

Muddatlar kodda emas, `sla_rules` jadvalida; Superadmin o'zgartiradi. Quyidagi qiymatlar boshlang'ich (Bito reglamentidan olingan, o'zingizga moslab o'zgartiriladi). `[REG]`

| Trigger | Muddat | Avtomatik amal | Eskalatsiya |
|---|---|---|---|
| Yangi lid | darhol | Mas'ulga signal | — |
| Lidga bog'lanilmadi | 2 ish soati | Mas'ulga vazifa | Boshqa xodimga berish tugmasi |
| Lid holat yozilmadi | 24 soat | Tekshiruv vazifasi | KPI'ga minus |
| Lid harakatsiz | 7 kun | Eslatma + 48 soat muhlat | Qaytarib olish |
| Mijoz sinov muddati | 14 kun (sozlanadi) | To'lov eslatmasi | To'lovsiz bo'lsa "bloklash kerak" |
| To'lov muddatiga | 3 kun qolganda | Xodim + mijozga xabar | Muddat o'tsa qarzdor ro'yxatiga |
| To'lov muddati o'tdi | darhol | Holat "overdue" | Rahbarga signal |
| Smena chegarasi | jadval bo'yicha | Topshiruv drafti | Topshiruvsiz yopilmaydi |
| Oy boshi (1–3 sana) | oylik | Qarzdor mijozlar ro'yxati tarqatiladi | — |

**Texnika:** taymerlar PostgreSQL'da saqlanadi (restartda yo'qolmaydi); Celery beat har daqiqada skanerlaydi; Redis faqat kesh va navbat, haqiqat manbasi emas.

# 8. Integratsiyalar

## 8.1. amoCRM (ixtiyoriy)

- **Birinchi qadam:** Bito'dan yozma ruxsat olinadi va kerakli kirish (private integration, OAuth2) so'raladi.
- **Rejimlar** (sozlamadan, `AMO_SYNC_MODE`):
  1. `off` — amoCRM ulanmagan, tizim mustaqil.
  2. `import` — bir martalik to'liq ko'chirish (lid, kontakt, kompaniya, vazifa, izoh, foydalanuvchi, voronka, maxsus maydon).
  3. `sync` — doimiy ikki tomonlama sinxron (webhook kiruvchi, outbox chiquvchi).
- **Texnika:** REST import sahifalab (rate-limit hisobga olinadi); ID mapping saqlanadi; echo-himoya (`origin_tag` + `updated_at`); outbox + retry + dead-letter.
- **Fallback:** huquq kechiksa, amoCRM eksport fayli (Excel / JSON) import ustasi orqali yuklanadi.
- **AC:** sinxron uzilishi tizimni to'xtatmaydi; sinxron holati M11'da ko'rinadi.

## 8.2. Bito Partner Admin

- **Hozir:** `PartnerAdminPort` interfeysi + `ManualImportAdapter` (qo'lda JSON / Excel import).
- **Keyin:** API yoki boshqa ulanish usuli chiqsa, faqat yangi adapter yoziladi; biznes-logika o'zgarmaydi.
- Import qilinadigan ma'lumotlar: hamkorlar, sotuvlar, mijozlar, to'lovlar (shartnoma 8.2.1).
- Import mijozlar va to'lovlar hisobotiga avtomatik ta'sir qiladi.

### 8.2.1. Import JSON shartnomasi (boshlang'ich)

```json
{
  "exported_at": "2026-11-25T10:00:00+05:00",
  "partners": [{"bito_id": "...", "name": "...", "region": "...", "last_sale_at": "..."}],
  "sales": [{"bito_id": "...", "partner_id": "...", "customer": {"name": "...", "phone": "..."},
             "product": "POS", "plan_months": 6, "amount": 0,
             "provider": "bitopay", "paid_at": "..."}]
}
```

## 8.3. Instagram (Direct + komment)

- Meta App, Business akkaunt + Page ulangan.
- Ruxsatlar: `instagram_manage_messages`, `instagram_manage_comments`, `instagram_basic`, `pages_show_list`. **Meta app review 1–2 hafta oladi, shuning uchun F0 bosqichida boshlanadi.**
- Webhook: `messages`, `comments`, imzo (HMAC `X-Hub-Signature-256`) tekshiriladi, Inboxga tushadi.
- Komment: ochiq javob + private reply (Direct'ga o'tkazish) + lid yaratish; Direct'da 24 soatlik javob oynasi hisobga olinadi.
- **AC:** DM inboxda 5 soniyada; har Instagram lidida manba avtomatik belgilanadi.

## 8.4. Jira (ixtiyoriy) `[TAXMIN]`

Agar dev jamoa bilan ishlansa: ticket → Jira issue (majburiy shablon), `jira_key` ikki tomonda, status webhook orqali sinxron.

# 9. AI qatlami

**Umumiy infra:** bitta RAG pipeline — PostgreSQL + **pgvector** (alohida vector DB kerak emas), ko'p tilli embedding (o'zbek + rus), hybrid qidiruv (vector + full-text), LLM function-calling. Korpus: Bito ERP qo'llanmasi + M9 bilim bazasi. Chunking bo'lim bo'yicha.

| Agent | Kim uchun | Imkoniyatlar | Cheklovlar |
|---|---|---|---|
| **A — Mijoz** | Do'kon egalari (Telegram) | Mijozni tanish, obuna/to'lov holati, bilim bazasidan javob, ticket ochish, operatorga uzatish | Faqat o'z ma'lumoti; narx faqat bazadan, hech qachon "o'ylab topilmaydi"; bilmasa halol "operatorga ulayman" |
| **B — Jamoa va shaxsiy** | Xodimlar va siz (Telegram) | Reja va eslatma, lid/mijoz/ticket so'rovi (rol doirasida), topshiruv drafti, KPI xulosa | Rol chegarasidan chiqmaydi; yozuv amallari tasdiq bilan |
| **C — Dastur ichida** | Web ichidagi chat | Bilim bazasi, mijoz/lid xulosasi, tayyor tahlil shablonlari, xabar drafti | RBAC AI vositalariga ham qo'llanadi; raw SQL yo'q; har javobda manba |

- Shaxsiy (owner) bot = Agent B + sizning to'liq scope'ingiz + tasdiqlash amallari.
- **AC:** AI javobi manbasiz bo'lmaydi; har so'rov auditga yoziladi; sinov: 50 nazorat savolida kamida 95% to'g'ri yoki "bilmayman".

# 10. Telegram botlar

Bitta backend, bir nechta bot (Aiogram 3.x, webhook rejimi, FSM — Redis).

| Bot | Auditoriya | Vazifa |
|---|---|---|
| Jamoa boti | Xodimlar va ichki guruh | Topshiruv postlari, SLA signallari, reja va hisobot, bilim bazasiga savol (Agent B) |
| Shaxsiy (owner) boti | Faqat siz (ID whitelist) | Hisobotlar, tasdiqlar, buyruqlar, AI yordamchi |
| Mijoz boti | Do'kon egalari | Agent A, ulanadi (tayyor bot, boshqa dasturchida) |
| Guruh boti (ixtiyoriy) | Umumiy guruh | E'lonlar, reyting `[TAXMIN]` |

## 10.1. Mijoz boti uchun Bot Gateway (integratsiya shartnomasi)

Tayyor botning ichki tuzilishi noma'lum, shuning uchun core quyidagi API'ni qulflaydi, bot shunga moslashtiriladi (yoki ingichka bridge yoziladi):

| Endpoint | Vazifa |
|---|---|
| `POST /bot/identify` `{tg_id, phone?}` | Mijozni tanish, obuna holatini olish |
| `GET /bot/customers/{id}/subscription` | Obuna va to'lov muddati |
| `POST /bot/tickets` | Ticket ochish |
| `POST /bot/conversations/{id}/messages` | Suhbat logini Inboxga yozish |
| `POST /bot/handoff` | Operatorga uzatish, mas'ulga signal |
| Webhook (core → bot) `operator_message` | Operator javobini botga yetkazish |

Auth: service token. **AC:** bot almashsa yoki yangilansa, core kodi o'zgarmaydi.

# 11. Nofunksional talablar

| Soha | Talab |
|---|---|
| Tezlik | Oddiy sahifa 2 soniyadan tez; qidiruv 500 ms; real-time xabar 2 soniya |
| Hajm | Boshlang'ich: 50 foydalanuvchigacha, 100 000 yozuvgacha; arxitektura o'sishga tayyor |
| Xavfsizlik | HTTPS; parollar hash; tokenlar shifrlangan omborda; RBAC; audit; rate limit; 2FA (ixtiyoriy); webhook imzolarini tekshirish |
| Ma'lumot saqlash | Kunlik avtomatik backup, 30 kunlik saqlash; qayta tiklash testi har chorakda |
| Shaxsiy ma'lumot | O'zbekiston shaxsiy ma'lumotlar qonuni talablari (jumladan ma'lumotni mamlakat ichida saqlash) hosting tanlashdan oldin tekshiriladi |
| Ishonchlilik | Taymerlar restartdan keyin saqlanadi; integratsiya xatosi tizimni to'xtatmaydi; outbox retry |
| Til | O'zbek (lotin) va rus tillari interfeysda |
| Qurilmalar | Web (desktop), PWA mobil ko'rinish |
| Kuzatuv | Xatolar monitoringi, integratsiya holati paneli, markazlashgan log |
| Eksport | Excel / CSV; to'liq ma'lumot eksporti (ma'lumotdan chiqish huquqi) |

# 12. Arxitektura va texnologiyalar `[TAV]`

| Qatlam | Tavsiya |
|---|---|
| Backend | Python, FastAPI, modulli monolit |
| Baza | PostgreSQL + pgvector |
| Navbat va kesh | Redis, Celery (+ beat) |
| Real-time | WebSocket |
| Frontend | React / Next.js, PWA |
| Botlar | Aiogram 3.x (webhook) |
| AI | LLM function-calling + RAG; embedding ko'p tilli |
| Fayllar | S3-mos ombor |
| Deploy | Docker, bitta server bilan boshlab, keyin kengaytirish; CI/CD |

**Nega modulli monolit:** bitta ega va kichik jamoa uchun mikroservislardan sodda, arzon va tezroq; modullar chegarasi toza bo'lgani uchun keyin ajratish mumkin.

# 13. Bosqichlar (yo'l xaritasi)

Muddatlar taxminiy va dasturchilar soniga bog'liq; boshlashdan oldin qayta baholanadi.

| Bosqich | Mazmun | Natija | Taxminiy muddat |
|---|---|---|---|
| **F0. Tayyorgarlik** | Bito'dan yozma ruxsat; amoCRM va Partner Admin kirishi; Meta app review boshlash; hosting, domen; komanda tarkibini aniqlash | Ruxsatlar va infra tayyor | 1–2 hafta (parallel) |
| **F1. Yadro + CRM + Mijozlar admini** | M1, M2, M3, M11 asosi | Lid va mijozlar, oylik to'lov o'z tizimingizda | 5–6 hafta |
| **F2. Lid avtomatikasi + Jamoa** | SLA dvigateli, smena, topshiruv, KPI, M5 | Jamoa nazorati | 3–4 hafta |
| **F3. Telegram botlar** | Jamoa boti, shaxsiy bot, mijoz botini Bot Gateway orqali ulash | Botlar ishlaydi | 3–4 hafta |
| **F4. Instagram + Inbox** | M7, 8.3 | Instagram lid va suhbatlar bir joyda | 2–3 hafta |
| **F5. Bito ma'lumotlari** | amoCRM import/sync, Partner Admin import (M8) | Barcha eski ma'lumot tizimda | 2–3 hafta |
| **F6. AI va bilim bazasi** | RAG, Agent B va C, M9 | Dastur ichida AI | 3–4 hafta |
| **F7. Hisobot, mustahkamlash** | M10, xavfsizlik, backup, test, o'qitish | Ishga tushirishga tayyor | 2–3 hafta |

**Eslatma:** F5 (amoCRM) yuqoriroqqa ko'chirilishi mumkin: agar eski ma'lumot darhol kerak bo'lsa, import F1'dan keyin qilinadi.

# 14. Ochiq savollar va taxminlar

Quyidagilar hali tasdiqlanmagan; TZ ularsiz ham ishlaydi, lekin javob olinganda aniqlashtiriladi.

| # | Savol | Hozirgi taxmin |
|---|---|---|
| 1 | Mijoz oylik to'lovni kimga to'laydi: Bito'gamu yoki sizgami? | Tizim ikkala holatni qo'llaydi (to'lov usuli sozlanadi); moliya moduli sodda: kuzatish + qo'lda tasdiq |
| 2 | Komandangiz hozir nechta kishi va qanday rollarda? | 5–10 kishi, rollar 4-bo'limdagi jadval bo'yicha |
| 3 | Hamkorlar (sizning tarmog'ingizda) bormi yoki siz va komandangiz o'zingiz sotasizmi? | M4 ixtiyoriy, yoqib-o'chiriladi |
| 4 | Tariflar va narxlar | Sozlanadigan tarif jadvali |
| 5 | Jira ishlatiladimi? | Ixtiyoriy modul |
| 6 | Tayyor mijoz boti qaysi texnologiyada va kim qiladi? | Bot Gateway orqali ulanadi |
| 7 | Bito ruxsatining aniq doirasi (qaysi ma'lumotlar, qancha muddat) | Yozma ruxsat F0'da olinadi |
| 8 | Hosting joyi (mamlakat ichida yoki tashqarida) | Qonun talabi tekshiriladi |
| 9 | Reglamentdagi qoidalardan qaysilari o'zingizga ham kerak | Barchasi sozlanadigan; keraklisi yoqiladi |

# 15. Xavflar

| Xavf | Ta'sir | Yechim |
|---|---|---|
| Bito ruxsati kechikadi yoki cheklanadi | amoCRM / Partner Admin ma'lumoti kech keladi | Mustaqil tizim, qo'lda import fallback; ruxsat F0'da |
| amoCRM API cheklovlari | Sinxron sekin yoki to'liq emas | Rate-limit, outbox, `off / import / sync` rejimlari |
| Meta app review kechikadi yoki rad etiladi | Instagram kechikadi | F0'da boshlash; Instagram F4'da, MVPga to'siq emas |
| Tayyor mijoz boti kutilganidek moslashmaydi | Integratsiya kechikadi | Bot Gateway shartnomasi; kerak bo'lsa bridge |
| Maydon (scope) kengayib ketishi | Muddat va byudjet oshadi | Bosqichma-bosqich MVP; yangi talab keyingi bosqichga |
| AI noto'g'ri javob beradi | Mijoz ishonchi tushadi | Faqat manbali javob, narx faqat bazadan, operatorga uzatish, test |
| Ma'lumot yo'qolishi | Biznes to'xtashi | Kunlik backup, qayta tiklash testi |
| Shaxsiy ma'lumot talablari buzilishi | Huquqiy xavf | Hosting va saqlashni oldindan tekshirish |

# 16. Umumiy qabul mezonlari

1. Superadmin yangi rol yarata oladi va xodimga bera oladi; huquqsiz amal 403 bilan to'xtaydi.
2. Mijozni yaratish, tahrirlash va oylik to'lovni belgilash mumkin; muddati o'tganlar avtomatik ko'rinadi.
3. Lid kelganda mas'ulga 5 soniyada xabar boradi; mas'ulsiz lid saqlanmaydi.
4. amoCRM uzilsa ham tizim ishlayveradi; sinxron holati panelda ko'rinadi.
5. Instagram xabarlari va kommentlari Inboxga tushadi va u yerdan javob qaytariladi.
6. Mijoz boti Bot Gateway orqali mijozni taniydi, obuna holatini ko'rsatadi va ticket ochadi.
7. Jamoa boti va shaxsiy bot reja, eslatma va hisobotni ishlatadi.
8. Dastur ichidagi AI javobni manba bilan beradi; sinov savollarida kamida 95% aniqlik.
9. Barcha yozuv amallari auditda; kunlik backup ishlaydi.
10. Ma'lumotni Excel/CSV ga to'liq eksport qilish mumkin.
