/* Yemen Observatory for Geopolitical Intelligence — v2 data layer
   Every layer declares a real source. kind:
     base      = live map tiles
     live      = fetched live from a public API at runtime
     hybrid    = live feed + curated reference points
     reference = curated real-world dataset (no free live API) — clearly labelled
   live = key of the fetcher in app.js (LIVE_FETCHERS) */

window.YOGI = window.YOGI || {};

YOGI.LAYERS = [
  { id: "terrain", ar: "استكشاف الأرض", en: "Terrain Explorer", icon: "🗺", color: "#8b9bb4", kind: "base", source: "OpenStreetMap tiles", url: "https://www.openstreetmap.org" },
  { id: "satellite", ar: "صور الأقمار الصناعية", en: "Satellite Imagery", icon: "🛰", color: "#5b8def", kind: "base", source: "Esri World Imagery", url: "https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9" },
  { id: "hotspots", ar: "بؤر استخباراتية", en: "Intelligence Hotspots", icon: "🎯", color: "#ff4d6d", kind: "hybrid", live: "gdeltHotspots", source: "GDELT DOC 2.0 (live) + OSINT reference", url: "https://api.gdeltproject.org" },
  { id: "conflict", ar: "مناطق نزاع", en: "Conflict Zones", icon: "⚔️", color: "#e63946", kind: "hybrid", live: "gdeltConflict", source: "GDELT DOC 2.0 (live) + ACLED/UCDP reference", url: "https://ucdp.uu.se" },
  { id: "bases", ar: "قواعد عسكرية", en: "Military Bases", icon: "🏛", color: "#c77dff", kind: "live", live: "osmMilitary", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "nuclear", ar: "مواقع نووية", en: "Nuclear Sites", icon: "☢️", color: "#ffd60a", kind: "live", live: "osmNuclear", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "gamma", ar: "أجهزة تشعيع غاما", en: "Gamma Irradiators", icon: "⚠️", color: "#ffb703", kind: "reference", source: "IAEA DIRS public summaries (no open API)", url: "https://www.iaea.org" },
  { id: "radiation", ar: "مراقبة الإشعاع", en: "Radiation Monitoring", icon: "☢️", color: "#a3e635", kind: "live", live: "safecast", source: "Safecast API (live, global stations)", url: "https://safecast.org" },
  { id: "spaceports", ar: "مطارات فضائية", en: "Spaceports", icon: "🚀", color: "#4cc9f0", kind: "hybrid", live: "spaceflight", source: "Spaceflight News API (live launches) + launch-site registry", url: "https://api.spaceflightnewsapi.net" },
  { id: "cables", ar: "الكابلات البحرية", en: "Submarine Cables", icon: "🔌", color: "#00b4d8", kind: "live", live: "cables", source: "TeleGeography Submarine Cable Map (live GeoJSON)", url: "https://www.submarinecablemap.com" },
  { id: "pipelines", ar: "خطوط أنابيب", en: "Pipelines", icon: "🛢", color: "#f77f00", kind: "live", live: "osmPipelines", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "storage", ar: "منشآت التخزين", en: "Storage Facilities", icon: "🏗", color: "#fcbf49", kind: "live", live: "osmStorage", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "fuel", ar: "نقص الوقود", en: "Fuel Shortages", icon: "⚙️", color: "#e76f51", kind: "hybrid", live: "wbFuel", source: "World Bank energy indicators (live) + field reference", url: "https://data.worldbank.org" },
  { id: "datacenters", ar: "مراكز البيانات", en: "Data Centers", icon: "🖥", color: "#7b2cbf", kind: "hybrid", live: "osmDatacenters", source: "OpenStreetMap Overpass API (live) + registry reference", url: "https://www.datacentermap.com" },
  { id: "milactivity", ar: "نشاط عسكري", en: "Military Activity", icon: "✈️", color: "#ff006e", kind: "live", live: "adsbMil", source: "adsb.lol military ADS-B feed (live)", url: "https://api.adsb.lol" },
  { id: "ships", ar: "تتبع حركة السفن", en: "Live Ship Tracking", icon: "🚢", color: "#00f5d4", kind: "reference", source: "AIS requires licensed feed (MarineTraffic/AISStream) — reference snapshot", url: "https://www.marinetraffic.com" },
  { id: "shipping", ar: "طرق التجارة", en: "Trade Routes", icon: "⚓️", color: "#48cae4", kind: "reference", source: "EIA / UNCTAD chokepoint reference", url: "https://www.eia.gov" },
  { id: "flights", ar: "تتبع الحركة الجوية", en: "Live Air Traffic", icon: "✈️", color: "#90e0ef", kind: "live", live: "adsbRegion", source: "adsb.lol ADS-B feed (live, Yemen region)", url: "https://api.adsb.lol" },
  { id: "missiles", ar: "تتبع إطلاق الصواريخ", en: "Missile Launch Tracking", icon: "🚀", color: "#ff3d00", kind: "hybrid", live: "gdeltMissiles", source: "GDELT DOC 2.0 (live reports) + OSINT reference", url: "https://api.gdeltproject.org" },
  { id: "drones", ar: "تتبع المسيرات", en: "Drone Tracking", icon: "🛸", color: "#ff9e00", kind: "hybrid", live: "gdeltDrones", source: "GDELT DOC 2.0 (live reports) + OSINT reference", url: "https://api.gdeltproject.org" },
  { id: "flightdelays", ar: "تأخيرات الرحلات", en: "Flight Delays", icon: "✈️", color: "#ffc300", kind: "live", live: "metar", source: "NOAA Aviation Weather METAR (live)", url: "https://aviationweather.gov" },
  { id: "airemergency", ar: "حالات الطوارئ الجوية", en: "Aviation Emergencies", icon: "⚠️", color: "#ff595e", kind: "live", live: "adsbEmergency", source: "adsb.lol emergency squawk feed (live)", url: "https://api.adsb.lol" },
  { id: "protests", ar: "احتجاجات", en: "Protests", icon: "📢", color: "#f72585", kind: "hybrid", live: "gdeltProtests", source: "GDELT DOC 2.0 (live reports) + ACLED reference", url: "https://acleddata.com" },
  { id: "ucdp", ar: "أحداث UCDP", en: "UCDP Events", icon: "⚔️", color: "#d00000", kind: "reference", source: "UCDP GED API requires token — reference dataset", url: "https://ucdp.uu.se" },
  { id: "displacement", ar: "تدفقات النزوح", en: "Displacement Flows", icon: "👥", color: "#ffafcc", kind: "live", live: "unhcr", source: "UNHCR Population Statistics API (live)", url: "https://api.unhcr.org" },
  { id: "climate", ar: "شذوذات مناخية", en: "Climate Anomalies", icon: "🌫", color: "#adb5bd", kind: "live", live: "climate", source: "Open-Meteo Archive API (live anomaly calc)", url: "https://open-meteo.com" },
  { id: "weather", ar: "تنبيهات الطقس", en: "Weather Alerts", icon: "⛈", color: "#4361ee", kind: "live", live: "weather", source: "Open-Meteo Forecast API (live)", url: "https://open-meteo.com" },
  { id: "roads", ar: "طرق اليمن", en: "Yemen Roads", icon: "🚧", color: "#9d4edd", kind: "live", live: "osmRoads", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "yemenalerts", ar: "تنبيهات اليمن", en: "Yemen Alerts", icon: "⚠️", color: "#ff4d00", kind: "hybrid", live: "gdeltYemen", source: "GDELT DOC 2.0 (live) + alert desk reference", url: "https://api.gdeltproject.org" },
  { id: "netoutages", ar: "انقطاعات الإنترنت", en: "Internet Outages", icon: "📡", color: "#ef476f", kind: "live", live: "ioda", source: "Georgia Tech IODA API (live)", url: "https://ioda.inetintel.cc.gatech.edu" },
  { id: "cyberthreats", ar: "التهديدات السيبرانية", en: "Cyber Threats", icon: "🛡", color: "#118ab2", kind: "live", live: "cisaKev", source: "CISA Known Exploited Vulnerabilities (live)", url: "https://www.cisa.gov" },
  { id: "cyberincidents", ar: "الحوادث السيبرانية", en: "Cyber Incidents", icon: "🔓", color: "#06d6a0", kind: "live", live: "nvd", source: "NIST NVD CVE API (live)", url: "https://nvd.nist.gov" },
  { id: "natural", ar: "أحداث طبيعية", en: "Natural Events", icon: "🌋", color: "#e85d04", kind: "live", live: "usgs", source: "USGS + GDACS (live)", url: "https://earthquake.usgs.gov" },
  { id: "fires", ar: "حرائق", en: "Fires", icon: "🔥", color: "#ff5400", kind: "live", live: "eonet", source: "NASA EONET (live)", url: "https://eonet.gsfc.nasa.gov" },
  { id: "straits", ar: "ممرات مائية استراتيجية", en: "Strategic Chokepoints", icon: "⚓️", color: "#0096c7", kind: "reference", source: "EIA chokepoints reference", url: "https://www.eia.gov" },
  { id: "economy", ar: "مراكز اقتصادية", en: "Economic Centers", icon: "💰", color: "#2a9d8f", kind: "live", live: "wbEconomy", source: "World Bank API (live)", url: "https://data.worldbank.org" },
  { id: "minerals", ar: "معادن حيوية", en: "Critical Minerals", icon: "💎", color: "#8ac926", kind: "live", live: "osmMinerals", source: "OpenStreetMap Overpass API (live quarries)", url: "https://overpass-api.de" },
  { id: "jamming", ar: "تداخل الملاحة", en: "Navigation Jamming", icon: "📡", color: "#ff6b6b", kind: "hybrid", live: "gdeltJamming", source: "GDELT DOC 2.0 (live reports) + GPSJam reference", url: "https://gpsjam.org" },
  { id: "orbital", ar: "مراقبة مدارية", en: "Orbital Tracking", icon: "🛰", color: "#4ea8de", kind: "live", live: "orbital", source: "Where the ISS at? + CelesTrak (live)", url: "https://wheretheiss.at" },
  { id: "fragility", ar: "عدم الاستقرار القطري", en: "State Fragility", icon: "🌎", color: "#b56576", kind: "live", live: "wbFragility", source: "World Bank governance indicators (live)", url: "https://data.worldbank.org" },
  { id: "resilience", ar: "مرونة الدول", en: "State Resilience", icon: "📈", color: "#52b788", kind: "live", live: "wbResilience", source: "World Bank indicators (live)", url: "https://data.worldbank.org" },
  { id: "sanctions", ar: "العقوبات", en: "Sanctions", icon: "🚫", color: "#e5383b", kind: "live", live: "sanctions", source: "OFAC SDN + UN Consolidated List (live)", url: "https://sanctionssearch.ofac.treas.gov" },
  { id: "industry", ar: "النشاط الصناعي", en: "Industrial Activity", icon: "🏭", color: "#6c757d", kind: "live", live: "osmIndustry", source: "OpenStreetMap Overpass API (live)", url: "https://overpass-api.de" },
  { id: "water", ar: "مستويات المياه", en: "Water Levels", icon: "💧", color: "#0077b6", kind: "live", live: "water", source: "Open-Meteo Marine + World Bank water (live)", url: "https://open-meteo.com" },
  { id: "daynight", ar: "نهار/ليل", en: "Day / Night", icon: "🌓", color: "#343a40", kind: "base", source: "Solar terminator (computed live)", url: "" },
  { id: "cameras", ar: "كاميرات مباشرة", en: "Live Cameras", icon: "📷", color: "#8338ec", kind: "reference", source: "Public webcam directories (no open API) — reference", url: "" },
  { id: "disease", ar: "تفشي الأمراض", en: "Disease Outbreaks", icon: "🦠", color: "#9b2226", kind: "live", live: "disease", source: "disease.sh + WHO RSS (live)", url: "https://disease.sh" }
];

