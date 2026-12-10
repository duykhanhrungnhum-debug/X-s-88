import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "jsr:@supabase/supabase-js@2";
import { load } from "npm:cheerio@1.0.0";

type Region = "mien-nam" | "mien-trung" | "mien-bac";
type PrizeMap = Record<string, string[]>;
type ProvinceResults = Record<string, PrizeMap>;

const REGIONS: Region[] = ["mien-nam", "mien-trung", "mien-bac"];
const DB_REGION: Record<Region, string> = { "mien-nam": "south", "mien-trung": "central", "mien-bac": "north" };
const REGION_LABEL: Record<Region, string> = { "mien-nam": "Nam", "mien-trung": "Trung", "mien-bac": "Bắc" };
const REGION_URL: Record<Region, string> = {
  "mien-nam": "https://www.minhngoc.net/xo-so-truc-tiep/mien-nam.html",
  "mien-trung": "https://www.minhngoc.net/xo-so-truc-tiep/mien-trung.html",
  "mien-bac": "https://www.minhngoc.net/xo-so-truc-tiep/mien-bac.html",
};
const XSMN_URL: Record<Region, string> = {
  "mien-nam": "https://xsmn.mobi/truc-tiep-xsmn.html",
  "mien-trung": "https://xsmn.mobi/truc-tiep-xsmt.html",
  "mien-bac": "https://xsmn.mobi/truc-tiep-xsmb.html",
};
const PRIZE_ORDER = ["Giải tám", "Giải bảy", "Giải sáu", "Giải năm", "Giải tư", "Giải ba", "Giải nhì", "Giải nhất", "Giải Đặc Biệt"];
const PRIZE_CLASSES: Array<[string, string]> = [
  ["giai8", "Giải tám"], ["giai7", "Giải bảy"], ["giai6", "Giải sáu"],
  ["giai5", "Giải năm"], ["giai4", "Giải tư"], ["giai3", "Giải ba"],
  ["giai2", "Giải nhì"], ["giai1", "Giải nhất"], ["giaidb", "Giải Đặc Biệt"],
];
const NORTH_ROWS: Array<[string, string, string, number, string[]]> = [
  ["giai7l", "giai7", "Giải bảy", 2, ["giai bay", "g7"]],
  ["giai6l", "giai6", "Giải sáu", 3, ["giai sau", "g6"]],
  ["giai5l", "giai5", "Giải năm", 4, ["giai nam", "g5"]],
  ["giai4l", "giai4", "Giải tư", 4, ["giai tu", "g4"]],
  ["giai3l", "giai3", "Giải ba", 5, ["giai ba", "g3"]],
  ["giai2l", "giai2", "Giải nhì", 5, ["giai nhi", "g2"]],
  ["giai1l", "giai1", "Giải nhất", 5, ["giai nhat", "g1"]],
  ["giaidbl", "giaidb", "Giải Đặc Biệt", 5, ["db", "giai db", "dac biet", "giai dac biet"]],
];
const SCHEDULE: Record<Region, Record<number, string[]>> = {
  "mien-nam": {
    0: ["Tiền Giang", "Kiên Giang", "Đà Lạt"], 1: ["TP. HCM", "Đồng Tháp", "Cà Mau"],
    2: ["Bến Tre", "Vũng Tàu", "Bạc Liêu"], 3: ["Đồng Nai", "Cần Thơ", "Sóc Trăng"],
    4: ["Tây Ninh", "An Giang", "Bình Thuận"], 5: ["Vĩnh Long", "Bình Dương", "Trà Vinh"],
    6: ["TP. HCM", "Long An", "Bình Phước", "Hậu Giang"],
  },
  "mien-trung": {
    0: ["Kon Tum", "Huế", "Khánh Hòa"], 1: ["Phú Yên", "Huế"],
    2: ["Đắk Lắk", "Quảng Nam"], 3: ["Đà Nẵng", "Khánh Hòa"],
    4: ["Bình Định", "Quảng Bình", "Quảng Trị"], 5: ["Gia Lai", "Ninh Thuận"],
    6: ["Đà Nẵng", "Quảng Ngãi", "Đắk Nông"],
  },
  "mien-bac": {
    0: ["Thái Bình"], 1: ["Hà Nội"], 2: ["Quảng Ninh"], 3: ["Bắc Ninh"],
    4: ["Hà Nội"], 5: ["Hải Phòng"], 6: ["Nam Định"],
  },
};

