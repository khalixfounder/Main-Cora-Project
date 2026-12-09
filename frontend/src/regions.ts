/**
 * Regions of Central Asia and the CIS, grouped by country.
 * The stored value is the Russian name (as before: "Душанбе"); each row is [ru, uz, tg, en].
 */
export type RegionRow = [ru: string, uz: string, tg: string, en: string];

export const REGION_COUNTRIES: { iso: string; regions: RegionRow[] }[] = [
  {
    iso: "UZ",
    regions: [
      ["Ташкент", "Toshkent shahri", "Шаҳри Тошканд", "Tashkent City"],
      ["Ташкентская область", "Toshkent viloyati", "Вилояти Тошканд", "Tashkent Region"],
      ["Андижанская область", "Andijon viloyati", "Вилояти Андиҷон", "Andijan Region"],
      ["Бухарская область", "Buxoro viloyati", "Вилояти Бухоро", "Bukhara Region"],
      ["Джизакская область", "Jizzax viloyati", "Вилояти Ҷиззах", "Jizzakh Region"],
      ["Кашкадарьинская область", "Qashqadaryo viloyati", "Вилояти Қашқадарё", "Kashkadarya Region"],
      ["Навоийская область", "Navoiy viloyati", "Вилояти Навоӣ", "Navoiy Region"],
      ["Наманганская область", "Namangan viloyati", "Вилояти Намангон", "Namangan Region"],
      ["Самаркандская область", "Samarqand viloyati", "Вилояти Самарқанд", "Samarkand Region"],
      ["Сурхандарьинская область", "Surxondaryo viloyati", "Вилояти Сурхондарё", "Surkhandarya Region"],
      ["Сырдарьинская область", "Sirdaryo viloyati", "Вилояти Сирдарё", "Syrdarya Region"],
      ["Ферганская область", "Farg'ona viloyati", "Вилояти Фарғона", "Fergana Region"],
      ["Хорезмская область", "Xorazm viloyati", "Вилояти Хоразм", "Khorezm Region"],
      ["Республика Каракалпакстан", "Qoraqalpog'iston Respublikasi", "Ҷумҳурии Қароқалпоқистон", "Republic of Karakalpakstan"],
    ],
  },
  {
    iso: "TJ",
    regions: [
      ["Душанбе", "Dushanbe", "Душанбе", "Dushanbe"],
      ["Согдийская область", "Sug'd viloyati", "Вилояти Суғд", "Sughd Region"],
      ["Хатлонская область", "Xatlon viloyati", "Вилояти Хатлон", "Khatlon Region"],
      ["Районы республиканского подчинения", "Respublikaga bo'ysunuvchi tumanlar", "Ноҳияҳои тобеи ҷумҳурӣ", "Districts of Republican Subordination"],
      ["ГБАО", "Tog'li Badaxshon (GBAO)", "ВМКБ", "Gorno-Badakhshan (GBAO)"],
    ],
  },
  {
    iso: "KZ",
    regions: [
      ["Астана", "Astana", "Остона", "Astana"],
      ["Алматы", "Almati", "Алмаато", "Almaty"],
      ["Шымкент", "Chimkent", "Чимкент", "Shymkent"],
      ["Абайская область", "Abay viloyati", "Вилояти Абай", "Abai Region"],
      ["Акмолинская область", "Aqmola viloyati", "Вилояти Ақмола", "Akmola Region"],
      ["Актюбинская область", "Aqto'be viloyati", "Вилояти Ақтӯбе", "Aktobe Region"],
      ["Алматинская область", "Almati viloyati", "Вилояти Алмаато", "Almaty Region"],
      ["Атырауская область", "Atirau viloyati", "Вилояти Атирау", "Atyrau Region"],
      ["Восточно-Казахстанская область", "Sharqiy Qozog'iston viloyati", "Вилояти Қазоқистони Шарқӣ", "East Kazakhstan Region"],
      ["Жамбылская область", "Jambil viloyati", "Вилояти Ҷамбул", "Jambyl Region"],
      ["Жетысуская область", "Jetisuv viloyati", "Вилояти Ҷетису", "Jetisu Region"],
      ["Западно-Казахстанская область", "G'arbiy Qozog'iston viloyati", "Вилояти Қазоқистони Ғарбӣ", "West Kazakhstan Region"],
      ["Карагандинская область", "Qarag'anda viloyati", "Вилояти Қароғанда", "Karaganda Region"],
      ["Костанайская область", "Qo'stanay viloyati", "Вилояти Қостанай", "Kostanay Region"],
      ["Кызылординская область", "Qizilo'rda viloyati", "Вилояти Қизилӯрда", "Kyzylorda Region"],
      ["Мангистауская область", "Mang'istov viloyati", "Вилояти Манғистау", "Mangystau Region"],
      ["Павлодарская область", "Pavlodar viloyati", "Вилояти Павлодар", "Pavlodar Region"],
      ["Северо-Казахстанская область", "Shimoliy Qozog'iston viloyati", "Вилояти Қазоқистони Шимолӣ", "North Kazakhstan Region"],
      ["Туркестанская область", "Turkiston viloyati", "Вилояти Туркистон", "Turkistan Region"],
      ["Улытауская область", "Ulitov viloyati", "Вилояти Улитау", "Ulytau Region"],
    ],
  },
  {
    iso: "KG",
    regions: [
      ["Бишкек", "Bishkek", "Бишкек", "Bishkek"],
      ["Ош", "O'sh shahri", "Шаҳри Ӯш", "Osh City"],
      ["Баткенская область", "Botken viloyati", "Вилояти Боткан", "Batken Region"],
      ["Джалал-Абадская область", "Jalolobod viloyati", "Вилояти Ҷалолобод", "Jalal-Abad Region"],
      ["Иссык-Кульская область", "Issiqko'l viloyati", "Вилояти Иссиқкӯл", "Issyk-Kul Region"],
      ["Нарынская область", "Norin viloyati", "Вилояти Норин", "Naryn Region"],
      ["Ошская область", "O'sh viloyati", "Вилояти Ӯш", "Osh Region"],
      ["Таласская область", "Talas viloyati", "Вилояти Талас", "Talas Region"],
      ["Чуйская область", "Chuy viloyati", "Вилояти Чуй", "Chuy Region"],
    ],
  },
  {
    iso: "TM",
    regions: [
      ["Ашхабад", "Ashxobod", "Ашқобод", "Ashgabat"],
      ["Аркадаг", "Arkadag", "Аркадаг", "Arkadag"],
      ["Ахалский велаят", "Ahal viloyati", "Вилояти Аҳал", "Ahal Region"],
      ["Балканский велаят", "Balkan viloyati", "Вилояти Балкан", "Balkan Region"],
      ["Дашогузский велаят", "Dashoguz viloyati", "Вилояти Дашҳовуз", "Dashoguz Region"],
      ["Лебапский велаят", "Lebap viloyati", "Вилояти Лебоб", "Lebap Region"],
      ["Марыйский велаят", "Mari viloyati", "Вилояти Марв", "Mary Region"],
    ],
  },
  {
    iso: "RU",
    regions: [
      ["Москва", "Moskva", "Маскав", "Moscow"],
      ["Санкт-Петербург", "Sankt-Peterburg", "Санкт-Петербург", "Saint Petersburg"],
      ["Центральный федеральный округ", "Markaziy federal okrug", "Ноҳияи федералии Марказӣ", "Central Federal District"],
      ["Северо-Западный федеральный округ", "Shimoli-g'arbiy federal okrug", "Ноҳияи федералии Шимолу Ғарбӣ", "Northwestern Federal District"],
      ["Южный федеральный округ", "Janubiy federal okrug", "Ноҳияи федералии Ҷанубӣ", "Southern Federal District"],
      ["Северо-Кавказский федеральный округ", "Shimoliy Kavkaz federal okrugi", "Ноҳияи федералии Қафқози Шимолӣ", "North Caucasian Federal District"],
      ["Приволжский федеральный округ", "Volgabo'yi federal okrugi", "Ноҳияи федералии Волгабӯй", "Volga Federal District"],
      ["Уральский федеральный округ", "Ural federal okrugi", "Ноҳияи федералии Урал", "Ural Federal District"],
      ["Сибирский федеральный округ", "Sibir federal okrugi", "Ноҳияи федералии Сибир", "Siberian Federal District"],
      ["Дальневосточный федеральный округ", "Uzoq Sharq federal okrugi", "Ноҳияи федералии Шарқи Дур", "Far Eastern Federal District"],
    ],
  },
  {
    iso: "AZ",
    regions: [
      ["Баку", "Boku", "Боку", "Baku"],
      ["Абшерон-Хызы", "Absheron-Xizi", "Абшерон-Хизӣ", "Absheron-Khizi"],
      ["Гянджа-Дашкесан", "Ganja-Dashkasan", "Ганҷа-Дашкесан", "Ganja-Dashkasan"],
      ["Газах-Товуз", "Gazax-Tovuz", "Газах-Товуз", "Gazakh-Tovuz"],
      ["Губа-Хачмаз", "Quba-Xachmaz", "Губа-Хачмаз", "Guba-Khachmaz"],
      ["Карабах", "Qorabog'", "Қаробоғ", "Karabakh"],
      ["Ленкорань-Астара", "Lankaran-Astara", "Ленкорон-Остаро", "Lankaran-Astara"],
      ["Мил-Мугань", "Mil-Mug'on", "Мил-Муғон", "Mil-Mughan"],
      ["Нахчыванская АР", "Naxchivon AR", "ҶМ Нахҷувон", "Nakhchivan AR"],
      ["Центральный Аран", "Markaziy Aran", "Арони Марказӣ", "Central Aran"],
      ["Шеки-Загатала", "Shaki-Zaqatala", "Шакӣ-Зақатала", "Shaki-Zagatala"],
      ["Ширван-Сальян", "Shirvon-Salyan", "Ширвон-Салён", "Shirvan-Salyan"],
      ["Шемахы-Исмаиллы", "Shamaxi-Ismoilli", "Шамахӣ-Исмоиллӣ", "Shamakhi-Ismayilli"],
      ["Восточный Зангезур", "Sharqiy Zangezur", "Зангезури Шарқӣ", "East Zangezur"],
    ],
  },
  {
    iso: "AM",
    regions: [
      ["Ереван", "Yerevan", "Ереван", "Yerevan"],
      ["Арагацотн", "Aragatsotn", "Арагатсотн", "Aragatsotn"],
      ["Арарат", "Ararat", "Арарат", "Ararat"],
      ["Армавир", "Armavir", "Армавир", "Armavir"],
      ["Вайоц-Дзор", "Vayots Dzor", "Вайотс-Дзор", "Vayots Dzor"],
      ["Гегаркуник", "Gegarkunik", "Гегаркуник", "Gegharkunik"],
      ["Котайк", "Kotayk", "Котайк", "Kotayk"],
      ["Лори", "Lori", "Лорӣ", "Lori"],
      ["Сюник", "Syunik", "Сюник", "Syunik"],
      ["Тавуш", "Tavush", "Тавуш", "Tavush"],
      ["Ширак", "Shirak", "Ширак", "Shirak"],
    ],
  },
  {
    iso: "BY",
    regions: [
      ["Минск", "Minsk shahri", "Шаҳри Минск", "Minsk City"],
      ["Брестская область", "Brest viloyati", "Вилояти Брест", "Brest Region"],
      ["Витебская область", "Vitebsk viloyati", "Вилояти Витебск", "Vitebsk Region"],
      ["Гомельская область", "Gomel viloyati", "Вилояти Гомел", "Gomel Region"],
      ["Гродненская область", "Grodno viloyati", "Вилояти Гродно", "Grodno Region"],
      ["Минская область", "Minsk viloyati", "Вилояти Минск", "Minsk Region"],
      ["Могилёвская область", "Mogilyov viloyati", "Вилояти Могилёв", "Mogilev Region"],
    ],
  },
  {
    iso: "MD",
    regions: [
      ["Кишинёв", "Kishinyov", "Кишинёв", "Chișinău"],
      ["Бельцы", "Belsi", "Белтсӣ", "Bălți"],
      ["Гагаузия", "Gagauziya", "Гагаузия", "Gagauzia"],
      ["Север Молдовы", "Moldova shimoli", "Шимоли Молдова", "Northern Moldova"],
      ["Центр Молдовы", "Moldova markazi", "Маркази Молдова", "Central Moldova"],
      ["Юг Молдовы", "Moldova janubi", "Ҷануби Молдова", "Southern Moldova"],
    ],
  },
];

const BY_NAME = new Map<string, { iso: string; row: RegionRow }>();
for (const c of REGION_COUNTRIES) {
  for (const row of c.regions) for (const n of row) BY_NAME.set(n.trim().toLowerCase(), { iso: c.iso, row });
}
// old Tajik names stored in lower case variants
BY_NAME.set("гбао", { iso: "TJ", row: REGION_COUNTRIES[1].regions[4] });

/** The country and names of a stored region value, whatever language it was typed in. */
export function findRegion(value: string | null | undefined): { iso: string; row: RegionRow } | null {
  if (!value) return null;
  return BY_NAME.get(value.trim().toLowerCase()) ?? null;
}
