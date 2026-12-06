# Cora

**Cora** — BITO'ning Tojikistondagi rasmiy hamkori: biznes auditi va hisobni avtomatlashtirish
(CRM, kassa, ombor, analitika — BITO ERP · POS · BiOne asosida). Bu repozitoriy — Cora'ning ichki boshqaruv tizimi:
ustanovkalar, obunalar, to'lovlar, lidlar, jamoa.

Interfeys to'liq **4 tilda**: o'zbek, tojik, rus, ingliz (yuqoridagi UZ / TJ / RU / EN tugmalari; tanlov profilda saqlanadi).
Standart valyuta — **somoni (TJS)**, vaqt mintaqasi — **Asia/Dushanbe**.
Texnik topshiriq: [docs/Cora_Hub_TZ_v2.0.md](docs/Cora_Hub_TZ_v2.0.md).

## Holat

| Bosqich | Holat |
|---|---|
| F1. Yadro + CRM + Mijozlar admini | Tayyor: backend (API + testlar) va web admin panel |
| F2–F7 | Boshlanmagan |

### Admin panel

- **Bosh sahifa:** jami ustanovkalar, sinovdagilar, faol obunalar, muddati o'tganlar; bu oy tushum va MRR;
  sinovi 3 kunda tugaydiganlar, obunasi 7 kunda tugaydiganlar, qarzdorlar ro'yxati.
- **Ustanovkalar:** har bir yangi o'rnatishni kiritish (biznes, egasi, telefon, viloyat, mahsulot, ustanovka sanasi,
  qurilma va filiallar soni, o'rnatgan va mas'ul xodim). Ustanovka sanasidan **14 kunlik tekin sinov** avtomatik boshlanadi.
- **Obuna nazorati:** sinovdan keyin **1, 3, 6, 9 yoki 12 oylik** obuna to'lovi qabul qilinadi; summa tarifdan olinadi,
  yangi muddat oldindan ko'rsatiladi, qolgan kunlar yo'qolmaydi. Obuna davrlari va to'lovlar tarixi, to'lovni bekor qilish,
  bloklash / blokdan chiqarish, arxiv.
- **Avtomatika:** muddati o'tganlar har daqiqada "Muddati o'tgan" bo'ladi, mas'ul va rahbarga bildirishnoma;
  muddatga 3 kun qolganda eslatma.
- **Qarzdorlar** (filtr, Excel/CSV), **To'lovlar** (tasdiqlash), **Lidlar** (Kanban, sudrab o'tkazish, izoh, lid → ustanovka),
  **Vazifalar**, **Hisobotlar**, **Xodimlar**, **Rollar va huquqlar**, **Sozlamalar** (tarif narxlari, sinov muddati, ro'yxatlar,
  voronkalar), **Audit jurnali**, global qidiruv (Ctrl+K), bildirishnomalar.

### Backend (F1)

- **M1 Yadro:** email/telefon + parol, JWT (24 soat) + refresh (30 kun, bir martalik), dinamik rollar
  (`modul.amal` + scope `own | team | region | all`), huquqsiz so'rov 403 va auditda, har bir yozuv auditda, global qidiruv.
- **M2 CRM:** lidlar, voronkalar, Kanban, ommaviy amallar, majburiy mas'ul, timeline, vazifalar, lid → mijoz.
- **M3 Mijozlar admini:** ustanovka, tariflar, sinov, to'lovlar, obuna davrlari, qarzdorlar, oylik hisobot.
- **M11 asosi:** sozlamalar; CSV eksport.

## Ishga tushirish

Kerak: Docker va Docker Compose.

```bash
cp .env.example .env          # SUPERADMIN_* va JWT_SECRET ni o'zgartiring
docker-compose up -d --build
```

- Admin panel: http://localhost:3000
- API: http://localhost:8000/api/v1
- Swagger hujjatlari: http://localhost:8000/docs

Birinchi kirish: `.env` dagi `SUPERADMIN_EMAIL` va `SUPERADMIN_PASSWORD`.
Keyin **Sozlamalar → Tariflar va narxlar** bo'limida 1/3/6/9/12 oylik narxlarni kiriting.

### Frontendni dev rejimida ishlatish

```bash
cd frontend && npm install && npm run dev   # http://localhost:3000, /api backendga proksi
```

Backend ishga tushganda migratsiyalarni qo'llaydi va boshlang'ich ma'lumotni yaratadi
(huquqlar katalogi, standart rollar, "Продажи" voronkasi, `.env` dagi superadmin).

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
frontend/        React + Vite + TypeScript admin panel
  src/pages/     sahifalar
  src/locales.ts barcha matnlar 4 tilda (uz, tg, ru, en)
  src/components/ layout, ustanovka shakli, to'lov oynasi, vazifalar
  public/        logo
```

Arxitektura: FastAPI modulli monolit, PostgreSQL (+ pg_trgm, pgvector F6 uchun), Redis (F2 dan Celery uchun).
F1 da muddati o'tgan to'lovlarni tekshiruvchi job ilova ichida har daqiqada ishlaydi
(Postgres advisory lock bilan); F2 da Celery beat va SLA dvigateliga o'tadi.

## Ochiq savollar (TZ 14-bo'lim)

Kod hozirgi taxminlar bilan yozilgan, javoblar kelganda aniqlashtiriladi:
tariflar va narxlar (UI'dan kiritiladi), komanda tarkibi (standart rollar o'zgartiriladi),
to'lov kimga tushishi (to'lov usuli sozlanadi), hamkorlar moduli (M4, keyinroq).
