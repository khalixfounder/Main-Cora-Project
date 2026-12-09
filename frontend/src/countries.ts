/** Country calling codes. Uzbekistan and Tajikistan come first; the rest follow by name. */
export type Country = { iso: string; dial: string };

const RAW =
  "UZ998 TJ992 " +
  "AF93 AL355 DZ213 AS1684 AD376 AO244 AI1264 AG1268 AR54 AM374 AW297 AU61 AT43 AZ994 BS1242 BH973 BD880 BB1246 " +
  "BY375 BE32 BZ501 BJ229 BM1441 BT975 BO591 BA387 BW267 BR55 VG1284 BN673 BG359 BF226 BI257 KH855 CM237 CA1 " +
  "CV238 KY1345 CF236 TD235 CL56 CN86 CO57 KM269 CG242 CD243 CK682 CR506 CI225 HR385 CU53 CW599 CY357 CZ420 DK45 " +
  "DJ253 DM1767 DO1809 EC593 EG20 SV503 GQ240 ER291 EE372 SZ268 ET251 FK500 FO298 FJ679 FI358 FR33 GF594 PF689 " +
  "GA241 GM220 GE995 DE49 GH233 GI350 GR30 GL299 GD1473 GP590 GU1671 GT502 GN224 GW245 GY592 HT509 HN504 HK852 " +
  "HU36 IS354 IN91 ID62 IR98 IQ964 IE353 IL972 IT39 JM1876 JP81 JO962 KZ7 KE254 KI686 XK383 KW965 KG996 LA856 " +
  "LV371 LB961 LS266 LR231 LY218 LI423 LT370 LU352 MO853 MG261 MW265 MY60 MV960 ML223 MT356 MH692 MQ596 MR222 " +
  "MU230 YT262 MX52 FM691 MD373 MC377 MN976 ME382 MS1664 MA212 MZ258 MM95 NA264 NR674 NP977 NL31 NC687 NZ64 NI505 " +
  "NE227 NG234 NU683 KP850 MK389 MP1670 NO47 OM968 PK92 PW680 PS970 PA507 PG675 PY595 PE51 PH63 PL48 PT351 PR1787 " +
  "QA974 RE262 RO40 RU7 RW250 KN1869 LC1758 VC1784 WS685 SM378 ST239 SA966 SN221 RS381 SC248 SL232 SG65 SX1721 " +
  "SK421 SI386 SB677 SO252 ZA27 KR82 SS211 ES34 LK94 SD249 SR597 SE46 CH41 SY963 TW886 TZ255 TH66 TL670 TG228 " +
  "TO676 TT1868 TN216 TR90 TM993 TC1649 TV688 UG256 UA380 AE971 GB44 US1 UY598 VI1340 VU678 VA379 VE58 VN84 " +
  "WF681 YE967 ZM260 ZW263";

export const COUNTRIES: Country[] = RAW.trim()
  .split(/\s+/)
  .map((s) => ({ iso: s.slice(0, 2), dial: "+" + s.slice(2) }));

export const DEFAULT_COUNTRY = COUNTRIES[0]; // Uzbekistan, +998

/** 🇺🇿 from "UZ". */
export function flag(iso: string): string {
  return String.fromCodePoint(...[...iso.toUpperCase()].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

// Browsers often lack Uzbek and Tajik country names; the neighbours are spelled out here.
const OWN: Record<string, Record<string, string>> = {
  uz: {
    UZ: "O'zbekiston", TJ: "Tojikiston", KZ: "Qozog'iston", KG: "Qirg'iziston", TM: "Turkmaniston", AF: "Afg'oniston",
    AZ: "Ozarbayjon", AM: "Armaniston", BY: "Belarus", MD: "Moldova",
    RU: "Rossiya", TR: "Turkiya", CN: "Xitoy", AE: "BAA", US: "AQSH", KR: "Janubiy Koreya", DE: "Germaniya", GB: "Buyuk Britaniya",
  },
  tg: {
    UZ: "Ӯзбекистон", TJ: "Тоҷикистон", KZ: "Қазоқистон", KG: "Қирғизистон", TM: "Туркманистон", AF: "Афғонистон",
    AZ: "Озарбойҷон", AM: "Арманистон", BY: "Беларус", MD: "Молдова",
    RU: "Русия", TR: "Туркия", CN: "Чин", AE: "АМА", US: "ИМА", KR: "Кореяи Ҷанубӣ", DE: "Олмон", GB: "Британияи Кабир",
  },
};

const names = new Map<string, Intl.DisplayNames | null>();
function display(iso: string, locale: string): string | undefined {
  if (!names.has(locale)) {
    try {
      const dn = new Intl.DisplayNames([locale], { type: "region", fallback: "none" });
      names.set(locale, dn);
    } catch {
      names.set(locale, null);
    }
  }
  const n = names.get(locale)?.of(iso);
  return n && n !== iso ? n : undefined;
}

/** Country name in the interface language; Tajik falls back to Russian, Uzbek to English. */
export function countryName(iso: string, lang: string): string {
  return OWN[lang]?.[iso] ?? display(iso, lang) ?? display(iso, lang === "tg" ? "ru" : "en") ?? iso;
}

/** Every spelling we know for a country, lower-cased, for searching. */
export function countrySearchText(iso: string): string {
  return [OWN.uz[iso], OWN.tg[iso], display(iso, "ru"), display(iso, "en"), display(iso, "uz"), iso]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

/** Split "+992901234567" into its country and the national number. */
export function splitPhone(value: string, preferIso?: string): { country: Country; national: string } {
  const v = (value || "").replace(/[^\d+]/g, "");
  if (v.startsWith("+")) {
    const digits = v.slice(1);
    // Keep the chosen country when several share a code (+1, +7).
    const preferred = COUNTRIES.find((c) => c.iso === preferIso && digits.startsWith(c.dial.slice(1)));
    if (preferred) return { country: preferred, national: digits.slice(preferred.dial.length - 1) };
    const match = COUNTRIES.filter((c) => digits.startsWith(c.dial.slice(1))).sort((a, b) => b.dial.length - a.dial.length)[0];
    if (match) return { country: match, national: digits.slice(match.dial.length - 1) };
  }
  const fallback = COUNTRIES.find((c) => c.iso === preferIso) ?? DEFAULT_COUNTRY;
  return { country: fallback, national: v.replace(/\D/g, "") };
}

/** Country dial code + national digits, e.g. "+998901234567"; empty when there are no digits. */
export function joinPhone(country: Country, national: string): string {
  const digits = national.replace(/\D/g, "").replace(/^0+/, "");
  return digits ? country.dial + digits : "";
}