function normalizeText(value: string): string {
  return value.trim().replace(/[Đđ]/g, "d").normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}
function provinceCode(value: string): string {
  return value.trim().replace(/[Đđ]/g, "d").normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}
function vietnamDate(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const values: Record<string, string> = {};
  for (const part of parts) if (part.type !== "literal") values[part.type] = part.value;
  return values.year + "-" + values.month + "-" + values.day;
}
function weekdayOf(date: string): number {
  return new Date(date + "T12:00:00+07:00").getUTCDay();
}
function stationsFor(region: Region, date: string): string[] {
  return SCHEDULE[region][weekdayOf(date)] ?? [];
}
function validIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(value + "T00:00:00Z");
  return Number.isFinite(d.getTime()) && d.toISOString().slice(0, 10) === value;
}
function numberText($: ReturnType<typeof load>, cell: any): string[] {
  const values: string[] = [];
  let nodes = $(cell).children("div");
  if (!nodes.length) nodes = $(cell).children("span,strong");
  nodes.each((_, node) => {
    const value = $(node).text().replace(/\s+/g, "");
    if (/^\d+$/.test(value)) values.push(value);
  });
  if (!values.length) {
    $(cell).find("div,span,strong").each((_, node) => {
      if ($(node).find("div,span,strong").length) return;
      const value = $(node).text().replace(/\s+/g, "");
      if (/^\d+$/.test(value)) values.push(value);
    });
  }
  if (!values.length) {
    const raw = $(cell).text().trim();
    for (const part of raw.split(/\s+/)) if (/^\d+$/.test(part)) values.push(part);
  }
  return values;
}
function fixedLengthNumbers($: ReturnType<typeof load>, cell: any, numberLength: number): string[] {
  if (!cell || !cell.length) return [];
  const fromContainers: string[] = [];
  $(cell).children("div").each((_, node) => {
    const digits = $(node).text().replace(/\D/g, "");
    if (digits.length >= numberLength && digits.length % numberLength === 0) {
      for (let i = 0; i < digits.length; i += numberLength) {
        fromContainers.push(digits.slice(i, i + numberLength));
      }
    }
  });
  if (fromContainers.length) return fromContainers;

  // Animated result digits can be separate nested spans. Read the complete
  // cell text, then split only into the official fixed-length XSMB numbers.
  const digits = $(cell).text().replace(/\D/g, "");
  if (digits.length < numberLength || digits.length % numberLength !== 0) return [];
  const values: string[] = [];
  for (let i = 0; i < digits.length; i += numberLength) {
    values.push(digits.slice(i, i + numberLength));
  }
  return values;
}
function regionDate(html: string, region: Region): string | null {
  const $ = load(html);
  const text = $("body").text().replace(/\s+/g, " ");
  const pattern = new RegExp(
    "(?:TRỰC TIẾP|KẾT QUẢ)\\s+XỔ\\s+SỐ\\s+Miền\\s+" + REGION_LABEL[region] + "\\s*-\\s*(\\d{2}/\\d{2}/\\d{4})",
    "gi",
  );
  const matches = [...text.matchAll(pattern)];
  const last = matches.length ? matches[matches.length - 1][1] : null;
  if (!last) return null;
  const parts = last.split("/");
  return parts[2] + "-" + parts[1].padStart(2, "0") + "-" + parts[0].padStart(2, "0");
}
function parseMinhNgoc(html: string, region: Region, date: string): ProvinceResults {
  const $ = load(html);
  const out: ProvinceResults = {};
  if (region === "mien-bac") {
    const outer = $("table.bkqmienbac").first();
    const legacyInner = $("table.bkqtinhmienbac").first();
    // The live page may keep the outer result block while changing/removing
    // the old inner-table class. Parse prize rows inside the result block itself.
    const scope = outer.length ? outer : legacyInner;
    const province = stationsFor(region, date)[0];
    if (!scope.length || !province) return out;

    const prizes: PrizeMap = {};
    scope.find("tr").each((_, row) => {
      const cells = $(row).children("td,th").toArray();
      if (cells.length < 2) return;

      let definition: typeof NORTH_ROWS[number] | undefined;
      let labelIndex = -1;
      for (let index = 0; index < cells.length; index++) {
        const cell = $(cells[index]);
        const classes = String(cell.attr("class") ?? "").split(/\s+/);
        const label = normalizeText(cell.text());
        const found = NORTH_ROWS.find(([labelClass, , , , aliases]) =>
          classes.includes(labelClass) || aliases.includes(label)
        );
        if (found) {
          definition = found;
          labelIndex = index;
          break;
        }
      }
      if (!definition) return;

      let numbers: string[] = [];
      const classCell = $(row).find("td." + definition[1]).first();
      if (classCell.length) {
        numbers = fixedLengthNumbers($, classCell, definition[3]);
      }
      if (!numbers.length) {
        for (let index = labelIndex + 1; index < cells.length; index++) {
          const candidate = fixedLengthNumbers($, $(cells[index]), definition[3]);
          if (candidate.length) {
            numbers = candidate;
            break;
          }
        }
      }
      if (!numbers.length) {
        const fallbackCell = scope.find("td." + definition[1]).first();
        if (fallbackCell.length) {
          numbers = fixedLengthNumbers($, fallbackCell, definition[3]);
        }
      }
      if (numbers.length) prizes[definition[2]] = numbers;
    });

    // Keep compatibility with layouts whose prize label and value cells are
    // not siblings in the same <tr>, while still scoping reads to this draw.
    for (const [labelClass, valueClass, prize, numberLength] of NORTH_ROWS) {
      if (prizes[prize]?.length) continue;
      const label = scope.find("td." + labelClass).first();
      const cell = scope.find("td." + valueClass).first();
      if (!label.length || !cell.length) continue;
      const numbers = fixedLengthNumbers($, cell, numberLength);
      if (numbers.length) prizes[prize] = numbers;
    }

    if (Object.keys(prizes).length) out[province] = prizes;
    return out;
  }

  const wrapperClass = region === "mien-nam" ? "bkqmiennam" : "bkqmientrung";
  const wrapper = $("table." + wrapperClass).first();
  const scope = wrapper.length ? wrapper : $.root();
  const expected = new Set(stationsFor(region, date).map(normalizeText));
  const seen = new Set<string>();

  scope.find("table").each((_, table) => {
    const tableNode = $(table);
    const provinceCell = tableNode.find("td.tinh").filter((__, el) =>
      $(el).parents("table").first()[0] === table
    ).first();
    if (!provinceCell.length) return;
    const province = provinceCell.text().trim();
    const provinceKey = normalizeText(province);
    if (!expected.has(provinceKey) || seen.has(provinceKey)) return;

    const prizes: PrizeMap = {};
    for (const [cssClass, prize] of PRIZE_CLASSES) {
      const cell = tableNode.find("td." + cssClass).filter((__, el) =>
        $(el).parents("table").first()[0] === table
      ).first();
      if (!cell.length) continue;
      const numbers = numberText($, cell);
      if (numbers.length) prizes[prize] = numbers;
    }
    if (Object.keys(prizes).length) {
      out[province] = prizes;
      seen.add(provinceKey);
    }
  });
  return out;
}
const XSMN_PRIZES: Record<string, [string, number]> = {};
const SOUTH_CENTRAL_ALIASES: Array<[string, string, number]> = [
  ["g8", "Giải tám", 2], ["giai tam", "Giải tám", 2],
  ["g7", "Giải bảy", 3], ["giai bay", "Giải bảy", 3],
  ["g6", "Giải sáu", 4], ["giai sau", "Giải sáu", 4],
  ["g5", "Giải năm", 4], ["giai nam", "Giải năm", 4],
  ["g4", "Giải tư", 5], ["giai tu", "Giải tư", 5],
  ["g3", "Giải ba", 5], ["giai ba", "Giải ba", 5],
  ["g2", "Giải nhì", 5], ["giai nhi", "Giải nhì", 5],
  ["g1", "Giải nhất", 5], ["giai nhat", "Giải nhất", 5],
  ["db", "Giải Đặc Biệt", 6], ["gdb", "Giải Đặc Biệt", 6],
  ["dac biet", "Giải Đặc Biệt", 6], ["giai dac biet", "Giải Đặc Biệt", 6],
];
for (const [alias, name, len] of SOUTH_CENTRAL_ALIASES) XSMN_PRIZES[normalizeText(alias)] = [name, len];
const XSMB_PRIZES: Record<string, [string, number]> = {};
const NORTH_ALIASES: Array<[string, string, number]> = [
  ["db", "Giải Đặc Biệt", 5], ["gdb", "Giải Đặc Biệt", 5],
  ["dac biet", "Giải Đặc Biệt", 5], ["giai dac biet", "Giải Đặc Biệt", 5],
  ["g1", "Giải nhất", 5], ["giai nhat", "Giải nhất", 5],
  ["g2", "Giải nhì", 5], ["giai nhi", "Giải nhì", 5],
  ["g3", "Giải ba", 5], ["giai ba", "Giải ba", 5],
  ["g4", "Giải tư", 4], ["giai tu", "Giải tư", 4],
  ["g5", "Giải năm", 4], ["giai nam", "Giải năm", 4],
  ["g6", "Giải sáu", 3], ["giai sau", "Giải sáu", 3],
  ["g7", "Giải bảy", 2], ["giai bay", "Giải bảy", 2],
];
for (const [alias, name, len] of NORTH_ALIASES) XSMB_PRIZES[normalizeText(alias)] = [name, len];

