# Cora Hub

Bito ERP va POS sotuvi uchun yagona boshqaruv tizimi: o'z CRM'i, mijozlar admini, jamoa, botlar.
Texnik topshiriq: [docs/Cora_Hub_TZ_v2.0.md](docs/Cora_Hub_TZ_v2.0.md).

## Holat

| Bosqich | Holat |
|---|---|
| F1. Yadro + CRM + Mijozlar admini | Backend tayyor (API + testlar). Web interfeys keyingi qadam |
| F2–F7 | Boshlanmagan |

### F1 backendda bor narsalar

- **M1 Yadro:** email/telefon + parol bilan kirish, JWT (24 soat) + refresh (30 kun, bir martalik),
  dinamik rollar (`modul.amal` + scope `own | team | region | all`), Superadmin UI orqali rol yaratadi,
  huquqsiz so'rov 403 qaytaradi va auditga tushadi, har bir yozuv amali audit jurnalida (oldingi/yangi qiymat),
  global qidiruv (pg_trgm indekslari bilan).
- **M2 CRM:** lidlar, bir nechta voronka va sozlanadigan bosqichlar, Kanban ko'rinishi, ommaviy amallar,
  majburiy mas'ul, append-only timeline, izohlar, vazifalar (takrorlanuvchi ham), lid → mijoz bir tugmada,
  yangi lid haqida mas'ulga darhol bildirishnoma.
- **M3 Mijozlar admini:** mijoz kartochkasi, tariflar jadvali, tekin sinov muddati (sozlamadan),
  to'lov kiritish va tasdiqlash (manual / Bito Pay / ATMOS havolasi), obuna davrlari tarixi,
  to'lovni bekor qilish (sana qayta hisoblanadi), muddati o'tganlarni avtomatik belgilash,
  3 kun oldin eslatma, qarzdorlar ro'yxati va CSV eksport, oylik hisobot (MRR, tushum, kutilayotgan to'lov, churn).
- **M11 asosi:** tizim sozlamalari (sinov muddati, eslatma kunlari, viloyatlar, mahsulotlar, manbalar, amoCRM rejimi).
- **Eksport:** lidlar, mijozlar, to'lovlar, vazifalar CSV (Excel ochadi).

## Ishga tushirish

Kerak: Docker va Docker Compose.

```bash
cp .env.example .env          # SUPERADMIN_* va JWT_SECRET ni o'zgartiring
docker-compose up -d --build
```

- API: http://localhost:8000/api/v1
- Swagger hujjatlari: http://localhost:8000/docs

Backend ishga tushganda migratsiyalarni qo'llaydi va boshlang'ich ma'lumotni yaratadi
(huquqlar katalogi, standart rollar, "Sotuv" voronkasi, `.env` dagi superadmin).

### Testlar

```bash
docker-compose run --rm backend pytest
```

Testlar alohida `cora_test` bazasida ishlaydi.

### Yangi migratsiya

```bash
docker-compose run --rm backend alembic revision --autogenerate -m "izoh"
```

## Tuzilma

```
backend/
  app/
    core/        sozlama, baza, JWT, RBAC (deps.py), xatolar, rejalashtiruvchi
    modules/
      auth/      foydalanuvchilar, jamoalar, rollar, huquqlar
      audit/     audit jurnali
      crm/       voronkalar, lidlar, timeline, vazifalar
      customers/ mijozlar, tariflar, obunalar, to'lovlar, billing job
      settings/  tizim sozlamalari (M11)
      notifications/, search/, reports/, export/
  alembic/       migratsiyalar
  tests/
```

Arxitektura: FastAPI modulli monolit, PostgreSQL (+ pg_trgm, pgvector F6 uchun), Redis (F2 dan Celery uchun).
F1 da muddati o'tgan to'lovlarni tekshiruvchi job ilova ichida har daqiqada ishlaydi
(Postgres advisory lock bilan); F2 da Celery beat va SLA dvigateliga o'tadi.

## Ochiq savollar (TZ 14-bo'lim)

Kod hozirgi taxminlar bilan yozilgan, javoblar kelganda aniqlashtiriladi:
tariflar va narxlar (UI'dan kiritiladi), komanda tarkibi (standart rollar o'zgartiriladi),
to'lov kimga tushishi (to'lov usuli sozlanadi), hamkorlar moduli (M4, keyinroq).