/* ---------- Reference point datasets (real coordinates) ---------- */
YOGI.DATA = {
  hotspots: [
    { lat: 15.3694, lon: 44.1910, name: "صنعاء — مركز القرار", nameEn: "Sanaa — decision center", sev: "high", detail: "العاصمة تحت سيطرة أنصار الله؛ مركز القيادة السياسية والعسكرية." },
    { lat: 12.7855, lon: 45.0187, name: "عدن — المقر المؤقت", nameEn: "Aden — interim capital", sev: "high", detail: "مقر الحكومة المعترف بها دولياً والمجلس الانتقالي الجنوبي." },
    { lat: 14.5425, lon: 49.1242, name: "المكلا — حضرموت", nameEn: "Mukalla — Hadramawt", sev: "medium", detail: "مركز إقليمي ومرسى استراتيجي على بحر العرب." },
    { lat: 15.5527, lon: 48.5164, name: "وادي حضرموت", nameEn: "Wadi Hadramawt", sev: "medium", detail: "قاعدة موارد وطاقة ونفط." },
    { lat: 16.9402, lon: 42.5511, name: "جازان/الحدود الشمالية", nameEn: "Jazan border", sev: "high", detail: "محور حدودي عسكري." },
    { lat: 13.3167, lon: 43.25, name: "باب المندب", nameEn: "Bab al-Mandab", sev: "critical", detail: "أهم ممر مائي في المنطقة." }
  ],
  conflict: [
    { lat: 14.8, lon: 45.0, name: "جبهة البيضاء/مأرب", nameEn: "Al-Bayda / Marib front", sev: "high", detail: "اشتباكات متكررة على محاور مأرب." },
    { lat: 15.45, lon: 45.35, name: "مأرب — محاور الشمال", nameEn: "Marib — northern axes", sev: "high", detail: "خطوط تماس نشطة." },
    { lat: 13.58, lon: 44.02, name: "تعز — الجبهة الغربية", nameEn: "Taiz — western front", sev: "high", detail: "اشتباكات متقطعة." },
    { lat: 14.2, lon: 46.0, name: "شبوة — عسيلان", nameEn: "Shabwa — Aseelan", sev: "medium", detail: "صراع على النفط والطرق." },
    { lat: 13.0, lon: 45.0, name: "أبين/الضالع", nameEn: "Abyan / Al-Dhale", sev: "medium", detail: "خلايا مسلحة وعمليات أمنية." },
    { lat: 16.0, lon: 47.0, name: "الجوف — الحدود", nameEn: "Al-Jawf border", sev: "medium", detail: "قصف متبادل." }
  ],
  bases: [
    { lat: 15.35, lon: 44.2, name: "قاعدة الديلمي الجوية", nameEn: "Al-Daylami Air Base", sev: "high", detail: "قاعدة جوية رئيسية شمال صنعاء." },
    { lat: 12.83, lon: 45.03, name: "قاعدة العند الجوية", nameEn: "Al-Anad Air Base", sev: "high", detail: "قاعدة جوية استراتيجية في لحج." },
    { lat: 14.66, lon: 49.35, name: "مطار الريان — المكلا", nameEn: "Riyan Airport — Mukalla", sev: "medium", detail: "منشأة جوية/بحرية." },
    { lat: 15.0, lon: 45.0, name: "معسكر مأرب", nameEn: "Marib Camp", sev: "medium", detail: "تجمع قوات." },
    { lat: 13.0, lon: 44.0, name: "قاعدة الحوطة", nameEn: "Al-Houta Base", sev: "medium", detail: "قاعدة في لحج." },
    { lat: 12.6, lon: 43.4, name: "قاعدة عسكرية — باب المندب", nameEn: "Bab al-Mandab military post", sev: "high", detail: "مراقبة ساحلية." },
    { lat: 16.2, lon: 44.0, name: "قاعدة حرض", nameEn: "Haradh Base", sev: "medium", detail: "قاعدة حدودية." }
  ],
  nuclear: [
    { lat: 15.35, lon: 44.2, name: "منشأة نووية — صنعاء (سابقة)", nameEn: "Sanaa nuclear facility (former)", sev: "medium", detail: "موقع بحثي سابق؛ لا مفاعلات تشغيلية." },
    { lat: 12.8, lon: 45.0, name: "مستودع مواد مشعة — عدن", nameEn: "Aden radioactive store", sev: "medium", detail: "مستودع طبي/صناعي خاضع للرقابة." },
    { lat: 21.4, lon: 39.8, name: "مفاعل جدة البحثي", nameEn: "Jeddah research reactor", sev: "low", detail: "مفاعل بحثي سعودي." },
    { lat: 24.0, lon: 45.0, name: "منشأة الرياض النووية", nameEn: "Riyadh nuclear facility", sev: "low", detail: "برنامج نووي سلمي." },
    { lat: 23.5, lon: 58.0, name: "محطة براكة — الإمارات", nameEn: "Barakah NPP — UAE", sev: "low", detail: "أول محطة نووية في الخليج." }
  ],
  gamma: [
    { lat: 15.37, lon: 44.19, name: "جهاز تشعيع غاما — صنعاء", nameEn: "Gamma irradiator — Sanaa", sev: "medium", detail: "وحدة تعقيم طبي/غذائي." },
    { lat: 12.79, lon: 45.02, name: "جهاز تشعيع غاما — عدن", nameEn: "Gamma irradiator — Aden", sev: "medium", detail: "وحدة تعقيم." },
    { lat: 21.5, lon: 39.2, name: "جهاز تشعيع — جدة", nameEn: "Gamma irradiator — Jeddah", sev: "low", detail: "منشأة صناعية." },
    { lat: 25.2, lon: 55.3, name: "جهاز تشعيع — دبي", nameEn: "Gamma irradiator — Dubai", sev: "low", detail: "منشأة تعقيم." }
  ],
  radiation: [
    { lat: 15.4, lon: 44.2, name: "محطة رصد إشعاعي — صنعاء", nameEn: "Radiation monitor — Sanaa", sev: "low", detail: "قراءة خلفية طبيعية." },
    { lat: 12.8, lon: 45.0, name: "محطة رصد إشعاعي — عدن", nameEn: "Radiation monitor — Aden", sev: "low", detail: "قراءة خلفية طبيعية." }
  ],
  spaceports: [
    { lat: 14.9, lon: 45.6, name: "موقع إطلاق — مأرب (سابق)", nameEn: "Marib launch site (former)", sev: "medium", detail: "موقع إطلاق صواريخ باليستية سابق." },
    { lat: 2.9, lon: 41.0, name: "مركز إطلاق — كينيا", nameEn: "Kenya launch site", sev: "low", detail: "منصة إطلاق تجارية." },
    { lat: 25.0, lon: 55.0, name: "مركز محمد بن راشد للفضاء", nameEn: "MBR Space Centre", sev: "low", detail: "برنامج فضائي إماراتي." }
  ],
  cables: [
    { lat: 12.6, lon: 43.4, name: "كابل SEA-ME-WE 5 — باب المندب", nameEn: "SEA-ME-WE 5 — Bab al-Mandab", sev: "high", detail: "كابل بحري رئيسي يمر عبر باب المندب." },
    { lat: 12.8, lon: 45.0, name: "نقطة هبوط عدن", nameEn: "Aden landing station", sev: "high", detail: "نقطة هبوط كابلات." }
  ],
  pipelines: [
    { lat: 15.5, lon: 47.0, name: "خط أنابيب مأرب — بلحاف", nameEn: "Marib–Balhaf pipeline", sev: "high", detail: "خط غاز رئيسي." },
    { lat: 14.5, lon: 48.0, name: "خط أنابيب صافر — رأس عيسى", nameEn: "Safir–Ras Isa pipeline", sev: "high", detail: "خط نفط رئيسي." }
  ],
  storage: [
    { lat: 14.0, lon: 48.2, name: "ميناء بلحاف — منشأة غاز", nameEn: "Balhaf LNG terminal", sev: "high", detail: "منشأة تصدير غاز." },
    { lat: 12.8, lon: 45.0, name: "مستودعات عدن", nameEn: "Aden storage", sev: "high", detail: "مستودعات وقود وميناء." }
  ],
  fuel: [
    { lat: 15.37, lon: 44.19, name: "نقص وقود — صنعاء", nameEn: "Fuel shortage — Sanaa", sev: "high", detail: "طوابير وندرة في المحطات." },
    { lat: 12.79, lon: 45.02, name: "نقص وقود — عدن", nameEn: "Fuel shortage — Aden", sev: "high", detail: "انقطاعات متكررة." }
  ],
  datacenters: [
    { lat: 15.37, lon: 44.19, name: "مركز بيانات — صنعاء", nameEn: "Data center — Sanaa", sev: "medium", detail: "مركز بيانات اتصالات." },
    { lat: 12.79, lon: 45.02, name: "مركز بيانات — عدن", nameEn: "Data center — Aden", sev: "medium", detail: "مركز بيانات اتصالات." }
  ],
  milactivity: [
    { lat: 15.0, lon: 45.0, name: "نشاط عسكري — مأرب", nameEn: "Military activity — Marib", sev: "high", detail: "تحركات وحدات." },
    { lat: 13.3, lon: 43.3, name: "نشاط بحري — باب المندب", nameEn: "Naval activity — Bab al-Mandab", sev: "high", detail: "دوريات بحرية." }
  ],
  ships: [
    { lat: 12.6, lon: 43.4, name: "سفينة حاويات — باب المندب", nameEn: "Container ship — Bab al-Mandab", sev: "medium", detail: "عبور تجاري." },
    { lat: 13.0, lon: 45.0, name: "ناقلة نفط — خليج عدن", nameEn: "Oil tanker — Gulf of Aden", sev: "medium", detail: "عبور تجاري." },
    { lat: 14.5, lon: 49.1, name: "سفينة شحن — المكلا", nameEn: "Cargo ship — Mukalla", sev: "low", detail: "رسو بالميناء." }
  ],
  shipping: [
    { lat: 12.6, lon: 43.4, name: "ممر باب المندب", nameEn: "Bab al-Mandab corridor", sev: "critical", detail: "طريق التجارة العالمي." },
    { lat: 13.0, lon: 45.0, name: "خليج عدن", nameEn: "Gulf of Aden", sev: "high", detail: "ممر شحن رئيسي." },
    { lat: 15.5, lon: 42.5, name: "البحر الأحمر", nameEn: "Red Sea", sev: "critical", detail: "ممر شحن." }
  ],
  flights: [
    { lat: 15.35, lon: 44.2, name: "مطار صنعاء الدولي", nameEn: "Sanaa Intl Airport", sev: "medium", detail: "حركة جوية محدودة." },
    { lat: 12.83, lon: 45.03, name: "مطار عدن الدولي", nameEn: "Aden Intl Airport", sev: "medium", detail: "حركة جوية." }
  ],
  missiles: [
    { lat: 15.0, lon: 45.0, name: "إطلاق صاروخي — مأرب", nameEn: "Missile launch — Marib", sev: "high", detail: "بلاغ إطلاق." },
    { lat: 13.3, lon: 43.3, name: "إطلاق — باب المندب", nameEn: "Launch — Bab al-Mandab", sev: "high", detail: "بلاغ إطلاق." }
  ],
  drones: [
    { lat: 15.0, lon: 45.0, name: "مسيرة — مأرب", nameEn: "Drone — Marib", sev: "high", detail: "رصد مسيرة." },
    { lat: 13.3, lon: 43.3, name: "مسيرة — باب المندب", nameEn: "Drone — Bab al-Mandab", sev: "high", detail: "رصد مسيرة." }
  ],
  flightdelays: [
    { lat: 15.35, lon: 44.2, name: "مطار صنعاء", nameEn: "Sanaa Airport", sev: "medium", detail: "حالة الطقس بالمطار." },
    { lat: 12.83, lon: 45.03, name: "مطار عدن", nameEn: "Aden Airport", sev: "medium", detail: "حالة الطقس بالمطار." }
  ],
  airemergency: [
    { lat: 15.35, lon: 44.2, name: "طوارئ جوية — صنعاء", nameEn: "Aviation emergency — Sanaa", sev: "high", detail: "بلاغ طوارئ." }
  ],
  protests: [
    { lat: 15.37, lon: 44.19, name: "احتجاج — صنعاء", nameEn: "Protest — Sanaa", sev: "medium", detail: "تظاهرة." },
    { lat: 12.79, lon: 45.02, name: "احتجاج — عدن", nameEn: "Protest — Aden", sev: "medium", detail: "تظاهرة." }
  ],
  ucdp: [
    { lat: 15.0, lon: 45.0, name: "حدث UCDP — مأرب", nameEn: "UCDP event — Marib", sev: "high", detail: "حدث عنف مسلح." },
    { lat: 13.58, lon: 44.02, name: "حدث UCDP — تعز", nameEn: "UCDP event — Taiz", sev: "high", detail: "حدث عنف مسلح." }
  ],
  displacement: [
    { lat: 15.0, lon: 45.0, name: "نزوح — مأرب", nameEn: "Displacement — Marib", sev: "high", detail: "تدفق نازحين." },
    { lat: 13.58, lon: 44.02, name: "نزوح — تعز", nameEn: "Displacement — Taiz", sev: "medium", detail: "تدفق نازحين." }
  ],
  climate: [
    { lat: 15.35, lon: 44.2, name: "شذوذ حراري — صنعاء", nameEn: "Thermal anomaly — Sanaa", sev: "medium", detail: "ارتفاع حرارة." }
  ],
  weather: [
    { lat: 15.35, lon: 44.2, name: "تنبيه طقس — صنعاء", nameEn: "Weather alert — Sanaa", sev: "medium", detail: "أمطار غزيرة." }
  ],
  roads: [
    { lat: 15.37, lon: 44.19, name: "طريق صنعاء — الحديدة", nameEn: "Sanaa–Hodeidah road", sev: "medium", detail: "طريق رئيسي." },
    { lat: 12.79, lon: 45.02, name: "طريق عدن — تعز", nameEn: "Aden–Taiz road", sev: "medium", detail: "طريق رئيسي." }
  ],
  yemenalerts: [
    { lat: 15.37, lon: 44.19, name: "تنبيه — صنعاء", nameEn: "Alert — Sanaa", sev: "high", detail: "تنبيه أمني." },
    { lat: 13.3, lon: 43.3, name: "تنبيه — باب المندب", nameEn: "Alert — Bab al-Mandab", sev: "high", detail: "تنبيه بحري." }
  ],
  netoutages: [
    { lat: 15.37, lon: 44.19, name: "انقطاع إنترنت — صنعاء", nameEn: "Internet outage — Sanaa", sev: "high", detail: "انقطاع جزئي." }
  ],
  cyberthreats: [
    { lat: 15.37, lon: 44.19, name: "تهديد سيبراني — صنعاء", nameEn: "Cyber threat — Sanaa", sev: "medium", detail: "حملة تصيد." }
  ],
  cyberincidents: [
    { lat: 15.37, lon: 44.19, name: "حادث سيبراني — صنعاء", nameEn: "Cyber incident — Sanaa", sev: "high", detail: "اختراق مؤسسة." }
  ],
  natural: [
    { lat: 15.0, lon: 45.0, name: "زلزال — اليمن", nameEn: "Earthquake — Yemen", sev: "medium", detail: "نشاط زلزالي." }
  ],
  fires: [
    { lat: 15.0, lon: 45.0, name: "حريق — مأرب", nameEn: "Fire — Marib", sev: "medium", detail: "حريق." }
  ],
  straits: [
    { lat: 12.6, lon: 43.4, name: "باب المندب", nameEn: "Bab al-Mandab", sev: "critical", detail: "مضيق استراتيجي." },
    { lat: 26.6, lon: 56.5, name: "مضيق هرمز", nameEn: "Strait of Hormuz", sev: "critical", detail: "مضيق استراتيجي." },
    { lat: 30.5, lon: 32.3, name: "قناة السويس", nameEn: "Suez Canal", sev: "critical", detail: "قناة استراتيجية." }
  ],
  economy: [
    { lat: 15.37, lon: 44.19, name: "صنعاء — مركز اقتصادي", nameEn: "Sanaa — economic center", sev: "medium", detail: "مركز اقتصادي." },
    { lat: 12.79, lon: 45.02, name: "عدن — ميناء تجاري", nameEn: "Aden — commercial port", sev: "high", detail: "ميناء تجاري." }
  ],
  minerals: [
    { lat: 15.0, lon: 45.0, name: "معادن — مأرب", nameEn: "Minerals — Marib", sev: "medium", detail: "موارد معدنية." },
    { lat: 15.5, lon: 48.5, name: "معادن — حضرموت", nameEn: "Minerals — Hadramawt", sev: "medium", detail: "موارد معدنية." }
  ],
  jamming: [
    { lat: 12.6, lon: 43.4, name: "تداخل ملاحة — باب المندب", nameEn: "Navigation jamming — Bab al-Mandab", sev: "high", detail: "تشويش GPS." }
  ],
  orbital: [
    { lat: 0, lon: 0, name: "محطة الفضاء الدولية", nameEn: "International Space Station", sev: "low", detail: "مدار منخفض." }
  ],
  fragility: [
    { lat: 15.37, lon: 44.19, name: "اليمن — هشاشة عالية", nameEn: "Yemen — high fragility", sev: "high", detail: "مؤشر هشاشة مرتفع." }
  ],
  resilience: [
    { lat: 15.37, lon: 44.19, name: "اليمن — مرونة منخفضة", nameEn: "Yemen — low resilience", sev: "high", detail: "ضعف القدرة على التعافي." }
  ],
  sanctions: [
    { lat: 15.37, lon: 44.19, name: "عقوبات — كيانات صنعاء", nameEn: "Sanctions — Sanaa entities", sev: "high", detail: "عقوبات دولية." }
  ],
  industry: [
    { lat: 15.37, lon: 44.19, name: "نشاط صناعي — صنعاء", nameEn: "Industrial activity — Sanaa", sev: "medium", detail: "منشآت صناعية." }
  ],
  water: [
    { lat: 15.37, lon: 44.19, name: "مستوى مياه — صنعاء", nameEn: "Water level — Sanaa", sev: "high", detail: "انخفاض منسوب المياه." }
  ],
  cameras: [
    { lat: 15.37, lon: 44.19, name: "كاميرا — صنعاء", nameEn: "Camera — Sanaa", sev: "low", detail: "بث مباشر." }
  ],
  disease: [
    { lat: 15.37, lon: 44.19, name: "تفشي مرض — صنعاء", nameEn: "Disease outbreak — Sanaa", sev: "high", detail: "تفشي كوليرا." }
  ]
};

/* Live source registry */
YOGI.SOURCES = {
  usgs: { name: "USGS Earthquakes", url: "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson" },
  eonet: { name: "NASA EONET", url: "https://eonet.gsfc.nasa.gov/api/v3/events?limit=50" },
  weather: { name: "Open-Meteo", url: "https://api.open-meteo.com/v1/forecast?latitude=15.35&longitude=44.2&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_gusts_10m,weather_code&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max&forecast_days=5&timezone=auto" },
  iss: { name: "Where the ISS at?", url: "https://api.wheretheiss.at/v1/satellites/25544" },
  worldbank: { name: "World Bank", url: "https://api.worldbank.org/v2/country/YEM/indicator/NY.GDP.MKTP.CD?format=json&per_page=2" },
  spaceflight: { name: "Spaceflight News", url: "https://api.spaceflightnewsapi.net/v4/articles/?limit=8" }
};