const PROVINCE_ALIASES: Record<string, string> = {};
for (const region of REGIONS) {
  for (const list of Object.values(SCHEDULE[region])) {
    for (const name of list) PROVINCE_ALIASES[normalizeText(name)] = name;
  }
}
Object.assign(PROVINCE_ALIASES, {
  "thanh pho ho chi minh": "TP. HCM",
  "tp ho chi minh": "TP. HCM",
  "ho chi minh": "TP. HCM",
  "thua thien hue": "Huế",
  "hue": "Huế",
  "dac lac": "Đắk Lắk",
});
function dateHeadingForXsmn(html: string, region: Region): string | null {
  const $ = load(html);
  const text = $("body").text().replace(/\s+/g, " ");
  const code = region === "mien-nam" ? "XSMN" : region === "mien-trung" ? "XSMT" : "XSMB";
  const match = text.match(new RegExp("\\b" + code + "\\s+ngày\\s+(\\d{1,2})-(\\d{1,2})-(\\d{4})\\b", "i"));
  if (!match) return null;
  return match[3] + "-" + match[2].padStart(2, "0") + "-" + match[1].padStart(2, "0");
}
function parseXsmn(html: string, region: Region, date: string): ProvinceResults {
  const $ = load(html);
  const out: ProvinceResults = {};
  const expected = new Set(stationsFor(region, date).map(normalizeText));
  const prizeMap = region === "mien-bac" ? XSMB_PRIZES : XSMN_PRIZES;

  $("table").each((_, table) => {
    const rows = $(table).find("tr");
    if (rows.length < 2) return;
    let provinceColumns: Record<number, string> = {};
    rows.each((__, row) => {
      if (Object.keys(provinceColumns).length) return;
      const cells = $(row).children("th,td").toArray();
      const found: Record<number, string> = {};
      cells.forEach((cell, index) => {
        const norm = normalizeText($(cell).text());
        const known = PROVINCE_ALIASES[norm];
        if (known && expected.has(norm)) found[index] = known;
      });
      if (Object.keys(found).length) provinceColumns = found;
    });
    if (!Object.keys(provinceColumns).length) return;

    const parsed: ProvinceResults = {};
    let recognizedRows = 0;
    rows.each((__, row) => {
      const cells = $(row).children("th,td").toArray();
      if (!cells.length) return;
      const label = normalizeText($(cells[0]).text());
      const prize = prizeMap[label.replace(/\s+/g, "")] ?? prizeMap[label];
      if (!prize) return;
      recognizedRows++;
      const prizeName = prize[0];
      const numberLength = prize[1];
      for (const [indexText, province] of Object.entries(provinceColumns)) {
        const index = Number(indexText);
        if (index >= cells.length) continue;
        const text = $(cells[index]).text();
        const nums = (text.match(/(?<!\d)\d{2,6}(?!\d)/g) ?? []).filter(value => value.length === numberLength);
        if (nums.length) (parsed[province] ??= {})[prizeName] = nums;
      }
    });
    if (recognizedRows && Object.values(parsed).some(p => Object.keys(p).length)) Object.assign(out, parsed);
  });
  return out;
}

async function sha256(value: string): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(hash)].map(v => v.toString(16).padStart(2, "0")).join("");
}
async function waitMs(ms: number): Promise<void> { await new Promise(resolve => setTimeout(resolve, ms)); }
let lastMinh = 0;
let lastFallback = 0;
async function fetchPage(url: string, source: "minhngoc" | "xsmn_mobi") {
  const now = Date.now();
  const last = source === "minhngoc" ? lastMinh : lastFallback;
  if (last && now - last < 5000) await waitMs(5000 - (now - last));
  if (source === "minhngoc") lastMinh = Date.now(); else lastFallback = Date.now();
  const response = await fetch(url, {
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; Xoso88LiveCollector/1.0)",
      "Accept": "text/html,application/xhtml+xml",
      "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.5",
    },
    signal: AbortSignal.timeout(15000),
  });
  const html = await response.text();
  if (!response.ok) throw new Error(url + " returned HTTP " + response.status);
  return { html, status: response.status, hash: await sha256(html) };
}
function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
function json(body: Record<string, unknown>, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}
async function recordFetch(admin: any, sourceName: string, sourceUrl: string, fetchedAt: string,
  httpStatus: number | null, status: string, hash: string | null, errorMessage: string | null): Promise<string> {
  const { data, error } = await admin.from("source_fetches").insert({
    source_name: sourceName, source_url: sourceUrl, fetched_at: fetchedAt,
    http_status: httpStatus, status, content_hash: hash, error_message: errorMessage,
  }).select("id").single();
  if (error) throw new Error("source_fetches insert failed: " + error.message);
  return data.id;
}
async function updateFetch(admin: any, id: string, status: string, errorMessage: string | null = null): Promise<void> {
  const { error } = await admin.from("source_fetches").update({ status, error_message: errorMessage }).eq("id", id);
  if (error) throw new Error("source_fetches update failed: " + error.message);
}
async function publishProvince(admin: any, province: string, prizes: PrizeMap, region: Region, date: string,
  sourceUrl: string, fetchedAt: string, sourceFetchId: string): Promise<string> {
  const entries = Object.entries(prizes);
  if (!province.trim() || !validIsoDate(date) || !sourceUrl.startsWith("https://") || !entries.length ||
      !entries.every(([name, numbers]) => PRIZE_ORDER.includes(name) && Array.isArray(numbers) &&
        numbers.length > 0 && numbers.every(number => /^\d+$/.test(number)))) {
    throw new Error("Validation rejected " + province + " on " + date);
  }

  const code = provinceCode(province);
  const { data: existing, error: findError } = await admin.from("lottery_provinces")
    .select("id,name,region").eq("code", code).maybeSingle();
  if (findError) throw new Error("province lookup failed: " + findError.message);
  let provinceId: string;
  if (existing) {
    if (existing.region !== DB_REGION[region]) {
      throw new Error("Province " + code + " belongs to " + existing.region + ", expected " + DB_REGION[region]);
    }
    provinceId = existing.id;
  } else {
    const { data, error } = await admin.from("lottery_provinces")
      .insert({ code, name: province, region: DB_REGION[region] }).select("id").single();
    if (error) throw new Error("province insert failed: " + error.message);
    provinceId = data.id;
  }

  const publishedAt = new Date().toISOString();
  const { data: draw, error: drawError } = await admin.from("lottery_draws")
    .upsert({
      province_id: provinceId, draw_date: date, source_url: sourceUrl,
      fetched_at: fetchedAt, validation_status: "valid", published_at: publishedAt,
    }, { onConflict: "province_id,draw_date" }).select("id").single();
  if (drawError) throw new Error("lottery_draws upsert failed: " + drawError.message);

  const rows = PRIZE_ORDER.flatMap((prize, index) => prizes[prize]?.length ? [{
    draw_id: draw.id, prize_code: "G" + (index + 1), prize_name: prize,
    numbers: prizes[prize], display_order: index + 1,
  }] : []);
  if (!rows.length) throw new Error("No prize values to publish for " + province);

  const { error: upsertError } = await admin.from("lottery_results").upsert(rows, { onConflict: "draw_id,prize_code" });
  if (upsertError) throw new Error("lottery_results upsert failed: " + upsertError.message);

  const { data: persisted, error: readError } = await admin.from("lottery_results")
    .select("prize_code,numbers").eq("draw_id", draw.id);
  if (readError) throw new Error("lottery_results read-back failed: " + readError.message);
  const persistedMap = new Map((persisted ?? []).map((row: any) => [row.prize_code, row.numbers]));
  const mismatch = rows.filter(row => JSON.stringify(persistedMap.get(row.prize_code)) !== JSON.stringify(row.numbers));
  if (mismatch.length) throw new Error("Supabase read-back mismatch for " + province + ": " + mismatch.map(row => row.prize_code).join(","));

  const { error: validationError } = await admin.from("validation_events").insert({
    draw_id: draw.id, source_fetch_id: sourceFetchId, status: "valid",
    reason: "validated result published by the Xoso88 single Edge Function collector",
  });
  if (validationError) throw new Error("validation_events insert failed: " + validationError.message);

  console.log("SOURCE_RESULT_SNAPSHOT " + JSON.stringify({
    date, region: DB_REGION[region], province, source: sourceUrl, prizes,
  }));
  console.log("SUPABASE_WRITE_VERIFIED " + JSON.stringify({
    date, region: DB_REGION[region], province, draw_id: draw.id, prizes: rows.length,
  }));
  return draw.id;
}
async function collectRegion(admin: any, region: Region, date: string): Promise<Record<string, unknown>> {
  const url = REGION_URL[region];
  const fetchedAt = new Date().toISOString();
  let fetchId: string | null = null;
  try {
    const response = await fetchPage(url, "minhngoc");
    fetchId = await recordFetch(admin, "minhngoc", url, fetchedAt, response.status, "fetched", response.hash, null);
    const actualDate = regionDate(response.html, region);
    if (actualDate === date) {
      const parsed = parseMinhNgoc(response.html, region, date);
      if (Object.keys(parsed).length) {
        await updateFetch(admin, fetchId, "parsed");
        await updateFetch(admin, fetchId, "validated");
        const drawIds: string[] = [];
        for (const [province, prizes] of Object.entries(parsed)) {
          drawIds.push(await publishProvince(admin, province, prizes, region, date, url, fetchedAt, fetchId));
        }
        await updateFetch(admin, fetchId, "published");
        return { region, source: "minhngoc", date, status: "published", draws: drawIds.length };
      }
      console.log("RESULT_NOT_READY region=" + region + " date=" + date + " reason=correct_date_no_prizes");
    } else {
      const reason = "Minh Ngoc returned " + (actualDate ?? "unknown") + " for " + region + ", requested " + date;
      await updateFetch(admin, fetchId, "failed", reason);
      console.log("RESULT_NOT_READY region=" + region + " date=" + date + " reason=" + reason);
    }
  } catch (error) {
    if (fetchId) {
      try { await updateFetch(admin, fetchId, "failed", String(error).slice(0, 1000)); } catch (_) {}
    } else {
      try { await recordFetch(admin, "minhngoc", url, fetchedAt, null, "failed", null, String(error).slice(0, 1000)); }
      catch (recordError) { console.error("Could not record Minh Ngoc fetch failure", String(recordError)); }
    }
    console.log("PRIMARY_SOURCE_ERROR region=" + region + " error=" + String(error));
  }

  const fallbackUrl = XSMN_URL[region];
  const fallbackFetchedAt = new Date().toISOString();
  try {
    const response = await fetchPage(fallbackUrl, "xsmn_mobi");
    const fallbackId = await recordFetch(admin, "xsmn_mobi", fallbackUrl, fallbackFetchedAt, response.status, "fetched", response.hash, null);
    const actualDate = dateHeadingForXsmn(response.html, region);
    if (actualDate !== date) {
      const reason = "XSMN.mobi returned " + (actualDate ?? "unknown") + " for " + region + ", requested " + date;
      await updateFetch(admin, fallbackId, "failed", reason);
      console.log("RESULT_NOT_READY region=" + region + " date=" + date + " reason=" + reason);
      return { region, status: "not_ready", reason };
    }
    const parsed = parseXsmn(response.html, region, date);
    if (!Object.keys(parsed).length) {
      console.log("RESULT_NOT_READY region=" + region + " date=" + date + " source=xsmn_mobi reason=no_prizes");
      return { region, status: "not_ready", source: "xsmn_mobi", reason: "no prizes published yet" };
    }
    await updateFetch(admin, fallbackId, "parsed");
    await updateFetch(admin, fallbackId, "validated");
    const drawIds: string[] = [];
    for (const [province, prizes] of Object.entries(parsed)) {
      drawIds.push(await publishProvince(admin, province, prizes, region, date, fallbackUrl, fallbackFetchedAt, fallbackId));
    }
    await updateFetch(admin, fallbackId, "published");
    return { region, source: "xsmn_mobi", date, status: "published", draws: drawIds.length };
  } catch (error) {
    try { await recordFetch(admin, "xsmn_mobi", fallbackUrl, fallbackFetchedAt, null, "failed", null, String(error).slice(0, 1000)); }
    catch (_) {}
    console.log("FALLBACK_SOURCE_ERROR region=" + region + " error=" + String(error));
    return { region, status: "error", error: String(error) };
  }
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-xoso88-scheduler-secret",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
    }});
  }
  if (req.method !== "POST") return json({ ok: false, error: "method_not_allowed" }, 405);

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !serviceKey) return json({ ok: false, error: "collector_not_configured" }, 500);
  const admin = createClient(supabaseUrl, serviceKey, { auth: { persistSession: false, autoRefreshToken: false } });

  const authHeader = req.headers.get("authorization") ?? "";
  const bearer = authHeader.startsWith("Bearer ") ? authHeader.slice(7) : "";
  let schedulerSecret = "";
  try {
    const { data } = await admin.rpc("get_xoso88_scheduler_credentials");
    schedulerSecret = String(data?.xoso88_scheduler_webhook_secret ?? "");
  } catch (error) {
    console.error("Could not read scheduler credential from Vault", String(error));
  }
  const suppliedSecret = req.headers.get("x-xoso88-scheduler-secret") ?? "";
  if (!constantTimeEqual(bearer, serviceKey) &&
      !(schedulerSecret.length > 0 && constantTimeEqual(suppliedSecret, schedulerSecret))) {
    return json({ ok: false, error: "unauthorized" }, 401);
  }

  let body: Record<string, unknown> = {};
  try { body = await req.json(); } catch (_) {}
  const date = typeof body.date === "string" && body.date ? body.date : vietnamDate();
  if (!validIsoDate(date)) return json({ ok: false, error: "invalid_date" }, 400);
  const requestedRegion = typeof body.region === "string" ? body.region : "all";
  const selectedRegions = requestedRegion === "all" ? REGIONS : REGIONS.filter(region => region === requestedRegion);
  if (!selectedRegions.length) return json({ ok: false, error: "invalid_region" }, 400);

  const { data: claimed, error: claimError } = await admin.rpc("claim_xoso88_collector", {
    p_min_interval_seconds: 35, p_lease_seconds: 180,
  });
  if (claimError) {
    console.error("Collector lease claim failed", claimError.message);
    return json({ ok: false, error: "collector_lock_failed" }, 500);
  }
  if (!claimed) return json({ ok: true, status: "skipped_duplicate_or_recent_run", date }, 200);

  const startedAt = new Date().toISOString();
  const regions: Array<Record<string, unknown>> = [];
  let success = false;
  try {
    for (const region of selectedRegions) regions.push(await collectRegion(admin, region, date));
    success = true;
    const payload = {
      ok: true, status: "poll_completed", date, started_at: startedAt,
      finished_at: new Date().toISOString(), regions,
    };
    console.log("DAILY_POLL_SUMMARY " + JSON.stringify(payload));
    return json(payload);
  } catch (error) {
    console.error("Collector fatal error", String(error));
    return json({ ok: false, status: "poll_failed", error: String(error) }, 500);
  } finally {
    const { error } = await admin.rpc("finish_xoso88_collector", { p_success: success });
    if (error) console.error("Collector lease release failed", error.message);
  }
});
